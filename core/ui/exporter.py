"""
DirCrawler - Output Formatting & Export Engine
Handles final classification, scope filtering, deduplication, and file export.
"""
import os
import re
from typing import List, Dict, Any, Set
import warnings
from bs4 import XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

class Exporter:
    def __init__(self, config: Dict[str, Any], full_scope: bool = False):
        """
        Initializes the exporter.
        :param config: The loaded configuration dictionary.
        :param full_scope: If True, outputs APIs and endpoints. If False, only directories.
        """
        self.config = config
        self.full_scope = full_scope
        
        # Load static extensions to ignore from config
        self.ignore_extensions = tuple(
            config.get('filters', {}).get('ignore_output_extensions', [])
        )

    def _is_static_asset(self, url: str) -> bool:
        """
        Checks if the URL is a static asset that should be excluded from final output.
        """
        url_lower = url.lower().split('?')[0] # Ignore query params for extension check
        return url_lower.endswith(self.ignore_extensions)

    def _classify_url(self, url: str) -> str:
        """
        Heuristically classifies a URL as 'DIR', 'API', or 'ENDPOINT'.
        """
        # Split the URL into path and query
        parts = url.split('?', 1)
        path_part = parts[0].lower()
        query_part = parts[1].lower() if len(parts) > 1 else ""
        
        # We check the ENTIRE URL (including query params) for API indicators,
        # because APIs often hide in query strings (e.g., ?rest_route=/wp/v2/...)
        full_url_lower = url.lower()
        
        # 1. API Heuristics (Checks the full URL)
        if ('/api/' in full_url_lower or 
            '/v1/' in full_url_lower or 
            '/v2/' in full_url_lower or 
            '/graphql' in full_url_lower or 
            'wp-json' in full_url_lower or 
            'rest_route' in full_url_lower or 
            path_part.endswith(('.json', '.xml'))):
            return 'API'
            
        # 2. Directory Heuristics: 
        # MUST end with '/' AND must NOT have a query string (no '?')
        if path_part.endswith('/') and not query_part:
            return 'DIR'
            
        # 3. Endpoint Heuristics: Everything else (dynamic routes, files, query strings)
        return 'ENDPOINT'

    def _filter_by_scope(self, results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Filters results based on the --full-scope CLI argument.
        """
        filtered = []
        for res in results:
            url = res['url']
            
            # Always drop static assets
            if self._is_static_asset(url):
                continue
                
            # If NOT full scope, Only keep DIR and API. Drop ENDPOINT.
            if not self.full_scope:
                classification = self._classify_url(url)
                if classification not in ('DIR', 'API'):
                    continue
                # Also drop URLs with heavy query parameters if not in full scope
                if '?' in url and len(url.split('?')[1].split('&')) > 2:
                    continue
                    
            filtered.append(res)
            
        return filtered

    def process_and_export(self, results: List[Dict[str, Any]], output_file: str) -> List[Dict[str, Any]]:
        """
        The master execution method. Classifies, filters, deduplicates, and exports results.
        """
        if not results:
            return 0

        # THE FIX: Classify ALL results in-place FIRST. 
        # This ensures the terminal table (which prints the original list) gets the correct type,
        # instead of showing "UNKNOWN" for items that are about to be filtered out.
        for res in results:
            res['type'] = self._classify_url(res['url'])

        # 1. Filter by scope and static assets
        scoped_results = self._filter_by_scope(results)
        
        # 2. Deduplicate (Classification is already done above)
        seen_urls: Set[str] = set()
        final_entries = []
        
        for res in scoped_results:
            url = res['url']
            
            # Normalize URL for deduplication
            norm_url = url.rstrip('/')
            if norm_url in seen_urls:
                continue
                
            seen_urls.add(norm_url)
            final_entries.append(res)

        # 3. Sort the final entries (DIR -> API -> ENDPOINT)
        type_order = {'DIR': 1, 'API': 2, 'ENDPOINT': 3}
        final_entries.sort(key=lambda x: (type_order.get(x['type'], 4), x['url']))

        # 4. Write to file with a clean, aligned layout
        try:
            os.makedirs(os.path.dirname(os.path.abspath(output_file)) or '.', exist_ok=True)
            
            with open(output_file, 'w', encoding='utf-8') as f:
                # Write a clean header and aligned columns for the text file
                f.write(f"{'SOURCE':<18} | {'TYPE':<10} | {'STATUS':<6} | URL\n")
                f.write("-" * 90 + "\n")
                
                for entry in final_entries:
                    # Clean up the source string (e.g., "HTML, JS_RUNTIME" -> "HTML/JS_RUNTIME")
                    source_str = entry['source'].replace(', ', '/')
                    
                    # Write perfectly aligned columns using fixed widths
                    line = f"{source_str:<18} | {entry['type']:<10} | {entry['status']:<6} | {entry['url']}\n"
                    f.write(line)
                    
            return final_entries
            
        except Exception as e:
            print(f"[!] Error writing to output file '{output_file}': {e}")
            return 0
