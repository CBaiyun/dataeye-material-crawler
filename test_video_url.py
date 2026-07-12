import hashlib, json, time, re
from pathlib import Path
import requests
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
    page=br.contexts[0].pages[0]
    token=page.evaluate("()=>(window.App&&window.App.userKey)||''")
    params={"pageId":1,"pageSize":48,"sortBy":"","startDate":"2015-01-01","endDate":"2026-05-29","isSimilar":0,"productId":23105,"thisTimes":int(time.time()*10)}
    r=page.evaluate(JS,["/material/searchMaterial", sign_body(params, token)])
    data=json.loads(r["text"])
    lst=data["content"]["searchList"]
    print("total items:", len(lst))
    noext=[]; withext=[]
    for m in lst:
        if m.get("materialType")!=2: continue
        for v in (m.get("videoList") or []):
            if ".mp4" in v: withext.append(v)
            else: noext.append(v)
    print("with .mp4:", len(withext), " without:", len(noext))
    sess=requests.Session(); sess.headers.update({"User-Agent":"Mozilla/5.0","Referer":"https://adxray.dataeye.com/"})
    # test a with-ext
    if withext:
        rr=sess.get(withext[0],stream=True,timeout=30); print("withext status", rr.status_code, rr.headers.get("Content-Type"))
    if noext:
        u=noext[0]
        rr=sess.get(u,stream=True,timeout=30); print("noext raw status", rr.status_code)
        # try insert .mp4 before query
        u2=re.sub(r'(\?)', '.mp4\\1', u, count=1) if '?' in u else u+'.mp4'
        rr2=sess.get(u2,stream=True,timeout=30); print("noext+.mp4 status", rr2.status_code, rr2.headers.get("Content-Type"))
        print("sample noext:", u[:90])
        print("sample fixed:", u2[:95])
    br.close()
