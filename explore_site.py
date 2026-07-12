"""One-off exploration: capture network + DOM hints from DataEye ADXray."""
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "https://adxray.dataeye.com/index/home#/Product"
PROFILE = Path(__file__).resolve().parent / ".browser-profile"
OUT = Path(__file__).resolve().parent / "explore_output"


def main():
    OUT.mkdir(exist_ok=True)
    api_calls = []

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            channel="chrome",
            headless=False,
            viewport={"width": 1440, "height": 900},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = context.pages[0] if context.pages else context.new_page()

        def on_response(resp):
            u = resp.url
            if any(k in u for k in ("api", "Api", "rank", "Rank", "material", "Material", "product", "Product", "adx")):
                try:
                    body = resp.text() if resp.ok else None
                except Exception:
                    body = None
                api_calls.append(
                    {
                        "url": u,
                        "status": resp.status,
                        "method": resp.request.method,
                        "body_preview": (body[:2000] if body else None),
                    }
                )

        page.on("response", on_response)
        page.goto(URL, wait_until="networkidle", timeout=120_000)
        page.wait_for_timeout(8000)

        # Screenshot + HTML snippet
        page.screenshot(path=str(OUT / "page.png"), full_page=True)
        html = page.content()
        (OUT / "page.html").write_text(html[:500_000], encoding="utf-8")

        # Try to find ranking tab texts
        texts = page.locator("body").inner_text()
        (OUT / "visible_text.txt").write_text(texts[:100_000], encoding="utf-8")

        (OUT / "api_calls.json").write_text(
            json.dumps(api_calls, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Captured {len(api_calls)} API-ish responses -> {OUT}")
        context.close()


if __name__ == "__main__":
    main()
