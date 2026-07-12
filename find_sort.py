import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
text = open('app.dec.js', 'r', encoding='utf-8', errors='ignore').read()
for kw in ['SORT_LIST:', 'RECOMMEND_SORT:', 'sortBy:"', 'langSortBy', 'hotSort', '爆款',
           'sortBy', 'langMaterialHot', 'recommendSort']:
    idx=0; cnt=0
    while cnt<3:
        i=text.find(kw, idx)
        if i<0: break
        print(f"\n--- {kw} @{i} ---")
        print(text[max(0,i-60):i+260].replace('\n',' '))
        idx=i+len(kw); cnt+=1
