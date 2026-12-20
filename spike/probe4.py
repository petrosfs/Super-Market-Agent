"""
Spike 4: reliable list of Munich supermarkets.

A) Overpass with retries and several mirrors (the error text is recorded).
B) Geofabrik Oberbayern extract, filtered locally with osmium (no Overpass needed).
   The workflow downloads and filters the file; this script reads the GeoJSON lines.

Output: spike/out4/report.md, report.json, stores_munich.json
"""
import json
import math
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

HOME = (48.1528122, 11.4740103)  # Hofheimer Straße 11, 81245 (Nominatim, probe 3)
RADIUS_M = 2500
CHAINS = ["lidl", "rewe", "edeka", "aldi", "penny", "netto", "kaufland", "norma"]
UA = "SuperMarketAgent/0.1 (+https://github.com/petrosfs/Super-Market-Agent)"
OVERPASS = [
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://z.overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
GEOJSONSEQ = Path(os.environ.get("STORES_GEOJSONSEQ", "/tmp/osm/supermarkets.geojsonseq"))
OUT = Path(__file__).parent / "out4"


def dist_m(a, b, c, d):
    p = math.pi / 180
    x = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return round(12742000 * math.asin(math.sqrt(x)))


def chain_of(tags):
    label = f'{tags.get("brand", "")} {tags.get("name", "")}'.lower()
    return next((c for c in CHAINS if c in label), None)


def store(tags, lat, lon, osm_id):
    return {
        "chain": chain_of(tags), "name": tags.get("name"), "brand": tags.get("brand"),
        "street": tags.get("addr:street"), "housenumber": tags.get("addr:housenumber"),
        "postcode": tags.get("addr:postcode"), "opening_hours": tags.get("opening_hours"),
        "lat": round(lat, 6), "lon": round(lon, 6), "osm": osm_id,
    }


def try_overpass():
    lat, lon = HOME
    q = f'[out:json][timeout:60];nwr["shop"="supermarket"](around:{RADIUS_M},{lat},{lon});out center tags;'
    tries = []
    for url in OVERPASS:
        for attempt in range(2):
            try:
                req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": q}).encode(),
                                             headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=90) as r:
                    data = json.load(r)
                tries.append({"url": url, "attempt": attempt, "status": r.status})
                stores = []
                for e in data["elements"]:
                    la = e.get("lat") or e.get("center", {}).get("lat")
                    lo = e.get("lon") or e.get("center", {}).get("lon")
                    if la and lo:
                        stores.append(store(e.get("tags", {}), la, lo, f'{e["type"]}/{e["id"]}'))
                return tries, stores
            except Exception as e:
                tries.append({"url": url, "attempt": attempt, "error": f"{type(e).__name__}: {str(e)[:120]}"})
                time.sleep(5)
    return tries, None


def centroid(geom):
    pts = []

    def walk(c):
        if isinstance(c[0], (int, float)):
            pts.append(c)
        else:
            for x in c:
                walk(x)
    walk(geom["coordinates"])
    return sum(p[1] for p in pts) / len(pts), sum(p[0] for p in pts) / len(pts)


def from_geofabrik():
    if not GEOJSONSEQ.exists():
        return None
    stores, seen = [], set()
    for line in GEOJSONSEQ.read_text().splitlines():
        line = line.strip("\x1e").strip()
        if not line:
            continue
        f = json.loads(line)
        props = f.get("properties", {})
        if props.get("shop") != "supermarket":
            continue
        lat, lon = centroid(f["geometry"])
        osm_id = f.get("id") or props.get("@id") or f"{lat},{lon}"
        if osm_id in seen:
            continue
        seen.add(osm_id)
        stores.append(store(props, lat, lon, str(osm_id)))
    return stores


def nearby(stores):
    lat, lon = HOME
    out = []
    for s in stores:
        d = dist_m(lat, lon, s["lat"], s["lon"])
        if d <= RADIUS_M:
            out.append({**s, "distance_m": d})
    return sorted(out, key=lambda s: s["distance_m"])


def main():
    OUT.mkdir(exist_ok=True)
    tries, op_stores = try_overpass()
    gf_stores = from_geofabrik()
    if gf_stores:
        (OUT / "stores_munich.json").write_text(json.dumps(gf_stores, ensure_ascii=False))
    report = {
        "overpass_tries": tries,
        "overpass_nearby": nearby(op_stores) if op_stores else None,
        "geofabrik_total_munich": len(gf_stores) if gf_stores else None,
        "geofabrik_by_chain": ({c: sum(1 for s in gf_stores if s["chain"] == c) for c in CHAINS + [None]}
                               if gf_stores else None),
        "geofabrik_nearby": nearby(gf_stores) if gf_stores else None,
    }
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str))

    md = ["# Probe 4: Munich supermarkets", "", "## Overpass tries"]
    md += [f"- {t['url']} #{t['attempt']}: {t.get('status', t.get('error'))}" for t in tries]
    md += ["", f"## Geofabrik: {report['geofabrik_total_munich']} supermarkets in Munich",
           f"By chain: {report['geofabrik_by_chain']}", ""]
    near = report["geofabrik_nearby"] or report["overpass_nearby"] or []
    md += [f"## Within {RADIUS_M} m of Hofheimer Straße 11", "",
           "| Chain | Name | Address | Distance (m) | Hours |", "|---|---|---|---|---|"]
    md += [f"| {s['chain']} | {s['name']} | {s['street'] or ''} {s['housenumber'] or ''} | {s['distance_m']} | {s['opening_hours'] or ''} |"
           for s in near]
    text = "\n".join(md)
    (OUT / "report.md").write_text(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    main()
