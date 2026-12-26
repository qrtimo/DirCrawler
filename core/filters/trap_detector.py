"""
DirCrawler - Spider Trap Detector & Heuristic Engine
Identifies and drops URLs that lead to infinite loops, calendar traps, 
pagination traps, and session-ID combinatorial explosions.
"""
import re
import urllib.parse
from typing import List, Dict, Any

class TrapDetector:
    def __init__(self, config: Dict[str, Any]):
        """
        Initializes the trap detector with user-defined regex and built-in heuristics.
        :param config: The loaded configuration dictionary.
        """
        self.config = config
        
        # 1. Compile user-defined trap patterns from config.yaml for maximum speed
        raw_patterns = config.get('filters', {}).get('trap_patterns', [])
        self.compiled_patterns = []
        for pattern in raw_patterns:
            try:
                self.compiled_patterns.append(re.compile(pattern, re.IGNORECASE))
            except re.error as e:
                print(f"[!] Warning: Invalid regex in config.yaml trap_patterns ('{pattern}'): {e}")

        # 2. Built-in Heuristic: Calendar/Date Traps
        # Matches paths like /2023/10/24 or /events/2023/10/24/15
        self.date_pattern = re.compile(r'/\d{4}/\d{1,2}/\d{1,2}(/\d{1,2})?')

        # 3. Built-in Heuristic: High-Entropy Path Segments (Session IDs/Tokens)
        # If a path segment is extremely long and contains both letters and numbers, 
        # it's likely a session ID or CSRF token accidentally leaked into the URL.
        self.high_entropy_pattern = re.compile(r'^(?=.*[a-zA-Z])(?=.*\d)[a-zA-Z0-9]{24,}$')

        # 4. Built-in Heuristic: Common Pagination/Sorting Parameters
        # We don't drop them entirely, but if the value is a massive number, it's a trap.
        self.pagination_params = {'page', 'p', 'pagenum', 'pg', 'offset', 'start'}

    def is_trap(self, path_and_query: str) -> bool:
        """
        Analyzes a normalized path + query string to determine if it's a spider trap.
        
        :param path_and_query: e.g., '/api/v1/users?page=9999' or '/events/2023/10/24'
        :return: True if it's a trap and should be dropped, False otherwise.
        """
        if not path_and_query:
            return False

        # =====================================================================
        # CHECK 1: User-Defined Config Regex Patterns
        # =====================================================================
        for pattern in self.compiled_patterns:
            if pattern.search(path_and_query):
                return True

        # =====================================================================
        # CHECK 2: Built-in Date/Calendar Trap Heuristic
        # =====================================================================
        if self.date_pattern.search(path_and_query):
            return True

        # =====================================================================
        # CHECK 3: Built-in High-Entropy / Session ID Trap Heuristic
        # =====================================================================
        # Split the path into segments and check each one
        path_only = path_and_query.split('?')[0]
        segments = path_only.strip('/').split('/')
        
        for segment in segments:
            if not segment:
                continue
            # If a segment looks like a massive random hash/token, drop it
            if self.high_entropy_pattern.match(segment):
                return True

        # =====================================================================
        # CHECK 4: Built-in Pagination & Combinatorial Explosion Heuristics
        # =====================================================================
        parsed = urllib.parse.urlparse(path_and_query)
        query = parsed.query
        
        if query:
            params = urllib.parse.parse_qsl(query, keep_blank_values=True)
            
            # Trap A: Too many query parameters (Filter/Sort explosion)
            # If a URL has more than 6 parameters, it's likely a faceted search 
            # (e.g., ?color=red&size=M&sort=price&brand=X...) which creates millions of combos.
            if len(params) > 6:
                return True

            # Trap B: Massive pagination numbers
            for key, value in params:
                if key.lower() in self.pagination_params:
                    try:
                        # If the page number is greater than 50, it's an infinite pagination trap.
                        # Legitimate pagination rarely goes beyond 50 without using cursors.
                        if int(value) > 50:
                            return True
                    except ValueError:
                        # If it's not a number (e.g., cursor tokens), check length
                        if len(value) > 32:
                            return True

        return False

    def batch_filter(self, paths_and_queries: List[str]) -> List[str]:
        """
        Filters a list of paths/queries, returning only the safe, non-trap URLs.
        
        :param paths_and_queries: List of path+query strings.
        :return: Filtered list of safe paths.
        """
        safe_paths = []
        for path_q in paths_and_queries:
            if not self.is_trap(path_q):
                safe_paths.append(path_q)
        return safe_paths
