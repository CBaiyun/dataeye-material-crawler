"""Probe rankings + material search via in-page fetch (same-origin, logged-in cookies)."""
import hashlib
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://adxray.dataeye.com"
URL = BASE + "/index/home#/Product"
PROFILE = Path(__file__).resolve().parent / ".browser-profile"
OUT = Path(__file__).resolve().parent / "explore_output"
SECRET = "g:%w0k7&q1v9^tRnLz!M"


def sign_body(params: dict, token: str) -> str:
    items = []
    for k in sorted(params.keys()):
        v = params[k]
        if isinstance(v, str):
            v = v.strip()
        items.append(f"{k}={'' if v is None else v}")
    s = "&".join(items) + "&key=" + SECRET
    sign = hashlib.md5(s.encode("utf-8")).hexdigest().upper()
    full = dict(params)
    full["sign"] = sign
    full["token"] = token or ""
    return "&".join(f"{k}={'' if full[k] is None else full[k]}" for k in full)


JS_FETCH = """
async ([path, body]) => {
  const r = await fetch(path, {
    method: 'POST',
    headers: {'Content-Type': 'application/x-www-form-urlencoded'},
    body: body,
    credentials: 'include'
  });
  const text = await r.text();
  return {status: r.status, text: text.slice(0, 4000)};
}
"""


def main():
    OUT.mkdir(exist_ok=True)
    results = {}
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE), channel="chrome", headless=False,
            viewport={"width": 1500, "height": 950},
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=120_000)
        page.wait_for_timeout(5000)

        token = page.evaluate("() => (window.App && window.App.userKey) ? window.App.userKey : ''")
        results["token"] = token
        tt = int(time.time() * 10)  # parseInt(Date.now()/100)

        def call(path, params):
            body = sign_body(params, token)
            return page.evaluate(JS_FETCH, [path, body])

        # Rankings to test
        ranking_params = {
            "searchType": 1, "pageId": 1, "pageSize": 10, "top": 500,
            "mobileType": "", "startDate": "2026-05-23", "endDate": "2026-05-29",
            "type": "", "themes": "", "playRules": "", "artStyles": "",
            "chargesType": "", "adForm": "INFO_FLOW", "thisTimes": tt,
        }
        tests = {
            "severe_product": ("/product/listHotProductRanking", {**ranking_params, "addictionType": 1, "tabType": "totalRanking"}),
            "mild_product": ("/product/listHotProductRanking", {**ranking_params, "addictionType": 2, "tabType": "totalRanking"}),
            "total_product": ("/product/listHotProductRanking", {**ranking_params, "addictionType": 0, "tabType": "totalRanking"}),
            "severe_demo": ("/demo/product/listHotProductRanking", {**ranking_params, "addictionType": 1, "tabType": "totalRanking"}),
            "new_product": ("/product/listNewProductRanking", {**ranking_params, "addictionType": 0, "tabType": "newRanking"}),
            "order_product": ("/product/listReleaseProductRanking", {**ranking_params, "addictionType": 0, "tabType": "orderRanking"}),
        }
        first_product_id = None
        for name, (path, params) in tests.items():
            try:
                res = call(path, params)
                results[name] = res
                if first_product_id is None and res["status"] == 200:
                    try:
                        data = json.loads(res["text"]) if res["text"].strip().startswith("{") else None
                    except Exception:
                        data = None
                    if data and data.get("content"):
                        c0 = data["content"][0]
                        first_product_id = c0.get("productId")
                        results["first_product"] = c0
            except Exception as e:
                results[name] = {"error": str(e)}
            page.wait_for_timeout(800)

        # Material search for first product
        if first_product_id:
            mat_variants = {
                "mat_min": {"productId": first_product_id, "pageId": 1, "pageSize": 10,
                            "startDate": "2026-04-29", "endDate": "2026-05-29", "thisTimes": int(time.time() * 10)},
                "mat_sort": {"productId": first_product_id, "pageId": 1, "pageSize": 10,
                             "startDate": "2026-04-29", "endDate": "2026-05-29",
                             "sortField": "impression", "sortType": "desc", "thisTimes": int(time.time() * 10)},
            }
            for name, params in mat_variants.items():
                try:
                    results[name] = call("/material/searchMaterial", params)
                except Exception as e:
                    results[name] = {"error": str(e)}
                page.wait_for_timeout(800)

        (OUT / "probe.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print("token len:", len(token))
        print("first_product_id:", first_product_id)
        for k, v in results.items():
            if isinstance(v, dict) and "status" in v:
                print(k, v["status"], v["text"][:120].replace("\n", " "))
        ctx.close()


if __name__ == "__main__":
    main()
