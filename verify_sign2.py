import hashlib
import itertools

SECRET = "g:%w0k7&q1v9^tRnLz!M"


def compute_sign(params):
    items = []
    for k in sorted(params.keys()):
        v = params[k]
        if isinstance(v, str):
            v = v.strip()
        items.append(f"{k}={'' if v is None else v}")
    s = "&".join(items) + "&key=" + SECRET
    return hashlib.md5(s.encode("utf-8")).hexdigest().upper()


# listHotProductRanking: include the bare keys as empty strings
base = {
    "searchType": 1, "pageId": 1, "pageSize": 50, "top": 500,
    "startDate": "2026-05-23", "endDate": "2026-05-29",
    "adForm": "INFO_FLOW", "addictionType": 2, "tabType": "totalRanking",
    "thisTimes": 17800505774,
}
bare = ["mobileType", "type", "themes", "playRules", "artStyles", "chargesType"]
expected = "23917D46C54033F139992A0BC5452E17"

# Try all combinations of including bare keys as empty string
found = False
for r in range(len(bare) + 1):
    for combo in itertools.combinations(bare, r):
        p = dict(base)
        for k in combo:
            p[k] = ""
        if compute_sign(p) == expected:
            print("MATCH listHot with empty keys:", combo)
            found = True
if not found:
    print("listHot: no empty-key combo matched")

# listTopNewProduct: bare key mobileType
base2 = {"startDate": "2026-05-22", "endDate": "2026-05-28", "thisTimes": 17800505774}
expected2 = "59B90E37E4A42C7A197CD453B04CAC9B"
for inc in (False, True):
    p = dict(base2)
    if inc:
        p["mobileType"] = ""
    tag = "with mobileType=''" if inc else "without mobileType"
    print("listTopNew", tag, compute_sign(p), "OK" if compute_sign(p) == expected2 else "")
