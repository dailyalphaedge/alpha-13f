import os, json, time
import requests
import xml.etree.ElementTree as ET

UA = os.environ.get("SEC_USER_AGENT", "").strip()
if not UA:
    raise SystemExit("SEC_USER_AGENT secret is missing")
HEADERS = {"User-Agent": UA}

MAX_HOLDINGS = 100
MAX_SOLD = 50

INVESTORS = [
    {"name": "Berkshire Hathaway", "cik": "1067983"},
    {"name": "Scion Asset Management", "cik": "1649339"},
    {"name": "Pershing Square", "cik": "2026053"},
    {"name": "Bridgewater Associates", "cik": "1350694"},
    {"name": "Duquesne Family Office", "cik": "1536411"},
    {"name": "Appaloosa", "cik": "1656456"},
]


def get(url):
    time.sleep(0.3)
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r


def recent_13f(cik, n=2):
    data = get("https://data.sec.gov/submissions/CIK%010d.json" % int(cik)).json()
    sec_name = data.get("name", "")
    recent = data["filings"]["recent"]
    out = []
    for i, form in enumerate(recent["form"]):
        if form == "13F-HR":
            out.append({
                "accession": recent["accessionNumber"][i],
                "filed": recent["filingDate"][i],
                "period": recent["reportDate"][i],
            })
            if len(out) == n:
                break
    if not out:
        raise RuntimeError("No 13F-HR found")
    return sec_name, out


def find_info_table(cik, accession):
    nodash = accession.replace("-", "")
    base = "https://www.sec.gov/Archives/edgar/data/%d/%s/" % (int(cik), nodash)
    items = get(base + "index.json").json()["directory"]["item"]
    xmls = [x for x in items
            if x["name"].lower().endswith(".xml") and "primary_doc" not in x["name"].lower()]
    if not xmls:
        raise RuntimeError("No information table xml found")
    xmls.sort(key=lambda x: int(x.get("size") or 0), reverse=True)
    return base + xmls[0]["name"]


def parse_table(xml_text):
    root = ET.fromstring(xml_text)
    merged = {}
    for node in root.iter():
        if node.tag.split("}")[-1] != "infoTable":
            continue
        f = {}
        for el in node.iter():
            f[el.tag.split("}")[-1]] = (el.text or "").strip()
        key = (f.get("cusip", ""), f.get("putCall", ""))
        row = merged.setdefault(key, {
            "name": f.get("nameOfIssuer", ""),
            "cusip": f.get("cusip", ""),
            "putCall": f.get("putCall", ""),
            "shares": 0,
            "value": 0,
        })
        row["shares"] += int(float(f.get("sshPrnamt", "0") or 0))
        row["value"] += int(float(f.get("value", "0") or 0))
    return list(merged.values())


def fix_units(rows):
    import statistics
    prices = [r["value"] / r["shares"] for r in rows if r["shares"] > 0 and r["value"] > 0]
    if prices and statistics.median(prices) < 1:
        for r in rows:
            r["value"] = r["value"] * 1000
        print("NOTE: values looked like thousands, scaled x1000")
    return rows


def load_holdings(cik, meta):
    url = find_info_table(cik, meta["accession"])
    return fix_units(parse_table(get(url).text))


def build(inv):
    sec_name, metas = recent_13f(inv["cik"], 2)
    cur_meta = metas[0]
    rows = load_holdings(inv["cik"], cur_meta)

    prev_meta = None
    prev_map = None
    prev_total = 0
    if len(metas) > 1:
        prev_meta = metas[1]
        prev_rows = load_holdings(inv["cik"], prev_meta)
        prev_total = sum(r["value"] for r in prev_rows)
        prev_map = {}
        for r in prev_rows:
            prev_map[(r["cusip"], r["putCall"])] = r

    total = sum(r["value"] for r in rows)
    seen = set()
    counts = {"new": 0, "added": 0, "reduced": 0, "unchanged": 0, "sold": 0}

    for r in rows:
        r["weight"] = round(r["value"] / total * 100, 2) if total else 0
        key = (r["cusip"], r["putCall"])
        seen.add(key)
        if prev_map is None:
            r["status"] = ""
            r["change_shares"] = 0
            r["change_pct"] = None
            continue
        p = prev_map.get(key)
        if p is None:
            r["status"] = "new"
            r["change_shares"] = r["shares"]
            r["change_pct"] = None
        else:
            diff = r["shares"] - p["shares"]
            r["change_shares"] = diff
            r["change_pct"] = round(diff / p["shares"] * 100, 1) if p["shares"] else None
            if diff > 0:
                r["status"] = "added"
            elif diff < 0:
                r["status"] = "reduced"
            else:
                r["status"] = "unchanged"
        counts[r["status"]] += 1

    sold = []
    if prev_map is not None:
        for key, p in prev_map.items():
            if key not in seen:
                sold.append({
                    "name": p["name"],
                    "cusip": p["cusip"],
                    "putCall": p["putCall"],
                    "shares": p["shares"],
                    "value": p["value"],
                })
        sold.sort(key=lambda s: s["value"], reverse=True)
        counts["sold"] = len(sold)

    rows.sort(key=lambda r: r["value"], reverse=True)
    return {
        "name": inv["name"],
        "sec_name": sec_name,
        "cik": inv["cik"],
        "period": cur_meta["period"],
        "filed": cur_meta["filed"],
        "prev_period": prev_meta["period"] if prev_meta else None,
        "prev_filed": prev_meta["filed"] if prev_meta else None,
        "total_value": total,
        "prev_total_value": prev_total,
        "positions": len(rows),
        "counts": counts,
        "holdings": rows[:MAX_HOLDINGS],
        "sold": sold[:MAX_SOLD],
    }


def main():
    results = []
    ok = 0
    for inv in INVESTORS:
        try:
            res = build(inv)
            results.append(res)
            ok += 1
            print("OK", inv["name"], "|", res["sec_name"], "|", res["period"],
                  "|", res["positions"], "positions", res["counts"])
        except Exception as e:
            results.append({"name": inv["name"], "cik": inv["cik"], "error": str(e)[:200]})
            print("FAILED", inv["name"], "|", e)
    os.makedirs("docs", exist_ok=True)
    with open("docs/13f.json", "w", encoding="utf-8") as fp:
        json.dump({"investors": results}, fp, ensure_ascii=False, indent=1)
    if ok == 0:
        raise SystemExit("All investors failed")


main()
