import hashlib, json, time
from playwright.sync_api import sync_playwright

SECRET = "g:%w0k7&q1v9^tRnLz!M"
def sign_body(params, token):
    items=[]
    for k in sorted(params):
        v=params[k]; v=v.strip() if isinstance(v,str) else v
        items.append(f"{k}={'' if v is None else v}")
    s="&".join(items)+"&key="+SECRET
    sg=hashlib.md5(s.encode()).hexdigest().upper()
    full=dict(params); full["sign"]=sg; full["token"]=token or ""
    return "&".join(f"{k}={'' if full[k] is None else full[k]}" for k in full)

JS="""async ([p,b])=>{const r=await fetch(p,{method:'POST',headers:{'Content-Type':'application/x-www-form-urlencoded'},body:b,credentials:'include'});return{status:r.status,text:await r.text()};}"""

with sync_playwright() as pw:
    br=pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
    ctx=br.contexts[0]; page=ctx.pages[0]
    token=page.evaluate("()=>(window.App&&window.App.userKey)||''")
    params={"pageId":1,"pageSize":48,"sortBy":"","startDate":"2015-01-01","endDate":"2026-05-29","isSimilar":0,"productId":23105,"thisTimes":int(time.time()*10)}
    data=json.loads(page.evaluate(JS,["/material/searchMaterial", sign_body(params, token)])["text"])
    lst=[m for m in data["content"]["searchList"] if m.get("materialType")==2]
    # find one with noext videoList[0]
    noext=None; mp4=None
    for m in lst:
        vl=m.get("videoList") or []
        if vl:
            if ".mp4" in vl[0] and not mp4: mp4=vl[0]
            if ".mp4" not in vl[0] and not noext: noext=vl[0]
    print("mp4 sample:", (mp4 or "")[:90])
    print("noext sample:", (noext or "")[:90])

    # Try via browser context request (cookies + same browser)
    for label,u in [("mp4",mp4),("noext",noext)]:
        if not u: continue
        try:
            resp=ctx.request.get(u, headers={"Referer":"https://adxray.dataeye.com/"})
            body=resp.body()
            print(f"[ctx.request] {label}: status={resp.status} ct={resp.headers.get('content-type')} bytes={len(body)}")
        except Exception as e:
            print(f"[ctx.request] {label} error: {e}")
    br.close()
