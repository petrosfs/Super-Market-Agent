"""
Spike 3 (throwaway): plain HTTP checks, no browser.
1. Nominatim geocode + Overpass nearby supermarkets (with mirror fallback).
2. Marktguru offers API with a Pasing postal code.
3. Open Prices (Open Food Facts) coverage in Munich.
Output: spike/out3/report.json + report.md
"""
import json
import math
import os
import urllib.parse
import urllib.request
from pathlib import Path

ADDRESS = "Hofheimer Straße 11, München"
RADIUS_M = 2500
CHAINS = ["lidl", "rewe", "edeka", "aldi", "penny", "netto", "kaufland"]
UA = "SuperMarketAgent/0.1 (+https://github.com/petrosfs/Super-Market-Agent)"
OVERPASS = ["https://overpass-api.de/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter",
            "https://overpass.private.coffee/api/interpreter"]
OUT = Path(__file__).parent / "out3"


def get(url, data=None, headers=None):
    h = {"User-Agent": UA, "Accept": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:300].decode("utf-8", "replace")
    except Exception as e:
        return None, f"{type(e).__name__}: {str(e)[:200]}"


def dist_m(a, b, c, d):
    p = math.pi / 180
    x = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return round(12742000 * math.asin(math.sqrt(x)))


def location():
    q = urllib.parse.urlencode({"q": ADDRESS, "format": "jsonv2", "limit": 1, "addressdetails": 1, "countrycodes": "de"})
    st, hits = get("https://nominatim.openstreetmap.org/search?" + q)
    res = {"nominatim_status": st}
    if st != 200 or not hits:
        res["error"] = str(hits)[:300]
        return res
    h = hits[0]
    lat, lon = float(h["lat"]), float(h["lon"])
    res.update({"geocoded": h["display_name"], "lat": lat, "lon": lon,
                "postcode": h.get("address", {}).get("postcode")})
    query = f'[out:json][timeout:60];nwr["shop"="supermarket"](around:{RADIUS_M},{lat},{lon});out center tags;'
    for url in OVERPASS:
        st, data = get(url, urllib.parse.urlencode({"data": query}).encode())
        res.setdefault("overpass_tries", []).append({"url": url, "status": st})
        if st == 200 and isinstance(data, dict):
            break
    else:
        return res
    stores = []
    for e in data.get("elements", []):
        t = e.get("tags", {})
        la = e.get("lat") or e.get("center", {}).get("lat")
        lo = e.get("lon") or e.get("center", {}).get("lon")
        label = f'{t.get("brand", "")} {t.get("name", "")}'.lower()
        stores.append({
            "chain": next((c for c in CHAINS if c in label), None),
            "name": t.get("name"),
            "address": f'{t.get("addr:street", "")} {t.get("addr:housenumber", "")}'.strip(),
            "distance_m": dist_m(lat, lon, la, lo) if la and lo else None,
            "opening_hours": t.get("opening_hours"),
        })
    res["stores"] = sorted(stores, key=lambda s: s["distance_m"] or 1e9)
    return res


def marktguru(plz):
    out = {}
    for q in ["milch", "butter"]:
        url = ("https://api.marktguru.de/api/v1/offers/search?" +
               urllib.parse.urlencode({"as": "web", "limit": 50, "offset": 0, "q": q, "zipCode": plz}))
        st, data = get(url)
        entry = {"status": st}
        if st == 200 and isinstance(data, dict):
            results = data.get("results", [])
            entry["total"] = data.get("totalResults")
            retailers = {}
            for r in results:
                for adv in r.get("advertisers", []) or []:
                    n = adv.get("name")
                    retailers[n] = retailers.get(n, 0) + 1
            entry["retailers"] = retailers
            entry["sample"] = [{
                "product": (r.get("product") or {}).get("name"),
                "brand": ((r.get("brand") or {}).get("name")),
                "price": r.get("price"), "old_price": r.get("oldPrice"),
                "unit": r.get("unit"), "reference_price": r.get("referencePrice"),
                "retailers": [a.get("name") for a in r.get("advertisers", []) or []],
                "valid_from": (r.get("validityDates") or [{}])[0].get("from"),
                "valid_to": (r.get("validityDates") or [{}])[0].get("to"),
            } for r in results[:8]]
            entry["keys"] = sorted(results[0].keys()) if results else []
        else:
            entry["body"] = str(data)[:300]
        out[q] = entry
    return out


def open_prices():
    out = {}
    q = urllib.parse.urlencode({"osm_address_city": "München", "size": 100, "order_by": "-price_count"})
    st, data = get("https://prices.openfoodfacts.org/api/v1/locations?" + q)
    out["status"] = st
    if st == 200 and isinstance(data, dict):
        items = data.get("items", [])
        out["total_locations"] = data.get("total")
        out["cities_seen"] = sorted({(i.get("osm_address_city") or "") for i in items})[:10]
        out["top"] = [{"name": i.get("osm_name") or i.get("osm_brand"), "city": i.get("osm_address_city"),
                       "price_count": i.get("price_count")} for i in items[:20]]
    else:
        out["body"] = str(data)[:300]
    return out


def main():
    OUT.mkdir(exist_ok=True)
    loc = location()
    plz = loc.get("postcode") or "81241"
    report = {"location": loc, "marktguru_plz": plz, "marktguru": marktguru(plz), "open_prices": open_prices()}
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))

    md = ["# Probe 3", "", f"Location: {loc.get('geocoded')} | postcode {loc.get('postcode')} | "
          f"nominatim {loc.get('nominatim_status')} | overpass {loc.get('overpass_tries')}", ""]
    if loc.get("stores"):
        md += ["| Chain | Name | Address | Distance (m) |", "|---|---|---|---|"]
        md += [f"| {s['chain']} | {s['name']} | {s['address']} | {s['distance_m']} |" for s in loc["stores"]]
    md += ["", f"## Marktguru (PLZ {plz})"]
    for q, e in report["marktguru"].items():
        md.append(f"- **{q}**: status {e['status']}, total {e.get('total')}, retailers {e.get('retailers')}")
        for s in e.get("sample", []):
            md.append(f"  - {s['retailers']} {s['brand']} {s['product']}: {s['price']} (was {s['old_price']}) "
                      f"ref {s['reference_price']} {s['valid_from']}..{s['valid_to']}")
    op = report["open_prices"]
    md += ["", "## Open Prices (München)", f"status {op['status']}, locations {op.get('total_locations')}, cities {op.get('cities_seen')}"]
    md += [f"- {t['name']} ({t['city']}): {t['price_count']} prices" for t in op.get("top", [])]
    text = "\n".join(md)
    (OUT / "report.md").write_text(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
