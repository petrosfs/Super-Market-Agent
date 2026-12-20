"""
Spike (throwaway): checks which German supermarket chains return price data
when their search pages are opened from a GitHub Actions runner.

For each chain, Playwright (headless Chromium) opens the search page for
"milch", records the HTTP status, detects bot walls, and captures every JSON
response that contains price fields (that is how we discover the endpoints).
Output: spike/out/report.json and spike/out/report.md (also shown in the job summary).
"""
import asyncio
import json
import os
import re
from pathlib import Path

from playwright.async_api import async_playwright

QUERY = "milch"
MUNICH_PLZ = "80331"

# For each chain: pages to open. Search URLs are best guesses; the homepage is a
# fallback so we can at least see whether the site lets us in.
CHAINS = {
    "rewe": [
        f"https://shop.rewe.de/productList?search={QUERY}",
        f"https://www.rewe.de/marktsuche/?searchTerm={MUNICH_PLZ}",
    ],
    "lidl": [
        f"https://www.lidl.de/q/search?q={QUERY}",
    ],
    "aldi_sued": [
        f"https://www.aldi-sued.de/de/suchergebnis.html?search={QUERY}",
        "https://www.aldi-sued.de/",
    ],
    "penny": [
        "https://www.penny.de/angebote",
    ],
    "edeka": [
        "https://www.edeka.de/eh/angebote.jsp",
        "https://www.edeka.de/",
    ],
    "kaufland": [
        "https://filiale.kaufland.de/angebote/uebersicht.html",
    ],
    "netto": [
        f"https://www.netto-online.de/search?q={QUERY}",
    ],
}

PRICE_KEYS = re.compile(
    r'"(price|prices|currentPrice|regularPrice|priceInCent|current_price|'
    r'salesPrice|grammage|unitPrice|basePrice|preis)"\s*:',
    re.I,
)
BLOCK_SIGNS = re.compile(
    r"captcha|access denied|zugriff verweigert|just a moment|attention required|"
    r"are you a robot|bot detection|request blocked|incapsula|perimeterx|datadome",
    re.I,
)
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
OUT = Path(__file__).parent / "out"


async def probe_url(browser, url):
    ctx = await browser.new_context(
        user_agent=UA, locale="de-DE", timezone_id="Europe/Berlin",
        viewport={"width": 1366, "height": 900},
    )
    page = await ctx.new_page()
    captured = []

    async def on_response(resp):
        try:
            ctype = resp.headers.get("content-type", "")
            if "json" not in ctype:
                return
            body = await resp.text()
            hits = len(PRICE_KEYS.findall(body))
            if hits:
                captured.append({
                    "url": resp.url[:300],
                    "status": resp.status,
                    "price_field_hits": hits,
                    "bytes": len(body),
                    "snippet": body[:400],
                })
        except Exception:
            pass

    page.on("response", on_response)
    result = {"url": url}
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(8000)  # let XHR calls finish
        title = await page.title()
        text = (await page.inner_text("body"))[:5000]
        result.update({
            "status": resp.status if resp else None,
            "final_url": page.url[:300],
            "title": title[:150],
            "blocked_signs": sorted(set(m.lower() for m in BLOCK_SIGNS.findall(title + " " + text))),
            "euro_signs_in_page": text.count("€"),
        })
    except Exception as e:
        first_line = str(e).splitlines()[0] if str(e) else ""
        result["error"] = f"{type(e).__name__}: {first_line[:150]}"
    result["json_with_prices"] = sorted(captured, key=lambda c: -c["price_field_hits"])[:5]
    await ctx.close()
    return result


def verdict(results):
    if any(r["json_with_prices"] for r in results):
        return "OK: JSON with prices"
    if any(r.get("euro_signs_in_page", 0) > 5 for r in results):
        return "PARTIAL: prices only in HTML"
    if any(r.get("blocked_signs") or (r.get("status") or 0) >= 400 for r in results):
        return "BLOCKED"
    return "UNCLEAR"


async def main():
    OUT.mkdir(exist_ok=True)
    report = {}
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        for chain, urls in CHAINS.items():
            results = [await probe_url(browser, u) for u in urls]
            report[chain] = {"verdict": verdict(results), "results": results}
            print(f"{chain:10s} {report[chain]['verdict']}", flush=True)
        await browser.close()

    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))

    lines = ["# Price-source probe", "", "| Chain | Verdict | HTTP status | Endpoints with prices |", "|---|---|---|---|"]
    for chain, r in report.items():
        statuses = ", ".join(str(x.get("status", x.get("error", "?"))) for x in r["results"])
        eps = sum(len(x["json_with_prices"]) for x in r["results"])
        lines.append(f"| {chain} | {r['verdict']} | {statuses} | {eps} |")
    lines += ["", "## Discovered endpoints", ""]
    for chain, r in report.items():
        for x in r["results"]:
            for c in x["json_with_prices"]:
                lines.append(f"- **{chain}** `{c['url']}` (status {c['status']}, {c['price_field_hits']} price fields)")
    md = "\n".join(lines)
    (OUT / "report.md").write_text(md)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write(md + "\n")


if __name__ == "__main__":
    asyncio.run(main())
