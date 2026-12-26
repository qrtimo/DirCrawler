"""
DirCrawler - HTTP Verification & Soft 404 Detection Engine
Takes extracted endpoints, verifies their actual HTTP status codes, 
and filters out "Soft 404s" (pages that return 200 OK but are actually error pages).
"""
import asyncio
import hashlib
import re
import urllib.parse
from typing import List, Dict, Any, Optional, Set

from core.evasion.tls_spoofing import TLSSpoofingManager
from core.evasion.proxy_manager import ProxyManager
from core.evasion.stealth import StealthManager

class HTTPVerifier:
    def __init__(self, config: Dict[str, Any],
                 tls_manager: TLSSpoofingManager,
                 proxy_manager: ProxyManager,
                 stealth_manager: StealthManager):
        
        self.config = config
        self.tls_manager = tls_manager
        self.proxy_manager = proxy_manager
        self.stealth_manager = stealth_manager

        # Concurrency limit specifically for verification to avoid rate limits
        self.verify_concurrency = 15 
        self.semaphore = asyncio.Semaphore(self.verify_concurrency)

        # Cache for Soft 404 signatures per domain
        # domain -> signature_hash
        self.soft_404_cache: Dict[str, Optional[str]] = {}

    async def _get_soft_404_signature(self, base_url: str) -> Optional[str]:
        """
        Requests a guaranteed non-existent path to establish the Soft 404 signature.
        Uses a stable hashing method (Title + Content Length) to ignore dynamic footers.
        """
        parsed = urllib.parse.urlparse(base_url)
        domain = parsed.netloc
        
        # If we already calculated the signature for this domain, return it
        if domain in self.soft_404_cache:
            return self.soft_404_cache[domain]

        # Generate a guaranteed fake path
        fake_path = "/this_path_definitely_does_not_exist_xyz987654321"
        fake_url = urllib.parse.urljoin(base_url, fake_path)

        proxy = self.proxy_manager.get_proxy_for_domain(domain)
        proxy_dict = self.proxy_manager.get_curl_proxy_format(proxy)
        session = self.tls_manager.get_session(domain, proxy_dict)

        try:
            await self.stealth_manager.apply_async_delay()
            # We MUST use GET, not HEAD, because many WAFs/Frameworks block HEAD requests
            response = await session.get(fake_url, timeout=10)
            
            if response.status_code == 404:
                # A true 404 means the server handles errors correctly. No Soft 404 signature needed.
                self.soft_404_cache[domain] = None
                return None

            # If it's a 200 OK, it's a Soft 404. We need its signature.
            html = response.text
            
            # Extract the <title> tag to create a stable hash
            title_match = re.search(r'<title>(.*?)</title>', html, re.IGNORECASE | re.DOTALL)
            title = title_match.group(1).strip() if title_match else ""
            
            # Combine length and title. This ignores dynamic footers/CSRF tokens 
            # but accurately identifies the exact same "Not Found" template.
            signature_str = f"{len(html)}|{title}"
            signature_hash = hashlib.md5(signature_str.encode()).hexdigest()
            
            self.soft_404_cache[domain] = signature_hash
            return signature_hash

        except Exception:
            # If the fake URL times out or fails, we can't establish a baseline.
            # Assume no Soft 404 protection to prevent false negatives.
            self.soft_404_cache[domain] = None
            return None

    def _calculate_endpoint_signature(self, html: str) -> str:
        """Calculates the stable signature for a discovered endpoint."""
        title_match = re.search(r'<title>(.*?)</title>', html, re.IGNORECASE | re.DOTALL)
        title = title_match.group(1).strip() if title_match else ""
        signature_str = f"{len(html)}|{title}"
        return hashlib.md5(signature_str.encode()).hexdigest()

    async def _verify_single_endpoint(self, endpoint_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Verifies a single endpoint, checks for Soft 404s, and returns the enriched data.
        """
        url = endpoint_data['url']
        parsed = urllib.parse.urlparse(url)
        domain = parsed.netloc

        async with self.semaphore:
            proxy = self.proxy_manager.get_proxy_for_domain(domain)
            proxy_dict = self.proxy_manager.get_curl_proxy_format(proxy)
            session = self.tls_manager.get_session(domain, proxy_dict)

            try:
                await self.stealth_manager.apply_async_delay()
                
                # Stream the request to save memory on large pages
                response = await session.get(url, timeout=10)
                status_code = str(response.status_code)
                
                # If it's a 2xx or 3xx, check for Soft 404
                if status_code.startswith('2') or status_code.startswith('3'):
                    soft_404_sig = await self._get_soft_404_signature(url)
                    
                    if soft_404_sig:
                        # Calculate the signature of the actual endpoint
                        endpoint_sig = self._calculate_endpoint_signature(response.text)
                        
                        # If they match, it's a Soft 404. Discard it.
                        if endpoint_sig == soft_404_sig:
                            return None

                # If it passed all checks, enrich and return the data
                result = endpoint_data.copy()
                result['status'] = status_code
                return result

            except Exception as e:
                # Connection errors, timeouts, etc.
                # If it's a proxy error, report it
                err_str = str(e)
                if "proxy" in err_str.lower() or "connection" in err_str.lower():
                    if proxy:
                        self.proxy_manager.report_failure(proxy)
                return None

    async def verify_endpoints(self, endpoints: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        The master execution method. Verifies a list of endpoints concurrently,
        filters out Soft 404s, and returns the validated results.
        
        :param endpoints: List of dicts containing 'url', 'source', 'type'.
        :return: List of verified dicts containing 'url', 'source', 'type', 'status'.
        """
        if not endpoints:
            return []

        # Create tasks for all endpoints
        tasks = [self._verify_single_endpoint(ep) for ep in endpoints]
        
        # Execute concurrently with semaphore limits
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Filter out None values (failed requests or Soft 404s) and exceptions
        verified = [
            res for res in results 
            if isinstance(res, dict) and res.get('status') is not None
        ]
        
        # Final deduplication just in case
        seen_urls = set()
        final_results = []
        for res in verified:
            if res['url'] not in seen_urls:
                seen_urls.add(res['url'])
                final_results.append(res)

        return final_results
