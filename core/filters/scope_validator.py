"""
DirCrawler - Scope Validator & SSRF Protection Engine
Ensures the crawler never leaves the target domain and never hits internal/private networks.
"""
import tldextract
import ipaddress
import dns.resolver
import urllib.parse
from typing import List, Dict, Set, Optional

class ScopeValidator:
    def __init__(self, target_domain: str, ssrf_blacklist: List[str]):
        """
        Initializes the scope validator.
        :param target_domain: The root target domain (e.g., 'example.com').
        :param ssrf_blacklist: List of CIDR strings from config.yaml to block.
        """
        # Clean and store the target domain
        self.target_domain = target_domain.lower().strip()
        
        # Extract the registered domain and suffix to prevent spoofing (e.g., evil-target.com)
        extracted = tldextract.extract(self.target_domain)
        self.target_registered_domain = f"{extracted.domain}.{extracted.suffix}".lower()
        
        # Initialize tldextract for fast, accurate URL parsing
        self.extractor = tldextract.TLDExtract(suffix_list_urls=None) # Disable remote updates for speed
        
        # =====================================================================
        # PRE-COMPUTE SSRF BLACKLIST (Crucial for performance)
        # =====================================================================
        # We convert the string CIDRs into ip_network objects ONCE at startup.
        # Doing this inside the loop for every URL would destroy performance.
        self.blacklist_networks = []
        for net_str in ssrf_blacklist:
            try:
                self.blacklist_networks.append(ipaddress.ip_network(net_str, strict=False))
            except ValueError:
                pass # Ignore invalid CIDR strings in config

        # =====================================================================
        # DNS CACHE (Prevents the 50,000 DNS query bottleneck)
        # =====================================================================
        # Maps hostname -> list of resolved IP strings
        self.dns_cache: Dict[str, List[str]] = {}
        
        # Initialize a lightweight DNS resolver
        self.dns_resolver = dns.resolver.Resolver()
        self.dns_resolver.lifetime = 3.0  # Short timeout to prevent hanging

    def is_in_scope(self, url: str) -> bool:
        """
        Checks if the URL belongs to the target domain or its valid subdomains.
        Prevents out-of-scope crawling and subdomain spoofing.
        """
        try:
            extracted = self.extractor(url)
            
            # Reconstruct the registered domain from the URL
            url_registered_domain = f"{extracted.domain}.{extracted.suffix}".lower()
            
            # 1. The registered domain MUST match exactly (Prevents evil-target.com)
            if url_registered_domain != self.target_registered_domain:
                return False
                
            return True
        except Exception:
            return False

    def _resolve_hostname(self, hostname: str) -> List[str]:
        """
        Resolves a hostname to a list of IP addresses, utilizing the DNS cache.
        """
        hostname = hostname.lower()
        
        # Check cache first
        if hostname in self.dns_cache:
            return self.dns_cache[hostname]
            
        resolved_ips = []
        
        # Resolve both IPv4 (A) and IPv6 (AAAA)
        for record_type in ['A', 'AAAA']:
            try:
                answers = self.dns_resolver.resolve(hostname, record_type)
                for rdata in answers:
                    resolved_ips.append(rdata.to_text())
            except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.NoNameservers, dns.exception.Timeout):
                continue
            except Exception:
                continue
                
        # Cache the result (even if empty, to prevent re-querying dead domains)
        self.dns_cache[hostname] = resolved_ips
        return resolved_ips

    def is_ssrf_safe(self, url: str) -> bool:
        """
        Checks if the URL resolves to a safe, public IP address.
        Blocks requests to internal networks, localhost, and cloud metadata IPs.
        """
        try:
            parsed = urllib.parse.urlparse(url)
            hostname = parsed.hostname
            
            if not hostname:
                return False
                
            # If the hostname is already an IP address, skip DNS resolution
            try:
                ip_obj = ipaddress.ip_address(hostname)
                resolved_ips = [hostname]
            except ValueError:
                # It's a domain name, resolve it (using cache)
                resolved_ips = self._resolve_hostname(hostname)
                
            # If we couldn't resolve any IPs, we can't verify it's safe.
            # (Strict security: block it. The HTTP engine will just get a dead link anyway).
            if not resolved_ips:
                return False

            # Check every resolved IP against the pre-computed blacklist
            for ip_str in resolved_ips:
                ip_obj = ipaddress.ip_address(ip_str)
                for network in self.blacklist_networks:
                    # Ensure we are comparing same IP versions (IPv4 vs IPv6)
                    if ip_obj.version == network.version and ip_obj in network:
                        return False # It's in the blacklist (SSRF detected)

            return True
        except Exception:
            return False

    def is_valid_target(self, url: str) -> bool:
        """
        The master validation method. Combines Scope and SSRF checks.
        This is the only method the Orchestrator and Engines need to call.
        """
        # 1. Must be in our target scope
        if not self.is_in_scope(url):
            return False
            
        # 2. Must not point to internal/private networks
        if not self.is_ssrf_safe(url):
            return False
            
        return True

    def get_cache_stats(self) -> Dict[str, int]:
        """Returns the number of cached DNS entries for UI/Logging purposes."""
        return {"cached_hostnames": len(self.dns_cache)}
