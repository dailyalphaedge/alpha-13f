import json

with open("docs/13f.json", encoding="utf-8") as fp:
    data = json.load(fp)


def money(n):
    a = abs(n)
    if a >= 1e9:
        return "$%.2fB" % (n / 1e9)
    if a >= 1e6:
        return "$%.0fM" % (n / 1e6)
    return "$%.0fK" % (n / 1e3)


def pct(p):
    return "" if p is None else " (%+.1f%% shares)" % p


for inv in data["investors"]:
    print("=" * 70)
    if inv.get("error"):
        print(inv["name"], "- ERROR:", inv["error"])
        continue
    print("%s | as of %s | filed %s | %s | %d positions" % (
        inv["name"], inv["period"], inv["filed"], money(inv["total_value"]), inv["positions"]))
    buys = []
    sells = []
    for h in inv["holdings"]:
        if not h["shares"]:
            continue
        est = h["change_shares"] * (h["value"] / h["shares"])
        if h["status"] == "new":
            buys.append((est, "NEW", h["name"], h["putCall"]))
        elif h["status"] == "added":
            buys.append((est, "ADDED" + pct(h["change_pct"]), h["name"], h["putCall"]))
        elif h["status"] == "reduced":
            sells.append((-est, "REDUCED" + pct(h["change_pct"]), h["name"], h["putCall"]))
    for s in inv["sold"]:
        sells.append((s["value"], "SOLD OUT", s["name"], s["putCall"]))
    buys.sort(key=lambda x: x[0], reverse=True)
    sells.sort(key=lambda x: x[0], reverse=True)
    print("TOP 3 ADDS (est. value of the share change)")
    for est, tag, name, pc in buys[:3]:
        print("  %s | %s | ~%s %s" % (name, tag, money(est), pc))
    print("TOP 3 CUTS (est. value of the share change)")
    for est, tag, name, pc in sells[:3]:
        print("  %s | %s | ~%s %s" % (name, tag, money(est), pc))
