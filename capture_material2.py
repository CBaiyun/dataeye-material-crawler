import json, time
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "https://adxray.dataeye.com"
OUT = Path(__file__).resolve().parent / "explore_output"
PRODUCT_ID = 23105  # 233乐园 (from severe ranking)


def main():
    captured = []
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        ctx = browser.contexts[0]
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        def on_finished(req):
            try:
                u = req.url
                if "adxray.dataeye.com" in u and any(k in u for k in (
                        "/material/", "/product/getProductInfo", "/product/listTopTitle",
                        "/product/getProductVideo", "/product/getHotWords")):
                    resp = req.response()
                    body = None
                    if resp:
                        try:
                            body = resp.text()
                        except Exception:
                            body = None
                    captured.append({"url": u, "post_data": req.post_data,
                                     "status": resp.status if resp else None,
                                     "resp": (body[:3000] if body else None)})
            except Exception:
                pass

        page.on("requestfinished", on_finished)
        page.goto(f"{BASE}/index/home#/Product/Detail/{PRODUCT_ID}",
                  wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(9000)
        # scroll to trigger lazy material loads
        for _ in range(4):
            page.mouse.wheel(0, 1500)
            page.wait_for_timeout(1500)

        (OUT / "captured_material2.json").write_text(
            json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"captured {len(captured)} requests")
        for c in captured:
            print(c["status"], c["url"].split("dataeye.com")[-1][:55], "| post:", (c["post_data"] or "")[:200])
        browser.close()


if __name__ == "__main__":
    main()
