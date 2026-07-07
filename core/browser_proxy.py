#!/usr/bin/env python3
"""
Playwright-based Browser Proxy for the Core Orchestration Instance.
Acts as a localized terminal browser automation framework.
"""
import os
import sys
import json
import argparse

def run_browser(url, output_file=None, selector=None, click_selector=None, fill_selector=None, fill_value=None):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[-] Playwright is not installed. Run 'pip install playwright && playwright install'")
        sys.exit(1)
        
    print(f"[*] Launching headless browser for: {url}")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        
        # Navigate to target URL
        page.goto(url, wait_until="networkidle")
        
        # Click action if provided
        if click_selector:
            print(f"[*] Clicking selector: {click_selector}")
            page.click(click_selector)
            page.wait_for_load_state("networkidle")
            
        # Fill action if provided
        if fill_selector and fill_value:
            print(f"[*] Filling selector: {fill_selector} with value: {fill_value}")
            page.fill(fill_selector, fill_value)
            page.wait_for_load_state("networkidle")
            
        # Extract content
        if selector:
            print(f"[*] Querying selector content: {selector}")
            content = page.locator(selector).inner_text()
        else:
            content = page.content()  # Full HTML page source
            
        # Write output if requested
        if output_file:
            with open(output_file, "w") as f:
                f.write(content)
            print(f"[+] Output written to {output_file}")
        else:
            print(content[:1000] + "\n... (truncated)")
            
        browser.close()

def main():
    parser = argparse.ArgumentParser(description="COI Terminal OS Browser Proxy")
    parser.add_argument("url", type=str, help="Target URL to browse")
    parser.add_argument("--out", type=str, default=None, help="Output file to save extracted content")
    parser.add_argument("--selector", type=str, default=None, help="Selector to extract text from")
    parser.add_argument("--click", type=str, default=None, help="Selector to click before reading content")
    parser.add_argument("--fill-selector", type=str, default=None, help="Selector to fill with text")
    parser.add_argument("--fill-value", type=str, default=None, help="Value to fill into the selector")
    
    args = parser.parse_args()
    run_browser(args.url, args.out, args.selector, args.click, args.fill_selector, args.fill_value)

if __name__ == "__main__":
    main()
