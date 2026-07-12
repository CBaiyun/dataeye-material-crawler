"""Capture the real /material/searchMaterial request params on a logged-in session."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "https://adxray.dataeye.com"
OUT = Path(__file__).resolve().parent / "explore_output"


def main():
    OUT.mkdir(exist_ok=True)
    captured = []
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        ctx = browser.contexts[0]
        page = None
        for pg in ctx.pages:
            if "adxray.dataeye.com" in pg.url:
                page = pg
                break
        if page is None:
            page = ctx.new_page()
            page.goto(BASE + "/index/home#/Product", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)

        def on_finished(req):
            try:
                u = req.url
                if any(k in u for k in ("/material/searchMaterial", "/product/getProductInfo",
                                        "/product/listTopTitle", "/material/listCreative",
                                        "/product/getProductVideo", "/material/")):
                    resp = req.response()
                    body = None
                    if resp:
                        try:
                            body = resp.text()
                        except Exception:
                            body = None
                    captured.append({
                        "url": u, "method": req.method, "post_data": req.post_data,
                        "status": resp.status if resp else None,
                        "resp": (body[:2500] if body else None),
                    })
            except Exception:
                pass

        page.on("requestfinished", on_finished)

        # Read product links in ranking table
        hrefs = page.evaluate("""() => {
            const out = [];
            document.querySelectorAll('a').forEach(a => {
                const h = a.getAttribute('href') || '';
                if (h.includes('product') || h.includes('detail') || h.includes('Product'))
                    out.push({text: (a.innerText||'').slice(0,20), href: h});
            });
            return out.slice(0, 30);
        }""")
        (OUT / "product_links.json").write_text(json.dumps(hrefs, ensure_ascii=False, indent=2), encoding="utf-8")
        print("links sample:", json.dumps(hrefs[:8], ensure_ascii=False))

        # Try clicking the first product name link (logged in -> hopefully no captcha)
        try:
            link = page.locator("table a, .ant-table a").first
            link.scroll_into_view_if_needed(timeout=5000)
            link.click(timeout=8000)
            page.wait_for_timeout(7000)
            print("after click, pages:", [pg.url for pg in ctx.pages])
            # if new tab opened, wait it
            for pg in ctx.pages:
                if pg != page and "adxray" in pg.url:
                    pg.on("requestfinished", on_finished)
                    pg.wait_for_timeout(6000)
        except Exception as e:
            print("click failed:", e)

        (OUT / "captured_material.json").write_text(
            json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"captured {len(captured)} material-related requests")
        for c in captured:
            print(c["method"], c["status"], c["url"][:70], "| post:", (c["post_data"] or "")[:160])
        browser.close()


if __name__ == "__main__":
    main()
