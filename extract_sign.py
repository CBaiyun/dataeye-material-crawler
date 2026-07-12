import re

text = open('app.dec.js', 'r', encoding='utf-8', errors='ignore').read()

for anchor in ['computeSignByParams', 'be=function', 'be=', 'thisTimes']:
    idx = 0
    cnt = 0
    while cnt < 3:
        i = text.find(anchor, idx)
        if i < 0:
            break
        print(f'\n===== {anchor} @ {i} =====')
        print(text[max(0, i-60):i+420])
        idx = i + len(anchor)
        cnt += 1
