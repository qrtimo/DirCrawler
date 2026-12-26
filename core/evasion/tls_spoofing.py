"""
DirCrawler - TLS Spoofing & HTTP/2 Enforcement Engine
Configures curl_cffi to impersonate real browser TLS fingerprints (JA3/JA4 bypass)
and manages session persistence for cookie tracking.
"""
import curl_cffi.requests
from typing import Optional, Dict, Any
import asyncio

class TLSSpoofingManager:
    def __init__(self, config: Dict[str, Any]):
        """
        Initializes the TLS spoofing manager.
        :param config: The loaded configuration dictionary.
        """
        self.config = config
        self.target_profile = config.get('stealth', {}).get('tls_profile', 'chrome131')
        
        # Pre-determine the safest available impersonation profile
        self.active_profile = self._resolve_safe_profile()
        
        # Session cache to maintain cookies and TLS sessions per domain
        # domain -> curl_cffi.requests.AsyncSession
        self.session_cache: Dict[str, curl_cffi.requests.AsyncSession] = {}

    def _resolve_safe_profile(self) -> str:
        """
        Checks if the target TLS profile exists in curl_cffi. 
        If not, falls back to the highest available Chrome profile to prevent crashes.
        """
        try:
            # curl_cffi stores available impersonation profiles in the BrowserType enum
            available_profiles = list(curl_cffi.requests.BrowserType.__members__.keys())
        except AttributeError:
            # Fallback if the library structure changes in a future update
            available_profiles = ["chrome120", "chrome131"]
        
        if self.target_profile in available_profiles:
            return self.target_profile
            
        # Hard Truth Fallback: If chrome150 isn't in the library yet, 
        # find the highest numbered chrome profile available.
        chrome_profiles = sorted(
            [p for p in available_profiles if p.startswith('chrome')],
            key=lambda x: int(''.join(filter(str.isdigit, x)) or 0),
            reverse=True
        )
        
        if chrome_profiles:
            fallback = chrome_profiles[0]
            print(f"[!] Warning: Target profile '{self.target_profile}' not found in curl_cffi. Falling back to '{fallback}'.")
            return fallback
            
        # Ultimate fallback if something is deeply wrong with the library
        return "chrome110" 

    def get_session(self, domain: str, proxy_dict: Optional[Dict[str, str]] = None) -> curl_cffi.requests.AsyncSession:
        """
        Retrieves a persistent, stealth-configured AsyncSession for a specific domain.
        If a session doesn't exist for this domain, it creates one and caches it.
        
        :param domain: The target domain (used for session stickiness).
        :param proxy_dict: The formatted proxy dictionary from ProxyManager.
        :return: A configured curl_cffi AsyncSession.
        """
        # 1. Check if we already have a cached session for this domain
        if domain in self.session_cache:
            session = self.session_cache[domain]
            # Update proxy if it changed (e.g., after a failover)
            if proxy_dict:
                session.proxies = proxy_dict
            return session

        # 2. Create a new stealth session
        # impersonate: Spoofs the exact TLS ClientHello (JA3/JA4) of the target browser.
        # timeout: Prevents hanging on slow/unresponsive WAFs.
        # verify: True ensures we don't accidentally MITM ourselves.
        # NOTE: We intentionally DO NOT set a custom User-Agent header here.
        # curl_cffi automatically generates the perfect matching UA, Sec-CH-UA, 
        # and Sec-Fetch headers based on the 'impersonate' profile. Overriding it 
        # would create a "Frankenstein" mismatch and trigger the WAF.
        session = curl_cffi.requests.AsyncSession(
            impersonate=self.active_profile,
            timeout=self.config.get('general', {}).get('page_timeout', 15),
            verify=True, 
            proxies=proxy_dict
        )
        
        # 3. Cache and return
        self.session_cache[domain] = session
        return session

    async def close_session(self, domain: str):
        """
        Safely closes and destroys the cached session for a domain.
        Releases underlying TCP/TLS connections and C-libcurl handles.
        """
        if domain in self.session_cache:
            session = self.session_cache.pop(domain)
            try:
                # curl_cffi AsyncSession requires closing to release resources
                if hasattr(session, 'close'):
                    session.close()
                elif hasattr(session, 'aclose'):
                    await session.aclose()
            except Exception:
                pass # Ignore errors during teardown

    async def close_all_sessions(self):
        """
        Safely closes all cached sessions. 
        MUST be called at the end of the tool's execution to prevent resource leaks.
        """
        domains = list(self.session_cache.keys())
        for domain in domains:
            await self.close_session(domain)
        self.session_cache.clear()

    def get_active_profile_name(self) -> str:
        """Returns the name of the active TLS profile for UI/Logging purposes."""
        return self.active_profile
