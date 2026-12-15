"""Opens Cogniz in a browser window. Sign in, then press Enter here; the session is saved to auth/state.json.

Run again whenever the saved login expires.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cogniz_eval.config import get_settings  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402


def main():
    s = get_settings()
    s.cogniz_auth_state.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=False)
        ctx = browser.new_context()
        page = ctx.new_page()
        page.goto(s.cogniz_url)
        input(f"Sign in to Cogniz at {s.cogniz_url} in the browser window, then press Enter here... ")
        ctx.storage_state(path=str(s.cogniz_auth_state))
        print(f"Saved login to {s.cogniz_auth_state}")
        browser.close()


if __name__ == "__main__":
    main()
