"""
DirCrawler - Smart Proxy Manager & Evasion Infrastructure
Handles proxy parsing, session stickiness, dynamic failover, and format translation
between curl_cffi and Playwright.
"""
import urllib.parse
import time
import random
import re
from typing import Optional, Dict, List, Any

class ProxyManager:
    def __init__(self, proxy_input: Optional[str] = None, cooldown_seconds: int = 300):
        """
        Initializes the proxy manager.
        :param proxy_input: None (direct connection), a single proxy string, or a file path.
        :param cooldown_seconds: How long a failed proxy stays in the penalty box.
        """
        self.cooldown_seconds = cooldown_seconds
        
        # Core data structures
        self.proxies: List[Dict[str, Any]] = []
        self.domain_sessions: Dict[str, Dict[str, Any]] = {}  # domain -> assigned proxy
        self.cooldowns: Dict[str, float] = {}                 # proxy_raw -> timestamp to unblock
        
        # Load and parse proxies if provided
        if proxy_input:
            self._load_proxies(proxy_input)

    def _load_proxies(self, proxy_input: str):
        """Parses a single proxy string or reads a text file of proxies."""
        raw_proxies = []
        
        # Check if it's a file path
        try:
            with open(proxy_input, 'r') as f:
                raw_proxies = [line.strip() for line in f if line.strip() and not line.startswith('#')]
        except (FileNotFoundError, IsADirectoryError, PermissionError):
            # It's not a file, treat it as a single proxy string
            raw_proxies = [proxy_input.strip()]

        for raw in raw_proxies:
            parsed = self._parse_proxy_string(raw)
            if parsed:
                self.proxies.append(parsed)
                
        if not self.proxies and proxy_input:
            print(f"[!] Warning: No valid proxies could be parsed from the input.")

    def _parse_proxy_string(self, raw: str) -> Optional[Dict[str, Any]]:
        """
        Robustly parses proxy strings like:
        - http://user:pass@1.2.3.4:8080
        - socks5://1.2.3.4:8080
        - 1.2.3.4:8080 (defaults to http)
        """
        if not raw:
            return None

        # If no scheme is provided, default to http
        if '://' not in raw:
            raw = f"http://{raw}"

        try:
            parsed = urllib.parse.urlparse(raw)
            
            scheme = parsed.scheme.lower()
            if scheme not in ('http', 'https', 'socks5', 'socks5h'):
                return None

            host = parsed.hostname
            port = parsed.port
            
            if not host or not port:
                return None

            return {
                "raw": raw,
                "scheme": scheme,
                "host": host,
                "port": port,
                "username": urllib.parse.unquote(parsed.username) if parsed.username else None,
                "password": urllib.parse.unquote(parsed.password) if parsed.password else None
            }
        except Exception:
            return None

    def _clean_cooldowns(self):
        """Removes proxies from the cooldown penalty box if their time is up."""
        current_time = time.time()
        expired = [p for p, expiry in self.cooldowns.items() if current_time >= expiry]
        for p in expired:
            del self.cooldowns[p]

    def _get_available_proxy(self) -> Optional[Dict[str, Any]]:
        """Returns a random proxy that is not currently in cooldown."""
        self._clean_cooldowns()
        
        available = [p for p in self.proxies if p["raw"] not in self.cooldowns]
        
        if not available:
            # Hard Truth: If all proxies are in cooldown, we must either stall or fallback.
            # We fallback to direct connection (None) to prevent the tool from freezing, 
            # but this is a last resort.
            return None 
            
        return random.choice(available)

    def get_proxy_for_domain(self, domain: str) -> Optional[Dict[str, Any]]:
        """
        Gets the sticky proxy for a specific domain. 
        If the domain doesn't have one, or its current one failed, it assigns a new one.
        """
        if not self.proxies:
            return None

        # 1. Check if domain already has a sticky session
        if domain in self.domain_sessions:
            assigned_proxy = self.domain_sessions[domain]
            # If it's not in cooldown, keep using it (Session Stickiness)
            if assigned_proxy["raw"] not in self.cooldowns:
                return assigned_proxy

        # 2. Assign a new available proxy to this domain
        new_proxy = self._get_available_proxy()
        if new_proxy:
            self.domain_sessions[domain] = new_proxy
            return new_proxy
            
        return None

    def report_failure(self, proxy: Dict[str, Any]):
        """
        Puts a proxy into the cooldown penalty box and clears its domain sessions.
        Called by the engines when a proxy returns 403, 429, or times out.
        """
        if not proxy:
            return
            
        raw = proxy["raw"]
        self.cooldowns[raw] = time.time() + self.cooldown_seconds
        
        # Clear any domain sessions tied to this failed proxy so they get reassigned
        domains_to_clear = [d for d, p in self.domain_sessions.items() if p["raw"] == raw]
        for d in domains_to_clear:
            del self.domain_sessions[d]

    # =====================================================================
    # FORMAT TRANSLATORS (The Bridge between Engines)
    # =====================================================================

    def get_curl_proxy_format(self, proxy: Optional[Dict[str, Any]]) -> Optional[Dict[str, str]]:
        """
        Formats the proxy for curl_cffi / httpx / requests.
        Returns: {"http": "http://user:pass@host:port", "https": "http://user:pass@host:port"}
        """
        if not proxy:
            return None
            
        # Reconstruct the raw URL for the HTTP libraries
        auth = ""
        if proxy["username"] and proxy["password"]:
            auth = f"{proxy['username']}:{proxy['password']}@"
        elif proxy["username"]:
            auth = f"{proxy['username']}@"
            
        proxy_url = f"{proxy['scheme']}://{auth}{proxy['host']}:{proxy['port']}"
        
        return {
            "http": proxy_url,
            "https": proxy_url
        }

    def get_playwright_proxy_format(self, proxy: Optional[Dict[str, Any]]) -> Optional[Dict[str, str]]:
        """
        Formats the proxy for Playwright's browser context.
        Returns: {"server": "http://host:port", "username": "user", "password": "pass"}
        """
        if not proxy:
            return None
            
        pw_format = {
            "server": f"{proxy['scheme']}://{proxy['host']}:{proxy['port']}"
        }
        
        if proxy["username"]:
            pw_format["username"] = proxy["username"]
        if proxy["password"]:
            pw_format["password"] = proxy["password"]
            
        return pw_format

    def get_stats(self) -> Dict[str, int]:
        """Returns current proxy pool statistics for the UI."""
        self._clean_cooldowns()
        return {
            "total_proxies": len(self.proxies),
            "active_proxies": len(self.proxies) - len(self.cooldowns),
            "cooldown_proxies": len(self.cooldowns),
            "sticky_sessions": len(self.domain_sessions)
        }
