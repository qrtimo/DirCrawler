#!/usr/bin/env python3
"""
DirCrawler - Professional Directory & Endpoint Crawler
Entry point for the CLI. Parses arguments and initializes the Orchestrator.
"""
import sys
import asyncio
import argparse
import os

# Get the absolute path to the directory where this script lives
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# Add the root directory to the Python path so we can import 'core'
sys.path.insert(0, SCRIPT_DIR)

from core.orchestrator import Orchestrator
from core.ui.display import DisplayManager

def main():
    parser = argparse.ArgumentParser(
        description="DirCrawler - Professional Directory & Endpoint Crawler",
        formatter_class=argparse.RawTextHelpFormatter,
        epilog="Example: dircrawler -u https://target.com --depth 3 --proxy-file proxies.txt -o results.txt"
    )
    
    # Target
    parser.add_argument("-u", "--url", required=True, help="Target URL to crawl (e.g., https://target.com)")
    
    # Scope & Depth
    parser.add_argument("--depth", type=int, default=2, help="Maximum crawl depth (default: 2)")
    parser.add_argument("--full-scope", action="store_true", help="Output endpoints (default: directories and api only)")
    
    # Proxies
    parser.add_argument("--proxy", type=str, help="Single proxy string (e.g., http://user:pass@ip:port)")
    parser.add_argument("--proxy-file", type=str, help="Path to a text file containing multiple proxies")
    
    # Output
    parser.add_argument("-o", "--output", type=str, default="results.txt", help="Output file path (default: results.txt)")
    parser.add_argument("-q", "--quiet", action="store_true", help="Quiet mode (only output raw URLs, no UI)")

    args = parser.parse_args()

    # Determine proxy input
    proxy_input = None
    if args.proxy_file:
        if not os.path.exists(args.proxy_file):
            print(f"[!] Error: Proxy file '{args.proxy_file}' not found.")
            sys.exit(1)
        proxy_input = args.proxy_file
    elif args.proxy:
        proxy_input = args.proxy

    # CRITICAL FIX: Use the absolute path to config.yaml based on the script's location
    config_path = os.path.join(SCRIPT_DIR, "config.yaml")

    # Initialize and run the Orchestrator
    orchestrator = Orchestrator(config_path=config_path)
    
    # Override config depth if provided via CLI
    if args.depth:
        orchestrator.config['general']['max_depth'] = args.depth

    try:
        # Run the async pipeline
        asyncio.run(orchestrator.run(
            target_url=args.url,
            output_file=args.output,
            full_scope=args.full_scope,
            proxy_input=proxy_input,
            quiet_mode=args.quiet
        ))
    except KeyboardInterrupt:
        # Handled inside Orchestrator, but catch here just in case
        print("\n[!] Execution interrupted by user. Exiting.")
        sys.exit(130)
    except Exception as e:
        print(f"\n[!] Critical Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
