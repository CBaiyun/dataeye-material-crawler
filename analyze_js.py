import re

text = open('app.js', 'r', encoding='utf-8', errors='ignore').read()

paths = set(re.findall(r'["\'](/(?:demo|common|product|material|ad|rank|video)[A-Za-z0-9_/]+)["\']', text))
print('==== relative api paths ====')
for p in sorted(paths):
    print(p)

print('==== keyword counts ====')
for kw in ['listHotProductRanking', 'listTopNewProduct', 'Material', 'material',
           'Subscribe', 'subscribe', 'listProductMaterial', 'hotMaterial',
           'listAd', 'listVideo', 'getProductMaterial', 'productMaterial']:
    print(kw, text.count(kw))
