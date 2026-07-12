import io, sys, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
text = open('app.dec.js', 'r', encoding='utf-8', errors='ignore').read()

for kw in ['Product/Detail', 'ProductDetail', '/Product/', 'Detail/', 'path:"/Product', 'productDetail',
           'creative/material', '#/Product', 'gotoProductDetail', 'toProductDetail']:
    idx = 0; cnt = 0
    while cnt < 3:
        i = text.find(kw, idx)
        if i < 0: break
        print(f"\n--- {kw} @{i} ---")
        print(text[max(0,i-90):i+160].replace('\n',' '))
        idx = i + len(kw); cnt += 1
