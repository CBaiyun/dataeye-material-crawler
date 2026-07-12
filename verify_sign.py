import hashlib

SECRET = "g:%w0k7&q1v9^tRnLz!M"


def compute_sign(params: dict) -> str:
    # Only include keys present in dict (mirrors: value !== undefined && key truthy).
    items = []
    for k in sorted(params.keys()):
        v = params[k]
        if isinstance(v, str):
            v = v.strip()
        items.append(f"{k}={'' if v is None else v}")
    s = "&".join(items) + "&key=" + SECRET
    return hashlib.md5(s.encode("utf-8")).hexdigest().upper()


tests = [
    ("getNewLabelMenu", {"thisTimes": 17800505774}, "5DC51A93EC107A0D5CD8A7BEA2C89B97"),
    ("listHotProductRanking", {
        "searchType": 1, "pageId": 1, "pageSize": 50, "top": 500,
        "startDate": "2026-05-23", "endDate": "2026-05-29",
        "adForm": "INFO_FLOW", "addictionType": 2, "tabType": "totalRanking",
        "thisTimes": 17800505774,
    }, "23917D46C54033F139992A0BC5452E17"),
    ("getPlayRuleAddiction", {"addictionType": 2, "thisTimes": 17800505774}, "F3827DBA9A084B1E1151FF7E5D4A202F"),
    ("listTopNewProduct", {"startDate": "2026-05-22", "endDate": "2026-05-28", "thisTimes": 17800505774}, "59B90E37E4A42C7A197CD453B04CAC9B"),
]

for name, params, expected in tests:
    got = compute_sign(params)
    print(f"{name}: {got}  expected {expected}  {'OK' if got == expected else 'MISMATCH'}")
