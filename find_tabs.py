text = open('app.dec.js', 'r', encoding='utf-8', errors='ignore').read()


def show(anchor, before=80, after=300, limit=4):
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


for a in ['totalRanking', 'tabType', 'reservation', 'Reservation', 'subscribe',
          'listReservation', 'addictionType:', 'newProduct', 'NewProduct',
          'listProductMaterial', '/material', 'listMaterial', 'getMaterial',
          'hotMaterial', 'materialList', 'creativeMaterial', 'listAdMaterial']:
    show(a)
