import io, sys, json, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "https://adxray.dataeye.com"
OUT = Path(__file__).resolve().parent / "explore_output"
PRODUCT_ID = 157720  # 永远的蔚蓝星球 (总榜#1)

captured = []
with sync_playwright() as pw:
    br = pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
    ctx = br.contexts[0]
    page = ctx.pages[0] if ctx.pages else ctx.new_page()

    def on_finished(req):
        try:
            u = req.url
            if "adxray.dataeye.com" in u and any(k in u for k in (
                    "/material/", "Material", "Detail", "Creative", "creative")):
                resp = req.response()
                body = None
                if resp:
                    try: body = resp.text()
                    except Exception: body = None
                captured.append({"url": u, "post": req.post_data,
                                 "status": resp.status if resp else None,
                                 "resp": (body[:2500] if body else None)})
        except Exception:
            pass

    page.on("requestfinished", on_finished)
    page.goto(f"{BASE}/index/home#/Product/Detail/{PRODUCT_ID}", wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(8000)
    # click first material card to open detail
    clicked = False
    for sel in [".materialItem", "[class*='material'] [class*='image']", "[class*='image']", "video"]:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0:
                loc.scroll_into_view_if_needed(timeout=4000)
                loc.click(timeout=5000)
                clicked = True
                print("clicked selector:", sel)
                break
        except Exception as e:
            print("sel fail", sel, str(e)[:60])
    page.wait_for_timeout(7000)
    print("clicked:", clicked, "pages:", len(ctx.pages))

    (OUT / "captured_detail.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"captured {len(captured)} requests")
    for c in captured:
        ep = c["url"].split("dataeye.com")[-1][:50]
        print(c["status"], ep, "| post:", (c["post"] or "")[:90])
    br.close()
