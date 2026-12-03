import os, json, time
import requests
import xml.etree.ElementTree as ET

UA = os.environ.get("SEC_USER_AGENT", "").strip()
if not UA:
    raise SystemExit("SEC_USER_AGENT secret is missing")
HEADERS = {"User-Agent": UA}

INVESTORS = [
    {"name": "Berkshire Hathaway", "cik": "1067983"},
]


def get(url):
    time.sleep(0.3)
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r


def latest_13f(cik):
    data = get("https://data.sec.gov/submissions/CIK%010d.json" % int(cik)).json()
    recent = data["filings"]["recent"]
    for i, form in enumerate(recent["form"]):
        if form == "13F-HR":
            return {
                "accession": recent["accessionNumber"][i],
                "filed": recent["filingDate"][i],
                "period": recent["reportDate"][i],
            }
    raise RuntimeError("No 13F-HR found")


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


def build(inv):
    meta = latest_13f(inv["cik"])
    url = find_info_table(inv["cik"], meta["accession"])
    rows = parse_table(get(url).text)
    total = sum(r["value"] for r in rows)
    for r in rows:
        r["weight"] = round(r["value"] / total * 100, 2) if total else 0
    rows.sort(key=lambda r: r["value"], reverse=True)
    return {
        "name": inv["name"],
        "cik": inv["cik"],
        "period": meta["period"],
        "filed": meta["filed"],
        "total_value": total,
        "positions": len(rows),
        "holdings": rows,
    }


def main():
    out = {"investors": [build(i) for i in INVESTORS]}
    os.makedirs("docs", exist_ok=True)
    with open("docs/13f.json", "w", encoding="utf-8") as fp:
        json.dump(out, fp, ensure_ascii=False, indent=1)
    for inv in out["investors"]:
        print(inv["name"], inv["period"], inv["positions"], "positions")


main()
