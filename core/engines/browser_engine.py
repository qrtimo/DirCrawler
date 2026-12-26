"""
DirCrawler - Deep Runtime Execution & Network Interception Engine (Phase 1)
The "Scalpel". Uses Playwright to render HTML, execute JavaScript, 
and intercept network traffic to catch dynamically concatenated endpoints.
"""
import asyncio
import urllib.parse
from typing import Set, Dict, Any, List
from playwright.async_api import async_playwright, Page, BrowserContext, Request

# Import our custom modular components
from core.evasion.proxy_manager import ProxyManager
from core.evasion.stealth import StealthManager
from core.filters.url_processor import URLProcessor
from core.filters.trap_detector import TrapDetector
from core.filters.scope_validator import ScopeValidator
from core.engines.extractor import ContentExtractor

class BrowserEngine:
    def __init__(self, config: Dict[str, Any], 
                 proxy_manager: ProxyManager,
                 stealth_manager: StealthManager,
                 url_processor: URLProcessor,
                 trap_detector: TrapDetector,
                 scope_validator: ScopeValidator,
                 extractor: ContentExtractor):
        
        self.config = config
        self.proxy_manager = proxy_manager
        self.stealth_manager = stealth_manager
        self.url_processor = url_processor
        self.trap_detector = trap_detector
        self.scope_validator = scope_validator
        self.extractor = extractor

        # Strict concurrency limit to prevent RAM exhaustion
        self.max_concurrent_pages = 2
        self.semaphore = asyncio.Semaphore(self.max_concurrent_pages)
        
        # State tracking
        self.intercepted_endpoints: Set[str] = set()
        
        # Context cache to maintain proxy stickiness and browser sessions
        # proxy_raw_string -> BrowserContext
        self.context_cache: Dict[str, BrowserContext] = {}
        self.browser = None

    async def _init_browser(self):
        """Launches the headless Chromium browser."""
        p = await async_playwright().start()
        self.browser = await p.chromium.launch(
            headless=True,
            args=[
                '--disable-blink-features=AutomationControlled', # Hides navigator.webdriver
                '--disable-dev-shm-usage',
                '--no-sandbox'
            ]
        )

    async def _get_or_create_context(self, domain: str) -> BrowserContext:
        """
        Gets or creates a Playwright BrowserContext for a specific domain.
        This ensures proxy stickiness and cookie persistence at the browser level.
        """
        proxy = self.proxy_manager.get_proxy_for_domain(domain)
        proxy_format = self.proxy_manager.get_playwright_proxy_format(proxy)
        
        # Use the proxy raw string as the cache key for stickiness
        cache_key = proxy["raw"] if proxy else "direct"
        
        if cache_key in self.context_cache:
            return self.context_cache[cache_key]

        # Create a new context with stealth settings
        context = await self.browser.new_context(
            user_agent=self.stealth_manager.get_random_user_agent(),
            viewport={"width": 1920, "height": 1080},
            ignore_https_errors=True,
            proxy=proxy_format
        )
        
        # Apply advanced stealth patches to hide automation
        await context.add_init_script("""
            // Override the navigator.webdriver property
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            
            // Override the chrome.runtime to prevent detection
            window.chrome = { runtime: {} };
            
            // Override permissions query
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) => (
                parameters.name === 'notifications' ?
                    Promise.resolve({ state: Notification.permission }) :
                    originalQuery(parameters)
            );
        """)
        
        self.context_cache[cache_key] = context
        return context

    async def _handle_dialog(self, dialog):
        """Auto-dismisses JavaScript alerts, confirms, and prompts to prevent hanging."""
        await dialog.dismiss()

    async def _auto_scroll(self, page: Page):
        """
        Simulates human scrolling to trigger lazy-loaded endpoints and images.
        """
        await page.evaluate("""
            async () => {
                await new Promise((resolve) => {
                    let totalHeight = 0;
                    let distance = 300;
                    let timer = setInterval(() => {
                        let scrollHeight = document.body.scrollHeight;
                        window.scrollBy(0, distance);
                        totalHeight += distance;
                        if (totalHeight >= scrollHeight) {
                            clearInterval(timer);
                            resolve();
                        }
                    }, 200); // Scroll every 200ms
                });
            }
        """)

    async def _process_page(self, url: str):
        """
        The core logic for loading a single page, intercepting network requests,
        and extracting DOM elements.
        """
        parsed = urllib.parse.urlparse(url)
        domain = parsed.netloc
        
        context = await self._get_or_create_context(domain)
        page = await context.new_page()
        
        # Attach dialog handler immediately to prevent freezes
        page.on("dialog", lambda dialog: asyncio.create_task(self._handle_dialog(dialog)))
        
        # Network Interception: Catch EVERY request the browser makes
        # This is how we catch dynamically concatenated API calls (e.g., fetch(baseUrl + "/api"))
        page_urls = set()
        
        def on_request(request: Request):
            req_url = request.url
            # We only care about XHR/Fetch requests or document navigations, 
            # ignoring static assets like images/css which the extractor already handles
            if request.resource_type in ["xhr", "fetch", "document"]:
                page_urls.add(req_url)
                
        page.on("request", on_request)

        try:
            # Apply human-like delay before loading
            await self.stealth_manager.apply_async_delay()
            
            # Navigate to the page
            await page.goto(url, wait_until="domcontentloaded", timeout=self.config.get('general', {}).get('page_timeout', 15) * 1000)
            
            # Wait a moment for dynamic JS to execute and fire XHRs
            await asyncio.sleep(1.5)
            
            # Auto-scroll to trigger lazy loaders
            await self._auto_scroll(page)
            
            # Wait for network to settle after scrolling
            await asyncio.sleep(1.0)

            # 1. Process Intercepted Network Requests (The Dynamic Endpoints)
            for intercepted_url in page_urls:
                normalized = self.url_processor.normalize_url(intercepted_url, base_url=url)
                if normalized and self.scope_validator.is_valid_target(normalized):
                    path_q = self.url_processor.extract_path_and_query(normalized)
                    if not self.trap_detector.is_trap(path_q):
                        self.intercepted_endpoints.add(normalized)

            # 2. Extract from the Rendered DOM (The Static/HTML Endpoints)
            html_content = await page.content()
            extracted_data = self.extractor.extract_from_html(html_content)
            
            for raw_url in extracted_data.get("urls", set()):
                normalized = self.url_processor.normalize_url(raw_url, base_url=url)
                if normalized and self.scope_validator.is_valid_target(normalized):
                    path_q = self.url_processor.extract_path_and_query(normalized)
                    if not self.trap_detector.is_trap(path_q):
                        self.intercepted_endpoints.add(normalized)

        except Exception as e:
            # Playwright throws TimeoutError or Error for bad URLs/connections.
            # We catch it, report proxy failure if applicable, and move on.
            err_str = str(e)
            if "Timeout" in err_str or "net::" in err_str:
                proxy = self.proxy_manager.get_proxy_for_domain(domain)
                if proxy:
                    self.proxy_manager.report_failure(proxy)
        finally:
            # Always close the page to free memory
            await page.close()

    async def execute_runtime_extraction(self, html_pages: Set[str]) -> Set[str]:
        """
        The master execution method. Launches the browser, processes the HTML pages
        to catch dynamic endpoints, and returns the deduplicated set of findings.
        
        :param html_pages: Set of normalized HTML page URLs found by the HTTPEngine.
        :return: Set of newly discovered, normalized endpoints.
        """
        if not html_pages:
            return set()

        await self._init_browser()
        
        try:
            # Create a pool of worker tasks with strict concurrency limits
            tasks = []
            for url in html_pages:
                tasks.append(self._run_limited_task(url))
                
            # Wait for all pages to be processed
            await asyncio.gather(*tasks, return_exceptions=True)
            
        finally:
            # Cleanup: Close all contexts and the browser to prevent memory leaks
            for context in self.context_cache.values():
                await context.close()
            if self.browser:
                await self.browser.close()
                
        return self.intercepted_endpoints

    async def _run_limited_task(self, url: str):
        """Wraps the page processing in a semaphore to limit concurrent browser tabs."""
        async with self.semaphore:
            await self._process_page(url)
