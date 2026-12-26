"""
DirCrawler - Content Extraction Engine
The "dumb" parser. Extracts raw paths, URLs, and JS file references from HTML and JS text.
Does NOT normalize or validate URLs (that is the job of the URLProcessor).
"""
import re
from bs4 import BeautifulSoup
from typing import Set, Dict, List, Any

class ContentExtractor:
    def __init__(self, config: Dict[str, Any]):
        """
        Initializes the extractor with pre-compiled Regex patterns for maximum speed.
        :param config: The loaded configuration dictionary.
        """
        self.config = config
        
        # Pre-compile JavaScript Regex patterns
        # Hard Truth: We use a multi-pattern approach. No single regex catches everything.
        self.js_patterns = self._compile_js_patterns()

    def _compile_js_patterns(self) -> List[re.Pattern]:
        """
        Compiles a robust set of Regex patterns to extract paths from JavaScript.
        """
        patterns = []
        
        # Pattern 1: Root/Absolute paths (e.g., "/api/v1/users", "/admin/dashboard?id=1")
        # Looks for strings starting with / inside quotes, containing alphanumeric, -, _, .
        p1 = re.compile(
            r"""(?:"|'|`)(/(?:[a-zA-Z0-9_\-]+/)*[a-zA-Z0-9_\-]+(?:\.[a-zA-Z0-9_\-]+)?(?:\?[a-zA-Z0-9_\-=&]+)?)(?:"|'|`|\s|$)""",
            re.IGNORECASE
        )
        patterns.append(p1)

        # Pattern 2: API/Relative paths without leading slash (e.g., "api/v1/users", "graphql/query")
        # Specifically targets common API prefixes to avoid catching random words.
        p2 = re.compile(
            r"""(?:"|'|`)((?:api|v[0-9]+|rest|graphql|ajax|wp-json)[a-zA-Z0-9_\-./]+(?:\?[a-zA-Z0-9_\-=&]+)?)(?:"|'|`|\s|$)""",
            re.IGNORECASE
        )
        patterns.append(p2)

        # Pattern 3: Full URLs (e.g., "https://target.com/admin")
        # Useful for finding externalized assets or cross-domain API calls.
        p3 = re.compile(
            r"""(?:"|'|`)(https?://[a-zA-Z0-9_\-\.]+(?:/[a-zA-Z0-9_\-./]*)?(?:\?[a-zA-Z0-9_\-=&]+)?)(?:"|'|`|\s|$)""",
            re.IGNORECASE
        )
        patterns.append(p3)

        return patterns

    def extract_from_html(self, html_content: str) -> Dict[str, Set[str]]:
        """
        Parses raw HTML and extracts links, forms, and script sources.
        
        :param html_content: Raw HTML string.
        :return: Dictionary with 'urls' (general paths) and 'js_files' (specifically .js URLs).
        """
        results = {
            "urls": set(),
            "js_files": set()
        }

        if not html_content:
            return results

        try:
            # lxml is significantly faster than html.parser for large DOMs
            soup = BeautifulSoup(html_content, "lxml")
        except Exception:
            # Fallback if lxml is somehow missing or fails on malformed HTML
            soup = BeautifulSoup(html_content, "html.parser")

        # 1. Extract standard links and actions
        for tag in soup.find_all(['a', 'form', 'iframe', 'link', 'area']):
            attr = None
            if tag.name == 'form':
                attr = tag.get('action')
            elif tag.name == 'link':
                attr = tag.get('href')
            else:
                attr = tag.get('href') or tag.get('src')

            if attr and isinstance(attr, str):
                attr = attr.strip()
                if attr:
                    # Separate JS files so the engine can route them to the deep parser
                    if attr.lower().endswith('.js') or '.js?' in attr.lower():
                        results["js_files"].add(attr)
                    else:
                        results["urls"].add(attr)

        # 2. Extract <script src="...">
        for script in soup.find_all('script', src=True):
            src = script['src'].strip()
            if src:
                results["js_files"].add(src)

        # 3. Extract inline <script> content and parse it as JS
        for script in soup.find_all('script', src=False):
            if script.string:
                inline_js_urls = self.extract_from_js(script.string)
                results["urls"].update(inline_js_urls)

        # 4. Extract <meta http-equiv="refresh" content="0; url=/dashboard">
        for meta in soup.find_all('meta', attrs={'http-equiv': re.compile(r'^refresh$', re.I)}):
            content = meta.get('content', '')
            match = re.search(r'url=(.*)', content, re.IGNORECASE)
            if match:
                results["urls"].add(match.group(1).strip().strip("'\""))

        return results

    def extract_from_js(self, js_content: str) -> Set[str]:
        """
        Parses raw JavaScript text and extracts paths using pre-compiled Regex.
        
        :param js_content: Raw JavaScript string.
        :return: Set of raw extracted path/URL strings.
        """
        if not js_content:
            return set()

        extracted = set()

        # Run all pre-compiled patterns against the JS content
        for pattern in self.js_patterns:
            matches = pattern.findall(js_content)
            for match in matches:
                # Clean up any trailing quotes or whitespace that regex might have caught
                cleaned = match.strip().strip('"').strip("'").strip('`')
                
                # Basic filtering: Ignore single slashes, empty strings, or pure file extensions
                if cleaned and len(cleaned) > 1 and not cleaned.startswith('.') and not cleaned.startswith('#'):
                    extracted.add(cleaned)

        return extracted
