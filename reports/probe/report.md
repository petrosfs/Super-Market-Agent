# Price-source probe

| Chain | Verdict | HTTP status | Endpoints with prices |
|---|---|---|---|
| rewe | BLOCKED | 403, 403 | 0 |
| lidl | OK: JSON with prices | 200 | 1 |
| aldi_sued | OK: JSON with prices | 200, 200 | 4 |
| penny | OK: JSON with prices | 200 | 2 |
| edeka | BLOCKED | 403, 403 | 0 |
| kaufland | UNCLEAR | 200 | 0 |
| netto | BLOCKED | 403 | 0 |

## Discovered endpoints

- **lidl** `https://www.lidl.de/p/api/gridboxes/v2/DE/de?erpNumbers=100408539` (status 200, 15 price fields)
- **aldi_sued** `https://asl.api.aldi-sued.de/commerce/v3/product-search?currency=EUR&serviceType=walk-in&categoryKey=1588161425467253&limit=12&offset=0&servicePoint=B384` (status 200, 12 price fields)
- **aldi_sued** `https://asl.api.aldi-sued.de/commerce/v2/products?servicePoint=B384&serviceType=walk-in&skus=000000000761759001,000000000758173001,000000000746687001,000000000756187001,000000000751623001,000000000748661001,000000000756921007,000000000767087001,000000000000541558,000000000794200006&limit=12` (status 200, 10 price fields)
- **aldi_sued** `https://asl.api.aldi-sued.de/commerce/v3/product-search?currency=EUR&serviceType=walk-in&categoryKey=1588161425467253&limit=12&offset=0&servicePoint=B384` (status 200, 12 price fields)
- **aldi_sued** `https://asl.api.aldi-sued.de/commerce/v2/products?servicePoint=B384&serviceType=walk-in&skus=000000000761759001,000000000758173001,000000000746687001,000000000756187001,000000000751623001,000000000748661001,000000000756921007,000000000767087001,000000000000541558,000000000794200006&limit=12` (status 200, 10 price fields)
- **penny** `https://www.penny.de/.rest/offers/by-category/2026-52/top-angebote` (status 200, 20 price fields)
- **penny** `https://www.penny.de/.rest/offers/by-category/2026-52/obst-und-gemuese` (status 200, 20 price fields)