# Saskatoon bids&tenders — public crawl

Generated 2026-12-17 01:46 UTC by `corpus/crawl_bids.py` (public, unauthenticated; no login attempted).

## Source and method

- List: `https://saskatoon.bidsandtenders.ca/Module/Tenders/en/Home/BidsHomepage` — the page's own search endpoint `POST /Module/Tenders/en/Tender/Search/{nodeId}` (status=all, limit=100/page), anonymous session + the page's anti-forgery token.
- Awarded details: `/Module/Tenders/en/Tender/Detail/{guid}/` — vendor tables are embedded ExtJS JSON stores in the public HTML; some tenders add an "Awarded Summary" prose amount.
- Etiquette: User-Agent `CityBrainResearch/1.0 (+https://github.com/pauljones0/city-brain; public unauthenticated crawl, max 2req/s)`; >=0.55s between request starts (<2 req/s); backoff on 429/5xx; hard stop on 403 / login redirect / bot challenge.
- This summary was rebuilt from the raw cache (`--parse-only`, no network requests); the cache holds every fetched list/detail response, so the counts below are the crawl's counts.
- Cache: `corpus/bids-cache/` (783 detail HTML files, 29.8 MB total; gitignored, not committed). Re-running resumes from cache; `--parse-only` rebuilds outputs with no network.
- Redaction: contact person, email, street address and postal code fields are dropped (company + city/province/country only); prose is scrubbed of emails, phone numbers and postal codes. Purchasing representatives are not recorded.

## Counts

- List rows enumerated: **941** (endpoint reported total 941; browser notes 2026-12-16: 941 total / 783 awarded).
  - Awarded: 783
  - Closed: 114
  - Terminated: 24
  - Open: 18
  - Cancelled: 2
- Awarded detail pages parsed: 783/783 (100.0%) of awarded.

## Awarded vendor / amount parse rates

- Awarded vendor named (table, else summary prose): 775/783 (99.0%)
- Award amount parsed (table, else summary prose): 709/783 (90.5%)
- Both vendor and amount: 708/783 (90.4%)
- Amount only from summary prose (no table amount): 246
- Neither vendor nor amount: 7
- Multiple awarded vendors: 67
- Sum of parsed award amounts: $574,832,101.74 CAD (first amount per vendor-table entry, else summary amount; tax treatment varies and is recorded per row where stated — treat as a floor, not audited spend), plus $1,248,876.17 USD across 18 summary-prose awards stated in USD (`awarded_summary_currency`).

### Top awarded vendors by parsed total

| Vendor | Awards | Parsed total |
|---|---|---|
| Hamm Construction Ltd | 16 | $161,616,865.80 |
| Amrize Canada Inc. | 5 | $51,958,196.65 |
| ASL PAVING LTD. | 9 | $35,192,422.66 |
| Nova Bus Inc. | 1 | $22,295,911.12 |
| Pattison ID | 1 | $16,112,543.00 |
| Acadia Construction Inc. | 11 | $14,739,148.10 |
| Prairie Paving (2006)Inc | 8 | $11,709,098.20 |
| PCL Construction Management Inc. | 3 | $10,318,710.00 |
| VCM Construction Ltd. | 2 | $7,892,401.53 |
| Canadian Corps of Commissionaires North Saskatchewan Inc. | 2 | $6,848,267.14 |
| D. Jorgenson Holdings O/A Northern Blacktop | 2 | $6,742,890.00 |
| Sautner Concrete Services Inc. | 5 | $6,695,540.00 |
| Graham Construction and Engineering LP | 6 | $6,407,965.00 |
| Elster Solutions LLC | 1 | $6,120,000.00 |
| Central Asphalt / Lafarge Construction | 2 | $5,661,105.00 |
| Emco Corporation | 1 | $5,357,103.00 |
| Suer & Pollon Mechanical | 2 | $5,259,240.00 |
| Allan Construction | 2 | $5,032,649.00 |
| Modaxo Traffic Management USA Inc. | 1 | $4,723,200.00 |
| FIRMA CONTRACTING INC. | 1 | $4,558,157.34 |

### Awarded by classification / bid type

- classification: Services 397, Goods 237, Construction 134, Services Related To Goods 15
- bid_type: Non-Standard 255, RFQ-Low Bid 253, NRFP 117, RFQ-High Score 107, ITT 27, RFSQ 14, RFP 6, Sale 4
- Awarded-date range parsed: 2025-01-17 to 2026-12-10 (783 rows).

## Blockers / login walls

- No 429/403/login-redirect/bot-challenge blocker stopped this crawl.
- Detail pages still show login-gated sections (783/783 awarded pages, verbatim notice): "This information is only available to invited bidders and registered plan takers. To view this information you must login to your account." Those sections (e.g. plan takers / documents / addenda / meetings, depending on the tender) were not fetched; the bid details, awarded table and submitted companies on the same page are public.

## Caveats

- One JSONL row per list tender (all statuses); only Awarded rows are enriched from detail pages, so classification / awarded date / vendors are null for Open/Closed/Cancelled/Terminated rows.
- `award_amount` is the sum of the first dollar amount in each awarded-vendor table entry, falling back to the first amount in the Awarded Summary prose (`award_amount_source` says which; `award_amounts_all` / `awarded_summary_amounts_all` keep every amount found). Multi-year / unit-price / tax-inclusive vs tax-exclusive values are as published.
- Non-standard (NS) awards often have an empty vendor table ("No Awarded Vendors") with the amount only in summary prose; `awarded_summary_vendor` is regex-extracted from that prose ("awarded ... to X for ...") and should be checked against `awarded_summary` before quoting — a few source summaries truncate or garble the vendor name.
- Bid number is the human-stable ID; `tender_id` is the list GUID, which worked directly for public detail pages in this crawl.
- The 2026-12-16 browser-notes examples do not match the public detail pages: RFQ 26-0472 shows Rollins Machinery Limited, $489,784.00 (notes: Fer-Marc, $1,075,300; Fer-Marc is a submitted bidder there) and RFQ 26-0500 shows Fer-Marc Equipment Ltd., $263,230.08 (notes: Cubex, $1,074,060). This crawl records the public detail pages as published.
- Categories are as published and are sometimes very broad (whole taxonomy branches selected).
- Rows with a vendor but no amount are mostly qualified-supplier rosters / standing offers / call-out rankings whose published Value is empty, "--", "sealed" or a call-out rank; no amount is published for them.
- Four bid numbers appear twice in the list (an Awarded original plus a Closed/Open ongoing-intake or reissue with the same number, e.g. RFSQ 25-0315); `tender_id` is unique per row.

## Files

- `corpus/bids-tenders.jsonl` — one row per tender.
- `corpus/bids-tenders.md` — this summary.
- `corpus/crawl_bids.py` — crawler (resumable).
- `corpus/bids-cache/` — raw HTML/JSON cache (gitignored, not committed).
