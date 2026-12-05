#!/usr/bin/env python3
"""
Automated screenshot generator for the FabOMatic manuals (doc/UI.md and doc/UI.it.md).

Logs into a running FabOMatic instance and saves a screenshot of every page used by the
manuals, in English (doc/media/<name>.png) and in Italian (doc/media/IT_<name>.png).

Usage:
    python screenshot_generator.py [--lang en|it|all] [--url URL] [--email EMAIL] [--password PASSWORD]
"""

import argparse
import os
import subprocess
import sys

# Configuration
BASE_URL = "https://localhost:23336"
OUTPUT_DIR = "doc/media"
ADMIN_EMAIL = "admin@fablab.org"  # From settings.toml: web.default_admin_email
ADMIN_PASSWORD = "admin"
TRIM_SCREENSHOTS = True  # Use ImageMagick mogrify -trim to remove whitespace
VIEWPORT = {"width": 1600, "height": 900}
MOBILE_VIEWPORT = {"width": 390, "height": 844}
MAX_HEIGHT = 1500  # Taller pages (long lists) are cut here to keep the manuals readable
LANGUAGES = {"en": "", "it": "IT_"}  # language code -> file name prefix

# Pages visible without login (route, filename)
PUBLIC_PAGES = [
    ("/login", "login"),
    ("/forgot_password", "forgot_password"),
    ("/about", "dashboard_public"),
]

# Pages for a logged-in administrator (route, filename).
# Pages with a record id are skipped when the record does not exist.
PAGES = [
    ("/about", "dashboard"),
    ("/about", "about"),  # same page, name used by the README
    ("/users", "users_list"),
    ("/users/add", "users_add"),
    ("/machines", "machines_list"),
    ("/machines/add", "machines_add"),
    ("/machines/history/1", "machines_history"),
    ("/machinetypes", "machine_types_list"),
    ("/machinetypes/add", "machine_types_add"),
    ("/roles", "roles_list"),
    ("/roles/add", "roles_add"),
    ("/authorizations", "authorizations_list"),
    ("/authorizations/add", "authorizations_add"),
    ("/authorizations/bulkadd", "authorizations_bulkadd"),
    ("/interventions", "interventions_list"),
    ("/interventions/add", "interventions_add"),
    ("/maintenances", "maintenances_list"),
    ("/maintenances/add", "maintenances_add"),
    ("/view_uses", "uses_list"),
    ("/add_use", "uses_add"),
    ("/system", "system_info"),
    ("/settings", "settings"),
]

# Pages also captured at phone width (route, filename)
MOBILE_PAGES = [
    ("/about", "dashboard_mobile"),
]


def trim_screenshot(screenshot_path):
    """Trim whitespace from screenshot using ImageMagick mogrify."""
    global TRIM_SCREENSHOTS
    if not TRIM_SCREENSHOTS:
        return

    try:
        # mogrify -trim removes any edges that are the same color as the corner pixels
        subprocess.run(["mogrify", "-trim", screenshot_path], check=True, capture_output=True, text=True)
    except subprocess.CalledProcessError as e:
        print(f"  Warning: Failed to trim {screenshot_path}: {e.stderr}")
    except FileNotFoundError:
        print("  Warning: ImageMagick 'mogrify' not found, continuing without trimming.")
        TRIM_SCREENSHOTS = False  # avoid repeated warnings


def capture(page, base_url, route, path, max_height=MAX_HEIGHT):
    """Save a full-page screenshot of a route. Returns False when the page is missing."""
    try:
        response = page.goto(f"{base_url}{route}", timeout=15000)
        if response is None or response.status >= 400:
            print(f"✗ Skipped {route}: HTTP {response.status if response else '?'}")
            return False
        page.wait_for_load_state("networkidle", timeout=15000)
        size = page.evaluate("({w: document.documentElement.scrollWidth, h: document.documentElement.scrollHeight})")
        if size["h"] > max_height:
            clip = {"x": 0, "y": 0, "width": size["w"], "height": max_height}
            page.screenshot(path=path, full_page=True, clip=clip)
        else:
            page.screenshot(path=path, full_page=True)
        trim_screenshot(path)
        print(f"✓ Saved: {path}")
        return True
    except Exception as e:  # keep going: one broken page must not stop the run
        print(f"✗ Failed to capture {route}: {e}")
        return False


def take_screenshots(base_url, email, password, languages):
    """Take the screenshots of all pages, once per language."""
    from playwright.sync_api import sync_playwright

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    failures = 0

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for lang in languages:
            prefix = LANGUAGES[lang]
            print(f"\n=== Language: {lang} ===")
            context = browser.new_context(viewport=VIEWPORT, ignore_https_errors=True, locale=lang)
            page = context.new_page()

            try:
                # The language is stored in the session cookie and kept after login
                page.goto(f"{base_url}/language/{lang}", timeout=10000)
            except Exception as e:
                print(f"Error: Could not connect to {base_url}")
                print("Make sure the FabOMatic application is running.")
                print(f"Error details: {e}")
                browser.close()
                return False

            for route, name in PUBLIC_PAGES:
                failures += not capture(page, base_url, route, os.path.join(OUTPUT_DIR, f"{prefix}{name}.png"))

            print(f"Logging in as {email}...")
            page.goto(f"{base_url}/login", timeout=10000)
            page.fill("input#email", email)
            page.fill("input#password", password)
            page.click('button[type="submit"]')
            try:
                page.wait_for_url(f"{base_url}/about", timeout=10000)
            except Exception as e:
                print("✗ Login failed. Please check the credentials (--email, --password).")
                print(f"Error details: {e}")
                browser.close()
                return False

            for route, name in PAGES:
                failures += not capture(page, base_url, route, os.path.join(OUTPUT_DIR, f"{prefix}{name}.png"))

            page.set_viewport_size(MOBILE_VIEWPORT)
            for route, name in MOBILE_PAGES:
                path = os.path.join(OUTPUT_DIR, f"{prefix}{name}.png")
                failures += not capture(page, base_url, route, path, max_height=2 * MAX_HEIGHT)

            context.close()

        browser.close()

    print(f"\nScreenshots saved to: {OUTPUT_DIR}/ ({failures} page(s) not captured)")
    return failures == 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FabOMatic screenshot generator")
    parser.add_argument("--lang", choices=[*LANGUAGES, "all"], default="all", help="language(s) to capture")
    parser.add_argument("--url", default=BASE_URL, help="base URL of the running application")
    parser.add_argument("--email", default=ADMIN_EMAIL, help="administrator email")
    parser.add_argument("--password", default=ADMIN_PASSWORD, help="administrator password")
    args = parser.parse_args()

    try:
        import playwright  # noqa: F401
    except ImportError:
        print("Error: Playwright is not installed. Install it with:")
        print("  pip install playwright")
        print("  playwright install chromium")
        sys.exit(1)

    langs = list(LANGUAGES) if args.lang == "all" else [args.lang]
    sys.exit(0 if take_screenshots(args.url.rstrip("/"), args.email, args.password, langs) else 1)
