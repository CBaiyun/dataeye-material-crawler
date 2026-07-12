import io, sys
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
text = open('app.dec.js', 'r', encoding='utf-8', errors='ignore').read()

labels = ['累计投放', '关联计划', '新增计划', '预估转化', '预估曝光', '投放周期',
          'langTableCreativeNum', 'estimateConversion', 'estimateExpose', 'estimateExposure',
          'newCreative', 'relateCreative', 'putCycle', 'cumulative']
for kw in labels:
    idx = 0; cnt = 0
    while cnt < 2:
        i = text.find(kw, idx)
        if i < 0:
            break
        print(f"\n--- {kw} @{i} ---")
        print(text[max(0, i-90):i+150].replace('\n', ' '))
        idx = i + len(kw); cnt += 1
