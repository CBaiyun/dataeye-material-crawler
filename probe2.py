"""Get a productId from demo ranking, then test material search (auth needed?)."""
import hashlib, json, time
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "https://adxray.dataeye.com"
URL = BASE + "/index/home#/Product"
PROFILE = Path(__file__).resolve().parent / ".browser-profile"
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
  return {status:r.status, text:(await r.text()).slice(0,200000)};
}
"""


def main():
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(PROFILE), channel="chrome", headless=True,
            args=["--disable-blink-features=AutomationControlled"])
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=120_000)
        page.wait_for_timeout(3000)
        token = page.evaluate("() => (window.App && window.App.userKey)||''")
        tt = int(time.time()*10)
        rp = {"searchType":1,"pageId":1,"pageSize":10,"top":500,"mobileType":"","startDate":"2026-05-23",
              "endDate":"2026-05-29","type":"","themes":"","playRules":"","artStyles":"","chargesType":"",
              "adForm":"INFO_FLOW","addictionType":1,"tabType":"totalRanking","thisTimes":tt}
        r = page.evaluate(JS, ["/demo/product/listHotProductRanking", sign_body(rp, token)])
        data = json.loads(r["text"]) if r["text"].strip().startswith("{") else {}
        pid = data.get("content",[{}])[0].get("productId")
        print("productId:", pid, "name:", data.get("content",[{}])[0].get("productName"))

        out = {"productId": pid}
        for path in ["/material/searchMaterial", "/demo/material/searchMaterial",
                     "/product/listTopTitle", "/product/getProductInfo"]:
            params = {"productId":pid,"pageId":1,"pageSize":10,"startDate":"2026-04-29",
                      "endDate":"2026-05-29","thisTimes":int(time.time()*10)}
            try:
                out[path] = page.evaluate(JS, [path, sign_body(params, token)])
            except Exception as e:
                out[path] = {"error": str(e)}
            print(path, out[path].get("status"), str(out[path].get("text",""))[:220].replace("\n"," "))
        Path(OUT/"probe2.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        ctx.close()


if __name__ == "__main__":
    main()
