"""Drive the 5 ranking tabs and capture XHR requests (with POST bodies) + material API."""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "https://adxray.dataeye.com/index/home#/Product"
PROFILE = Path(__file__).resolve().parent / ".browser-profile"
OUT = Path(__file__).resolve().parent / "explore_output"

TABS = [
    "中重度游戏买量榜",
    "轻度游戏买量榜",
    "游戏买量总榜",
    "游戏买量新品榜",
    "游戏买量预约榜",
]


def main():
    OUT.mkdir(exist_ok=True)
    records = []

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            channel="chrome",
            headless=False,
            viewport={"width": 1600, "height": 1000},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = context.pages[0] if context.pages else context.new_page()

        def on_request_finished(req):
            try:
                if "adxray.dataeye.com" not in req.url:
                    return
                if not any(seg in req.url for seg in ("/demo/", "/common/", "/product/", "/material", "/ad")):
                    return
                resp = req.response()
                body = None
                if resp is not None:
                    try:
                        body = resp.text()
                    except Exception:
                        body = None
                records.append({
                    "phase": current_phase[0],
                    "url": req.url,
                    "method": req.method,
                    "post_data": req.post_data,
                    "status": resp.status if resp else None,
                    "resp_preview": (body[:1500] if body else None),
                })
            except Exception:
                pass

        current_phase = ["load"]
        page.on("requestfinished", on_request_finished)

        page.goto(URL, wait_until="networkidle", timeout=120_000)
        page.wait_for_timeout(6000)

        for tab in TABS:
            current_phase[0] = f"tab:{tab}"
            try:
                el = page.get_by_text(tab, exact=True).first
                el.click(timeout=8000)
                page.wait_for_timeout(5000)
            except Exception as e:
                records.append({"phase": current_phase[0], "error": f"click failed: {e}"})

        # Try to open first product's material view from the current (last) tab.
        # Click the first product name link in the table.
        current_phase[0] = "open_product"
        try:
            # product name cells are links; try clicking first row product link
            page.wait_for_timeout(2000)
            links = page.locator("table a, .ant-table a")
            count = links.count()
            records.append({"phase": "open_product", "note": f"found {count} table links"})
            if count > 0:
                links.first.click(timeout=8000)
                page.wait_for_timeout(6000)
                # capture new page/tab if opened
                if len(context.pages) > 1:
                    newp = context.pages[-1]
                    newp.wait_for_timeout(4000)
                    records.append({"phase": "open_product", "new_url": newp.url})
        except Exception as e:
            records.append({"phase": "open_product", "error": str(e)})

        (OUT / "api_records.json").write_text(
            json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"Captured {len(records)} records -> {OUT / 'api_records.json'}")
        context.close()


if __name__ == "__main__":
    main()
