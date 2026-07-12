import re

text = open('app.dec.js', 'r', encoding='utf-8', errors='ignore').read()

# All API-ish endpoints
eps = set()
for m in re.finditer(r'post\)\(\s*"(/[^"]+)"', text):
    eps.add(m.group(1))
for m in re.finditer(r'post\(\s*"(/[^"]+)"', text):
    eps.add(m.group(1))
for m in re.finditer(r'url:\s*"(/[^"]+)"', text):
    eps.add(m.group(1))
for m in re.finditer(r'"(/(?:demo|product|material|trend|common|creative|rank|user|ad)/[^"?]+)"', text):
    eps.add(m.group(1))

print("===== endpoints =====")
for e in sorted(eps):
    print(e)

# Find 预约 context
print("\n===== 预约 / booking =====")
for kw in ['预约', 'booking', 'Booking', 'appoint', 'Appoint', 'reserve', 'preOnline', 'willOnline', 'getYuYue', 'yuyue']:
    i = text.find(kw)
    if i >= 0:
        print(f'--- {kw} @{i} ---')
        print(text[max(0, i-120):i+200].replace('\n', ' '))
