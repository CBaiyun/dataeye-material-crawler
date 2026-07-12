import json
from pathlib import Path
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
    ctx = browser.contexts[0]
    page = None
    for pg in ctx.pages:
        if "adxray" in pg.url:
            page = pg; break
    if page is None:
        page = ctx.new_page(); page.goto("https://adxray.dataeye.com/index/home#/Product"); page.wait_for_timeout(4000)

    cookies = ctx.cookies()
    adx = [c for c in cookies if "dataeye" in c.get("domain","")]
    print("dataeye cookies:", [(c["name"], c["domain"]) for c in adx])

    info = page.evaluate("""() => {
        const ls = {};
        try { for (let i=0;i<localStorage.length;i++){const k=localStorage.key(i); ls[k]=(localStorage.getItem(k)||'').slice(0,60);} } catch(e){}
        return {
            hasApp: typeof window.App,
            appKeys: window.App ? Object.keys(window.App) : [],
            userKey: window.App ? window.App.userKey : null,
            cookie: document.cookie,
            localStorage: ls,
            bodyText: document.body ? document.body.innerText.slice(0,400) : ''
        };
    }""")
    print(json.dumps(info, ensure_ascii=False, indent=2)[:3000])
    browser.close()
