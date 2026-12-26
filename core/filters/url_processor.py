"""
DirCrawler - URL Processor & Canonicalization Engine
Handles relative-to-absolute resolution, normalization, and deduplication preparation.
"""
import urllib.parse
import re
from typing import Optional, List

class URLProcessor:
    def __init__(self, target_domain: str):
        """
        Initializes the URL processor.
        :param target_domain: The base target domain (used for scope validation later).
        """
        self.target_domain = target_domain.lower()
        
        # Pre-compile regex to instantly drop non-HTTP schemes caught by regex extractors
        self.invalid_scheme_pattern = re.compile(
            r'^(javascript|mailto|tel|data|blob|file|ftp):', 
            re.IGNORECASE
        )

    def normalize_url(self, raw_url: str, base_url: Optional[str] = None) -> Optional[str]:
        """
        Takes a raw extracted URL (which might be relative or messy) and returns a 
        clean, canonicalized, absolute URL. Returns None if the URL is invalid.
        
        :param raw_url: The raw string extracted from HTML/JS.
        :param base_url: The URL of the page/JS file where the raw_url was found.
        :return: Normalized absolute URL string, or None.
        """
        if not raw_url or not isinstance(raw_url, str):
            return None

        # 1. Clean up whitespace and strip surrounding quotes (common regex artifact)
        raw_url = raw_url.strip().strip('"').strip("'").strip()

        if not raw_url:
            return None

        # 2. Instantly drop invalid schemes (javascript:, mailto:, etc.)
        if self.invalid_scheme_pattern.match(raw_url):
            return None

        # 3. Resolve relative URLs to absolute URLs
        if base_url:
            # urljoin perfectly handles ../, ./, /, and protocol-relative //
            raw_url = urllib.parse.urljoin(base_url, raw_url)

        # 4. Parse the URL into its components
        parsed = urllib.parse.urlparse(raw_url)

        # 5. Ensure it's a web protocol (HTTP or HTTPS)
        if parsed.scheme not in ('http', 'https', ''):
            return None

        # If scheme is still missing (e.g., just a path was passed without base_url), it's invalid
        scheme = parsed.scheme or 'https'
        
        # 6. Safely extract and lowercase the hostname
        hostname = parsed.hostname
        if not hostname:
            return None
            
        hostname = hostname.lower()

        # 7. Safely handle ports (Avoids the ':8080' -> '80' string replace bug)
        port = parsed.port
        netloc = hostname 
        
        if port:
            # Drop default ports to prevent duplicate crawling
            if (scheme == 'http' and port == 80) or (scheme == 'https' and port == 443):
                pass 
            else:
                netloc = f"{hostname}:{port}"

        # 8. Normalize the path
        path = parsed.path
        if not path:
            path = '/'
        
        # Remove trailing slashes to prevent /admin and /admin/ from being crawled twice
        # Exception: Keep the slash if it's the root path '/'
        if len(path) > 1 and path.endswith('/'):
            path = path.rstrip('/')

        # 9. Sort query parameters alphabetically for strict deduplication
        # (e.g., ?b=2&a=1 becomes ?a=1&b=2)
        query = parsed.query
        if query:
            # parse_qsl handles edge cases like ?key= (blank values) correctly
            params = urllib.parse.parse_qsl(query, keep_blank_values=True)
            sorted_params = sorted(params, key=lambda x: x[0])
            query = urllib.parse.urlencode(sorted_params)

        # 10. Reconstruct the final URL (Fragment/Hash is intentionally dropped)
        normalized_url = urllib.parse.urlunparse((
            scheme,
            netloc,
            path,
            parsed.params,  # Rarely used in modern web, but preserved for completeness
            query,
            ''              # Fragment (#section) is removed to prevent duplicate page loads
        ))

        return normalized_url

    def extract_path_and_query(self, normalized_url: str) -> str:
        """
        Extracts just the path and query from a normalized URL.
        Useful for Trap Detection and Scope Validation, which only care about 
        the endpoint structure, not the domain.
        
        :param normalized_url: A fully normalized URL.
        :return: String containing path + query (e.g., '/api/v1/users?limit=10')
        """
        parsed = urllib.parse.urlparse(normalized_url)
        path = parsed.path or '/'
        query = f"?{parsed.query}" if parsed.query else ""
        return f"{path}{query}"

    def batch_normalize(self, raw_urls: List[str], base_url: Optional[str] = None) -> List[str]:
        """
        Processes a list of raw URLs, normalizes them, and returns a deduplicated list.
        
        :param raw_urls: List of raw extracted strings.
        :param base_url: The base URL for relative resolution.
        :return: List of unique, normalized URLs.
        """
        seen = set()
        valid_urls = []
        
        for raw in raw_urls:
            normalized = self.normalize_url(raw, base_url)
            if normalized and normalized not in seen:
                seen.add(normalized)
                valid_urls.append(normalized)
                
        return valid_urls
