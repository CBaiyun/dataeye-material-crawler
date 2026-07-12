import io, sys, hashlib, json, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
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
    params={"pageId":1,"pageSize":48,"sortBy":"","startDate":"2015-01-01","endDate":"2026-05-29","isSimilar":0,"productId":157720,"thisTimes":int(time.time()*10)}
    data=json.loads(page.evaluate(JS,["/material/searchMaterial", sign_body(params, token)])["text"])
    items=[m for m in data["content"]["searchList"] if m.get("materialType")==2]
    m=items[0]
    print("=== ALL KEYS ===")
    print(list(m.keys()))
    print("\n=== metric-ish values ===")
    for k in ["creativeNum","materialNum","productNum","playNum","likeNum","commentNum","forwardNum",
              "downloadNum","exposureNum","newCreativenum0","newCreativenum1","newCreativenum3","newCreativenum7",
              "materialFirstSeen","materialLastSeen","materialDays","durationMillis"]:
        print(f"  {k} = {m.get(k)}")
    # also test material detail endpoints
    mid=m.get("id")
    print("\nmaterialId:", mid)
    for ep in ["/material/getMaterialDetailInfo","/material/refreshMaterialDetailInfo","/material/getMaterialInfo"]:
        p={"materialId":mid,"isSimilar":0,"thisTimes":int(time.time()*10)}
        r=page.evaluate(JS,[ep, sign_body(p, token)])
        print(ep, r["status"], r["text"][:160].replace("\n"," "))
    br.close()
