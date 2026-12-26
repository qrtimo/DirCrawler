"""
DirCrawler - Master Orchestrator
The "Brain". Wires all modules together, manages the execution pipeline (Phase 0 to 5),
maintains unified state tracking, and handles graceful shutdowns.
"""
import asyncio
import re
import urllib.parse
import yaml
import os
from typing import Dict, Any, Set, List

# UI & Export
from core.ui.display import DisplayManager
from core.ui.exporter import Exporter

# Filters
from core.filters.url_processor import URLProcessor
from core.filters.trap_detector import TrapDetector
from core.filters.scope_validator import ScopeValidator

# Evasion
from core.evasion.proxy_manager import ProxyManager
from core.evasion.tls_spoofing import TLSSpoofingManager
from core.evasion.stealth import StealthManager

# Engines & Verification
from core.engines.extractor import ContentExtractor
from core.engines.http_engine import HTTPEngine
from core.engines.browser_engine import BrowserEngine
from core.verification.http_verifier import HTTPVerifier

class Orchestrator:
    def __init__(self, config_path: str = "config.yaml"):
        # 1. Load Configuration
        with open(config_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)

        # 2. Initialize State Tracking
        # Format: { "https://target.com/api": {"sources": {"HTML", "JS"}, "status": "UNKNOWN"} }
        self.findings: Dict[str, Dict[str, Any]] = {}

    def _add_finding(self, url: str, source: str):
        """Thread-safe(ish, within async context) way to add a finding and track its source."""
        if url not in self.findings:
            self.findings[url] = {"sources": set(), "status": "UNKNOWN"}
        self.findings[url]["sources"].add(source)

    async def _fetch_initial_files(self, base_url: str, tls_manager: TLSSpoofingManager, proxy_manager: ProxyManager, stealth_manager: StealthManager, scope_validator: ScopeValidator, url_processor: URLProcessor, trap_detector: TrapDetector):
        """Phase 0: Fetch and parse robots.txt and sitemap.xml before the main crawl."""
        parsed_base = urllib.parse.urlparse(base_url)
        domain = parsed_base.netloc
        scheme = parsed_base.scheme or "https"
        
        proxy = proxy_manager.get_proxy_for_domain(domain)
        proxy_dict = proxy_manager.get_curl_proxy_format(proxy)
        session = tls_manager.get_session(domain, proxy_dict)

        targets_to_check = [
            (f"{scheme}://{domain}/robots.txt", "ROBOTS"),
            (f"{scheme}://{domain}/sitemap.xml", "SITEMAP")
        ]

        for url, source_type in targets_to_check:
            if not scope_validator.is_valid_target(url):
                continue

            try:
                await stealth_manager.apply_async_delay()
                response = await session.get(url, timeout=10)
                
                if response.status_code == 200:
                    text = response.text
                    
                    if source_type == "ROBOTS":
                        # Extract Disallow and Allow paths
                        paths = re.findall(r'^(?:Allow|Disallow):\s*(/.*)$', text, re.MULTILINE | re.IGNORECASE)
                        for path in paths:
                            clean_path = path.split('?')[0].strip() # Drop query params from robots paths
                            if clean_path and clean_path != '/':
                                full_url = urllib.parse.urljoin(base_url, clean_path)
                                normalized = url_processor.normalize_url(full_url, base_url=url)
                                if normalized and scope_validator.is_valid_target(normalized):
                                    path_q = url_processor.extract_path_and_query(normalized)
                                    if not trap_detector.is_trap(path_q):
                                        self._add_finding(normalized, "ROBOTS")
                                        
                    elif source_type == "SITEMAP":
                        # Extract <loc> tags
                        locs = re.findall(r'<loc>(.*?)</loc>', text, re.IGNORECASE)
                        for loc in locs:
                            normalized = url_processor.normalize_url(loc, base_url=url)
                            if normalized and scope_validator.is_valid_target(normalized):
                                path_q = url_processor.extract_path_and_query(normalized)
                                if not trap_detector.is_trap(path_q):
                                    self._add_finding(normalized, "SITEMAP")
                                    
            except Exception:
                # If robots or sitemap doesn't exist, just move on silently
                pass

    async def run(self, target_url: str, output_file: str, full_scope: bool = False, proxy_input: str = None, quiet_mode: bool = False):
        """
        The master execution pipeline.
        """
        display = DisplayManager(quiet_mode=quiet_mode)
        
        try:
            # =================================================================
            # INITIALIZATION
            # =================================================================
            display.log_info("Initializing modules and evasion infrastructure...")
            
            # Initialize Filters
            url_processor = URLProcessor(target_url)
            trap_detector = TrapDetector(self.config)
            scope_validator = ScopeValidator(target_url, self.config['evasion']['ssrf_blacklist'])
            
            # Initialize Evasion
            proxy_manager = ProxyManager(proxy_input, self.config['evasion'].get('proxy_cooldown_seconds', 300))
            tls_manager = TLSSpoofingManager(self.config)
            stealth_manager = StealthManager(self.config)
            
            # Initialize Engines
            extractor = ContentExtractor(self.config)
            http_engine = HTTPEngine(
                self.config, tls_manager, proxy_manager, stealth_manager,
                url_processor, trap_detector, scope_validator, extractor
            )
            browser_engine = BrowserEngine(
                self.config, proxy_manager, stealth_manager,
                url_processor, trap_detector, scope_validator, extractor
            )
            verifier = HTTPVerifier(self.config, tls_manager, proxy_manager, stealth_manager)
            exporter = Exporter(self.config, full_scope=full_scope)

            # Print Startup Box
            proxy_status = f"{proxy_manager.get_stats()['active_proxies']} active" if proxy_input else "Direct Connection"
            scope_status = "Full (Dirs + APIs + Endpoints)" if full_scope else "Directories Only"
            display.print_startup_box(target_url, self.config, proxy_status, scope_status)

            # =================================================================
            # PHASE 0: INITIAL HARVESTING
            # =================================================================
            display.log_phase(0, "Initial Harvesting (robots.txt & sitemap.xml)")
            await self._fetch_initial_files(
                target_url, tls_manager, proxy_manager, stealth_manager, 
                scope_validator, url_processor, trap_detector
            )
            display.log_success(f"Phase 0 Complete. Found {len(self.findings)} initial paths.")

            # =================================================================
            # PHASE 1: FAST HTTP DISCOVERY (The Machete)
            # =================================================================
            display.log_phase(1, "Fast HTTP Discovery & HTML Mapping")
            visited_urls, discovered_js_files = await http_engine.crawl(target_url)
            
            # Tag HTTP findings
            for url in visited_urls:
                self._add_finding(url, "HTML")
            for url in discovered_js_files:
                self._add_finding(url, "JS_FILE") # Tagged for reference, will be filtered later
                
            display.log_success(f"Phase 1 Complete. Mapped {len(visited_urls)} URLs, identified {len(discovered_js_files)} JS files.")

            # =================================================================
            # PHASE 2: DEEP RUNTIME EXECUTION (The Scalpel)
            # =================================================================
            if discovered_js_files or visited_urls:
                display.log_phase(2, "Deep Runtime Execution & Network Interception")
                # We pass the HTML pages and JS files to the browser engine to catch dynamic endpoints
                pages_to_execute = visited_urls.union(discovered_js_files)
                
                dynamic_endpoints = await browser_engine.execute_runtime_extraction(pages_to_execute)
                
                for url in dynamic_endpoints:
                    self._add_finding(url, "JS_RUNTIME")
                    
                display.log_success(f"Phase 2 Complete. Intercepted {len(dynamic_endpoints)} dynamic endpoints.")
            else:
                display.log_warning("No pages or JS files found to execute. Skipping Phase 1.")

            # =================================================================
            # PHASE 3: HTTP VERIFICATION & SOFT 404 DETECTION
            # =================================================================
            display.log_phase(3, "HTTP Verification & Soft 404 Filtering")
            
            # Convert findings dict to list of dicts for the verifier
            endpoints_to_verify = []
            for url, data in self.findings.items():
                # We don't verify the .js files themselves as endpoints, just the paths found inside them
                if url.lower().endswith('.js') or '.js?' in url.lower():
                    continue
                endpoints_to_verify.append({
                    "url": url,
                    "source": ", ".join(sorted(list(data["sources"]))),
                    "type": "UNKNOWN" # Will be classified by Exporter
                })

            verified_results = await verifier.verify_endpoints(endpoints_to_verify)
            display.log_success(f"Phase 3 Complete. Verified {len(verified_results)} live endpoints.")

            # =================================================================
            # PHASE 4: EXPORT & DELIVERY
            # =================================================================
            display.log_phase(4, "Formatting & Exporting Results")
       
            # Capture the filtered list returned by the exporter
            final_results = exporter.process_and_export(verified_results, output_file)
            count = len(final_results)
        
            if count > 0:
                display.log_export(output_file, count)
                # Print the FILTERED results to the terminal, matching the file
                display.print_results_table(final_results)
            else:
                display.log_warning("No valid endpoints matched the scope criteria.")
        except KeyboardInterrupt:
            display.log_error("\n[!] Execution interrupted by user. Initiating graceful shutdown...")
        except Exception as e:
            display.log_error(f"\n[!] Critical Error in Orchestrator: {e}")
        finally:
            # =================================================================
            # GRACEFUL TEARDOWN
            # =================================================================
            display.log_info("Cleaning up resources (closing sessions, browsers, and caches)...")
            try:
                await tls_manager.close_all_sessions()
                # Browser engine cleanup is handled internally in its execute method, 
                # but we ensure no dangling refs remain.
            except Exception:
                pass
            
            display.log_info("Shutdown complete.")

