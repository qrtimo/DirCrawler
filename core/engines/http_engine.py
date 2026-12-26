"""
DirCrawler - Fast HTTP Discovery Engine (Phase 2)
The "Machete". Rapidly maps the site structure using stealth curl_cffi sessions.
Extracts standard links and identifies JavaScript files for the heavy Browser Engine.
"""
import asyncio
import urllib.parse
from typing import Set, Dict, Any, List, Tuple

# Import our custom modular components
from core.evasion.tls_spoofing import TLSSpoofingManager
from core.evasion.proxy_manager import ProxyManager
from core.evasion.stealth import StealthManager
from core.filters.url_processor import URLProcessor
from core.filters.trap_detector import TrapDetector
from core.filters.scope_validator import ScopeValidator
from core.engines.extractor import ContentExtractor

class HTTPEngine:
    def __init__(self, config: Dict[str, Any], 
                 tls_manager: TLSSpoofingManager,
                 proxy_manager: ProxyManager,
                 stealth_manager: StealthManager,
                 url_processor: URLProcessor,
                 trap_detector: TrapDetector,
                 scope_validator: ScopeValidator,
                 extractor: ContentExtractor):
        
        self.config = config
        self.tls_manager = tls_manager
        self.proxy_manager = proxy_manager
        self.stealth_manager = stealth_manager
        self.url_processor = url_processor
        self.trap_detector = trap_detector
        self.scope_validator = scope_validator
        self.extractor = extractor

        # Concurrency control to prevent the "Thundering Herd"
        self.max_concurrency = config.get('general', {}).get('concurrent_threads', 10)
        self.max_depth = config.get('general', {}).get('max_depth', 2)
        
        # State tracking
        self.visited_urls: Set[str] = set()
        self.discovered_js_files: Set[str] = set()
        
        # Async queue for the crawl frontier
        self.queue: asyncio.Queue = asyncio.Queue()

    async def _worker(self, worker_id: int):
        """
        The async worker loop. Pulls URLs from the queue, fetches them, 
        parses them, and adds new discoveries back to the queue.
        """
        while True:
            try:
                # Get the next task from the queue
                url, depth = await self.queue.get()
                
                try:
                    await self._process_url(url, depth, worker_id)
                except Exception as e:
                    # Catch-all to prevent a single bad URL from crashing the worker
                    pass 
                finally:
                    # Mark the task as done so the queue can track progress
                    self.queue.task_done()
                    
            except asyncio.CancelledError:
                break

    async def _process_url(self, url: str, depth: int, worker_id: int):
        """
        The core logic for fetching and parsing a single URL.
        """
        # 1. Deduplication & Depth Check
        if url in self.visited_urls or depth > self.max_depth:
            return
        self.visited_urls.add(url)

        # 2. Extract domain for session/proxy stickiness
        parsed = urllib.parse.urlparse(url)
        domain = parsed.netloc

        # 3. Get sticky proxy and stealth session
        proxy = self.proxy_manager.get_proxy_for_domain(domain)
        proxy_dict = self.proxy_manager.get_curl_proxy_format(proxy)
        session = self.tls_manager.get_session(domain, proxy_dict)

        # 4. Apply human-like stealth delay
        await self.stealth_manager.apply_async_delay()

        # 5. Execute the HTTP Request
        response = None
        try:
            response = await session.get(url, timeout=self.config.get('general', {}).get('page_timeout', 15))
            
            # 6. Handle WAF Blocks / Rate Limits (Proxy Failover)
            if response.status_code in (403, 429, 503):
                if proxy:
                    self.proxy_manager.report_failure(proxy)
                return
                
            # We only parse successful HTML responses
            if response.status_code != 200:
                return

        except Exception as e:
            # Connection errors, timeouts, etc.
            if proxy:
                self.proxy_manager.report_failure(proxy)
            return

        # 7. Parse the Content
        html_content = response.text
        extracted_data = self.extractor.extract_from_html(html_content)
        
        raw_urls = extracted_data.get("urls", set())
        raw_js_files = extracted_data.get("js_files", set())

        # 8. Process and Normalize JS Files
        for raw_js in raw_js_files:
            normalized_js = self.url_processor.normalize_url(raw_js, base_url=url)
            if normalized_js and self.scope_validator.is_valid_target(normalized_js):
                self.discovered_js_files.add(normalized_js)

        # 9. Process, Normalize, and Queue Standard URLs
        if depth < self.max_depth:
            for raw_url in raw_urls:
                normalized_url = self.url_processor.normalize_url(raw_url, base_url=url)
                
                if not normalized_url:
                    continue
                    
                # Check Scope & SSRF
                if not self.scope_validator.is_valid_target(normalized_url):
                    continue
                    
                # Check for Spider Traps
                path_and_query = self.url_processor.extract_path_and_query(normalized_url)
                if self.trap_detector.is_trap(path_and_query):
                    continue
                    
                # If it passes all checks, add it to the crawl queue
                if normalized_url not in self.visited_urls:
                    await self.queue.put((normalized_url, depth + 1))

    async def crawl(self, start_url: str) -> Tuple[Set[str], Set[str]]:
        """
        The master execution method. Starts the workers, seeds the queue, 
        and waits for the crawl to finish.
        
        :param start_url: The initial target URL to begin crawling.
        :return: A tuple containing (visited_urls, discovered_js_files).
        """
        # Normalize the start URL
        normalized_start = self.url_processor.normalize_url(start_url)
        if not normalized_start or not self.scope_validator.is_valid_target(normalized_start):
            return set(), set()

        # Seed the queue
        await self.queue.put((normalized_start, 1))

        # Start the worker pool
        workers = []
        for i in range(self.max_concurrency):
            task = asyncio.create_task(self._worker(i))
            workers.append(task)

        # Wait until all items in the queue have been processed
        await self.queue.join()

        # Cleanly shut down workers
        for worker in workers:
            worker.cancel()
            
        return self.visited_urls, self.discovered_js_files
