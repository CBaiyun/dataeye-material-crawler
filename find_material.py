import io, sys, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

text = open('app.dec.js', 'r', encoding='utf-8', errors='ignore').read()


def show(anchor, before=100, after=420, limit=4):
    idx = 0
    cnt = 0
    print(f"\n########## {anchor} ##########")
    while cnt < limit:
        i = text.find(anchor, idx)
        if i < 0:
            break
        print(f"--- @{i} ---")
        print(text[max(0, i - before):i + after].replace('\n', ' '))
        idx = i + len(anchor)
        cnt += 1


for a in ['searchMaterial', 'getProductVideo', 'getProductInfo', 'listTopTitle',
          'listReleaseProductRanking', 'listNewProductRanking', 'rankType']:
    show(a)
