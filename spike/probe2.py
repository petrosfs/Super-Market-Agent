"""
Spike 2 (throwaway), based on the example address Hofheimer Straße 11, Pasing.

1. Geocode the address (Nominatim) and list nearby supermarkets (Overpass / OpenStreetMap).
2. Lidl: are food prices visible (search "vollmilch")?
3. Marktguru: are REWE / Edeka offers for Munich visible?
4. Aldi Süd: which store-related endpoints does the site call?

Output: spike/out2/report.json + report.md (also in the job summary).
"""
import asyncio
import json
import math
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.async_api import async_playwright

ADDRESS = "Hofheimer Straße 11, München"
RADIUS_M = 2500
CHAINS = ["lidl", "rewe", "edeka", "aldi", "penny", "netto", "kaufland"]
BOT_UA = "SuperMarketAgent/0.1 (+https://github.com/petrosfs/Super-Market-Agent)"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PAGES = {
    "lidl_food": "https://www.lidl.de/q/search?q=vollmilch",
    "marktguru_search": "https://www.marktguru.de/search/milch",
    "marktguru_rewe": "https://www.marktguru.de/rl/rewe/muenchen",
    "marktguru_edeka": "https://www.marktguru.de/rl/edeka/muenchen",
    "aldi_sued_stores": "https://www.aldi-sued.de/de/filialen.html",
}
PRICE_KEYS = re.compile(
    r'"(price|prices|currentPrice|regularPrice|priceInCent|salesPrice|unitPrice|basePrice|preis)"\s*:',
    re.I,
)
OUT = Path(__file__).parent / "out2"


def http_json(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": BOT_UA})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


def dist_m(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2)
    return round(12742000 * math.asin(math.sqrt(a)))


def locate():
    q = urllib.parse.urlencode({"q": ADDRESS, "format": "jsonv2", "limit": 1,
                                "addressdetails": 1, "countrycodes": "de"})
    hits = http_json("https://nominatim.openstreetmap.org/search?" + q)
    if not hits:
        return {"error": "address not found"}
    h = hits[0]
    lat, lon = float(h["lat"]), float(h["lon"])
    query = (f'[out:json][timeout:60];nwr["shop"="supermarket"](around:{RADIUS_M},{lat},{lon});'
             "out center tags;")
    data = http_json("https://overpass-api.de/api/interpreter",
                     urllib.parse.urlencode({"data": query}).encode())
    stores = []
    for e in data.get("elements", []):
        t = e.get("tags", {})
        la = e.get("lat") or e.get("center", {}).get("lat")
        lo = e.get("lon") or e.get("center", {}).get("lon")
        label = f'{t.get("brand", "")} {t.get("name", "")}'.lower()
        chain = next((c for c in CHAINS if c in label), None)
        stores.append({
            "chain": chain,
            "name": t.get("name"),
            "brand": t.get("brand"),
            "address": f'{t.get("addr:street", "")} {t.get("addr:housenumber", "")}, {t.get("addr:postcode", "")}'.strip(" ,"),
            "distance_m": dist_m(lat, lon, la, lo) if la and lo else None,
            "opening_hours": t.get("opening_hours"),
            "osm": f'{e["type"]}/{e["id"]}',
        })
    stores.sort(key=lambda s: s["distance_m"] or 1e9)
    return {"geocoded": h.get("display_name"), "lat": lat, "lon": lon,
            "postcode": h.get("address", {}).get("postcode"), "stores": stores}


async def probe(browser, url):
    ctx = await browser.new_context(user_agent=BROWSER_UA, locale="de-DE",
                                    timezone_id="Europe/Berlin",
                                    viewport={"width": 1366, "height": 900})
    page = await ctx.new_page()
    jsons = []

    async def on_response(resp):
        try:
            if "json" not in resp.headers.get("content-type", ""):
                return
            body = await resp.text()
            jsons.append({"url": resp.url[:300], "status": resp.status,
                          "price_field_hits": len(PRICE_KEYS.findall(body)),
                          "bytes": len(body), "snippet": body[:600]})
        except Exception:
            pass

    page.on("response", on_response)
    res = {"url": url}
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(10000)
        text = await page.inner_text("body")
        res.update({
            "status": resp.status if resp else None,
            "final_url": page.url[:300],
            "title": (await page.title())[:150],
            "euro_lines": [ln.strip()[:160] for ln in text.splitlines() if "€" in ln][:25],
            "mentions": {k: text.lower().count(k) for k in ["milbona", "rewe", "edeka", "pasing", "münchen", "81245", "81241"]},
        })
    except Exception as e:
        msg = str(e).splitlines()[0] if str(e) else ""
        res["error"] = f"{type(e).__name__}: {msg[:150]}"
    res["json"] = sorted(jsons, key=lambda j: -j["price_field_hits"])[:12]
    await ctx.close()
    return res


async def main():
    OUT.mkdir(exist_ok=True)
    report = {}
    try:
        report["location"] = locate()
    except Exception as e:
        report["location"] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        for name, url in PAGES.items():
            report[name] = await probe(browser, url)
            print(name, report[name].get("status"), report[name].get("error", ""), flush=True)
        await browser.close()
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))

    loc = report["location"]
    md = ["# Probe 2: Hofheimer Straße 11, Pasing", ""]
    if "stores" in loc:
        md += [f"Geocoded: {loc['geocoded']} ({loc['lat']:.5f}, {loc['lon']:.5f})", "",
               "| Chain | Name | Address | Distance (m) |", "|---|---|---|---|"]
        md += [f"| {s['chain']} | {s['name']} | {s['address']} | {s['distance_m']} |" for s in loc["stores"]]
    else:
        md.append(f"Location error: {loc.get('error')}")
    for name in PAGES:
        r = report[name]
        md += ["", f"## {name}", f"status {r.get('status')} {r.get('error', '')} | title: {r.get('title')}",
               f"mentions: {r.get('mentions')}", ""]
        md += [f"- € `{ln}`" for ln in r.get("euro_lines", [])[:10]]
        md += [f"- JSON `{j['url']}` ({j['price_field_hits']} price fields)" for j in r["json"] if j["price_field_hits"]]
    text = "\n".join(md)
    (OUT / "report.md").write_text(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text + "\n")


if __name__ == "__main__":
    asyncio.run(main())
