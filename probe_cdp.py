"""Connect to logged-in Chrome via CDP, verify auth, probe material API schema."""
import hashlib, json, time
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "https://adxray.dataeye.com"
OUT = Path(__file__).resolve().parent / "explore_output"
SECRET = "g:%w0k7&q1v9^tRnLz!M"


def sign_body(params, token):
    items = []
    for k in sorted(params.keys()):
        v = params[k]
        if isinstance(v, str):
            v = v.strip()
        items.append(f"{k}={'' if v is None else v}")
    s = "&".join(items) + "&key=" + SECRET
    sign = hashlib.md5(s.encode()).hexdigest().upper()
    full = dict(params); full["sign"] = sign; full["token"] = token or ""
    return "&".join(f"{k}={'' if full[k] is None else full[k]}" for k in full)


JS = """
async ([path, body]) => {
  const r = await fetch(path, {method:'POST',
    headers:{'Content-Type':'application/x-www-form-urlencoded'}, body:body, credentials:'include'});
  return {status:r.status, text:(await r.text())};
}
"""


def main():
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        ctx = browser.contexts[0]
        # find adxray page or open one
        page = None
        for pg in ctx.pages:
            if "adxray.dataeye.com" in pg.url:
                page = pg; break
        if page is None:
            page = ctx.new_page()
            page.goto(BASE + "/index/home#/Product", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)
        else:
            try:
                page.wait_for_timeout(1000)
            except Exception:
                pass

        token = page.evaluate("() => (window.App && window.App.userKey) ? window.App.userKey : ''")
        print("URL:", page.url)
        print("token len:", len(token), "token:", token[:40])

        tt = int(time.time() * 10)
        rp = {"searchType":1,"pageId":1,"pageSize":10,"top":500,"mobileType":"","startDate":"2026-05-23",
              "endDate":"2026-05-29","type":"","themes":"","playRules":"","artStyles":"","chargesType":"",
              "adForm":"INFO_FLOW","addictionType":1,"tabType":"totalRanking","thisTimes":tt}
        r = page.evaluate(JS, ["/product/listHotProductRanking", sign_body(rp, token)])
        print("listHotProductRanking(severe) status:", r["status"], "len", len(r["text"]))
        out = {"token_len": len(token), "ranking_status": r["status"]}
        data = {}
        try:
            data = json.loads(r["text"])
        except Exception:
            pass
        out["ranking_sample"] = (data.get("content") or [{}])[0] if data else r["text"][:300]
        pid = (data.get("content") or [{}])[0].get("productId") if data else None
        pname = (data.get("content") or [{}])[0].get("productName") if data else None
        print("first product:", pid, pname)

        # Probe material search variants
        if pid:
            base_m = {"productId":pid,"pageId":1,"pageSize":10,"startDate":"2026-04-29","endDate":"2026-05-29"}
            variants = {
                "v_min": {**base_m, "thisTimes": int(time.time()*10)},
                "v_sort_imp": {**base_m, "sortField":"impression","sortType":"desc","thisTimes": int(time.time()*10)},
                "v_materialType_video": {**base_m, "materialType":2, "thisTimes": int(time.time()*10)},
                "v_full": {**base_m, "mobileType":"","mediaIds":"","sortField":"","materialType":"",
                           "adForm":"","thisTimes": int(time.time()*10)},
            }
            for name, params in variants.items():
                res = page.evaluate(JS, ["/material/searchMaterial", sign_body(params, token)])
                out[name] = {"status": res["status"], "text": res["text"][:1200]}
                print(name, res["status"], res["text"][:200].replace("\n"," "))
                page.wait_for_timeout(500)

        (OUT / "probe_cdp.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        browser.close()


if __name__ == "__main__":
    main()
