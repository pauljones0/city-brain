# Council expenses — sources and reconciliation

Fetched/parsed 2026-12-16 (America/Regina) on stormtrooper, repo `/home/paul/city-brain`.
No commit made. `gaps.md` not edited.

## Deliverables

- `corpus/expenses.json` — CCRA 2025, per-member totals, by payment-month,
  by derived category, all 181 line items, vendor totals, reconciliation block.
- `corpus/parse_expenses.py` — reproducible parser; aborts on any reconciliation mismatch.
- `corpus/expenses-sources.md` — this file.
- Fetched PDFs + plain-`pdftotext` `.txt` for other years (table below), in `corpus/`.

## 2025 source (parsed)

- Index page: https://www.saskatoon.ca/city-hall/mayor-city-councillors/council-member-expenses (HTTP 200)
- Report: "Council Communications and Constituency Relations Allowance - 2025",
  Policy C01-027, submitted to Governance and Priorities Committee 2026-02-11,
  expenses to end of December 2025. Appendix 1 = Mayor, Appendix 2 = Councillors.
- PDF: https://www.saskatoon.ca/sites/default/files/documents/city-clerk/2025%20Communications%20Allowance.pdf
- Local (pre-existing, not re-fetched): `corpus/ccra_expenses_2025.pdf`
  (279,026 bytes, 9 pages, sha256 `8534f4a6b0881a2cb13edc9375ea5020a158cc9946410b5feb47062833cf6af2`)
  and `corpus/ccra_expenses_2025.txt` (17,108 bytes,
  sha256 `166a573b0058c89743b256951e6f2c8c58fa979b796a74e91b7ae6eeb8adc20d`).
- Verified: the `.txt` is byte-identical to plain `pdftotext` output on the PDF.
  Plain output groups each page by column (dates / descriptions / amounts in
  separate blocks, interleaving across members on shared pages), so row
  alignment is lost in the `.txt`. The parser therefore runs
  `pdftotext -layout` on the same PDF to recover rows, then cross-checks every
  parsed description and amount against the `.txt`.
- Amounts are as printed ($); the report does not state currency, presumed CAD.
- This is CCRA only. Travel/training is a separate allowance/report series
  (fetched below, not parsed into `expenses.json`).
- `by_month` is payment-date month, not service period — many items post
  31-Dec as year-end catch-ups (Dec 2025 = $40,364.52 of $143,523.35).
- `category_derived` is a keyword heuristic in `parse_expenses.py`
  (`CATEGORY_RULES`), not a source field. Descriptions are verbatim.

### Per-member totals, 2025 CCRA

| Member | Role | Budget | Total reported = computed | % budget | Line items |
|---|---|---:|---:|---:|---:|
| Cynthia Block | mayor | 134,000.00 | 88,086.21 | 65.74 | 37 |
| Troy Davies | councillor | 10,000.00 | 8,252.65 | 82.53 | 28 |
| Randy Donauer | councillor | 10,000.00 | 8,783.29 | 87.83 | 17 |
| Bev Dubois | councillor | 10,000.00 | 9,604.64 | 96.05 | 18 |
| Scott Ford | councillor | 10,000.00 | 1,048.03 | 10.48 | 13 |
| Zach Jeffries | councillor | 10,000.00 | 6,653.97 | 66.54 | 16 |
| Holly Kelleher | councillor | 10,000.00 | 7,278.54 | 72.79 | 11 |
| Kathryn MacDonald | councillor | 10,000.00 | 4,425.35 | 44.25 | 8 |
| Jasmin Parker | councillor | 10,000.00 | 199.02 | 1.99 | 4 |
| Robert Pearce | councillor | 10,000.00 | 327.94 | 3.28 | 2 |
| Senos Timon | councillor | 10,000.00 | 8,863.71 | 88.64 | 27 |
| **Councillors subtotal** | | **100,000.00** | **55,437.14** | 55.44 | 144 |
| **All members** | | **234,000.00** | **143,523.35** | 61.34 | 181 |

### Reconciliation (all pass; parser asserts each)

- Every member's line items sum exactly to their reported total (difference 0.00 × 11).
- Councillor totals sum to Appendix 2 reported actual: $55,437.14; budgets to $100,000.00.
- Mayor line items sum to reported "Total Spent" $88,086.21 (budget $134,000.00).
- By-month and by-category breakdowns each sum to the member total, per member.
- Every parsed description and amount string appears in `ccra_expenses_2025.txt`.

Spot-checks against the source layout text:

1. Mayor, 31-Dec, "Board Dynamics: Consulting Services (September to December)"
   $15,800.00 — matches; Appendix 1 "Total Spent: $88,086.21" — matches.
2. Bev Dubois, 31-Dec, "Globe Printers Ltd.: Ward 9 Calendar Cards" $2,044.02 —
   matches; her 18 items sum to reported $9,604.64.
3. Jasmin Parker: 50.00 + 47.70 + 51.50 + 49.82 = 199.02 — matches reported
   Individual Total $199.02 on $10,000.00 budget.

Derived-category totals (all members, heuristic): payroll_and_staff_support
$56,912.22; professional_and_contract_services $29,807.72 (incl. Board Dynamics
$23,900.00 in 2 items); website_software_and_subscriptions $24,241.06;
advertising_and_promotion $11,248.34; printing_mailouts_and_delivery $9,296.65;
hospitality_meetings_and_venue $5,042.99; events_tickets_and_sponsorships
$4,454.90; gifts_and_community_support $2,135.95; publications $383.52.
No item fell into `other_unclassified`.

## Other years fetched from the index page

Method: public links only, no auth, no bypass attempts. Identifiable
User-Agent `CityBrain-research/1.0 (public council expenses dataset; contact
via repo owner)`, ≥0.6 s between requests (<2 req/s). Every PDF link on the
page was attempted except 2025 CCRA (already in corpus): 30 attempted,
29 saved (HTTP 200), 1 blocked (below). No HTTP 403s encountered.

**Blocked:** 2026 Communications Allowance Jan 1–Jun 30, 2026 —
https://www.saskatoon.ca/sites/default/files/media/documents/2026%20Communications%20Allowance%20%E2%80%93%20January%201%20to%20June%2030%2C%202026.pdf
returned **HTTP 500** on two spaced attempts (9,764-byte HTML error page,
"Page cannot be displayed … blocked by website protection service").
Not retried further, no URL variants tried. No data loss for 2026 year-to-date:
the Jan–Sep 2026 cumulative report was obtained and supersedes it.

**Truncation note:** five large PDFs initially downloaded truncated
(server stream resets): `ccra_expenses_2015`, `ccra_expenses_2018`,
`ccra_expenses_2019`, `ccra_expenses_2022`, `travel_training_expenses_2020`.
Each was completed with spaced HTTP Range resume requests (HTTP 206;
2019/2022 intermittently returned 502 on resume attempts and succeeded on
retry). Final files verified against server `content-length`, `%%EOF`
trailer, `pdfinfo` page count, and successful `pdftotext`.

**Size warning:** fetched PDFs total 418,901,733 bytes (~419 MB). Older
reports (2015–2022) are scanned receipt bundles of 190–413 pages, hence the
size; their `.txt` is only the embedded/OCR text layer and is incomplete
relative to page count (e.g. 2015 CCRA: 335 pages, 32,103 txt bytes).
2023/2024/2026 CCRA reports are summary-style like 2025 (5–12 pages) and
should parse with adaptation (2024 format differs: invoice/GST-rebate columns,
election-year split allowances). Decide gitignore/LFS before committing —
these were saved to `corpus/` as instructed but not committed.

### Years obtained

- CCRA final reports: **2015–2025 complete** (2015–2024 fetched here, 2025 pre-existing).
- CCRA 2026 partials: Jan–Mar and Jan–Sep obtained; Jan–Jun HTTP 500 (above).
- Travel & training reports: **2015–2025**, including all four 2015 and four
  2016 parts (common / individual / other / mayor).

### Fetch inventory

| Local file | HTTP | PDF bytes | Pages | Txt bytes | Source link (anchor on index page) |
|---|---:|---:|---:|---:|---|
| corpus/ccra_expenses_2026_jan-sep.pdf | 200 | 788,251 | 8 | 15,421 | [2026 Communications Allowance - January 1 to September 30, 2026](https://www.saskatoon.ca/sites/default/files/media/documents/2026%20Communications%20Allowance%20-%20January%201%20-%20September%2030%2C%202026.pdf) |
| ccra_expenses_2026_jan-jun (not saved) | 500 | - | - | - | [2026 Communications Allowance - January 1 to June 30, 2026](https://www.saskatoon.ca/sites/default/files/media/documents/2026%20Communications%20Allowance%20%E2%80%93%20January%201%20to%20June%2030%2C%202026.pdf) |
| corpus/ccra_expenses_2026_jan-mar.pdf | 200 | 691,208 | 5 | 6,874 | [2026 Communications Allowance - January 1 to March 31, 2026](https://www.saskatoon.ca/sites/default/files/documents/city-clerk/2026%20Communications%20Allowance%20-%20January%201%20to%20March%2031%2C%202026.pdf) |
| corpus/ccra_expenses_2024.pdf | 200 | 1,004,552 | 11 | 23,012 | [2024 Communications Allowance - Final Report](https://www.saskatoon.ca/sites/default/files/documents/city-clerk/Council%20Communications%20and%20Constituency%20Relations%20Allowance%20-%202024.pdf) |
| corpus/ccra_expenses_2023.pdf | 200 | 791,968 | 12 | 22,863 | [2023 Communications Allowance - Final Report](https://www.saskatoon.ca/sites/default/files/documents/city-clerk/reports-publications/Admin%20Report%20-%20Council%20Communications%20and%20Constituency%20Relations%20Allowance%20-%202023.pdf) |
| corpus/ccra_expenses_2022.pdf | 200 | 60,891,777 | 376 | 152,214 | [2022 Communications Allowance - Final Report](https://www.saskatoon.ca/sites/default/files/documents/city-clerk/reports-publications/2022%20Communications%20Allowance%20-%20Final%20Report.pdf) |
| corpus/ccra_expenses_2021.pdf | 200 | 13,244,762 | 381 | 227,146 | [2021 Communications Allowance - Final Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/council_ccra_final_2021.pdf) |
| corpus/ccra_expenses_2020.pdf | 200 | 14,855,605 | 191 | 52,950 | [2020 Communications Allowance - Final Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/council_ccra_final_2020.pdf) |
| corpus/ccra_expenses_2019.pdf | 200 | 30,272,831 | 410 | 390,207 | [2019 Communications Allowance - Final Report](https://www.saskatoon.ca/sites/default/files/documents/city-clerk/council_ccra_final_2019.pdf) |
| corpus/ccra_expenses_2018.pdf | 200 | 36,104,869 | 413 | 341,694 | [2018 Communications Allowance - Final Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/council_ccra_final_2018.pdf) |
| corpus/ccra_expenses_2017.pdf | 200 | 45,508,046 | 340 | 153,982 | [2017 Communications Allowance - Final Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/communications_allowance_2017_-_compressed_for_website.pdf) |
| corpus/ccra_expenses_2016.pdf | 200 | 25,564,480 | 305 | 286,729 | [2016 Communications Allowance - Final Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/communications_allowance_2016_-_compressed_for_website.pdf) |
| corpus/ccra_expenses_2015.pdf | 200 | 36,401,899 | 335 | 32,103 | [2015 Communications Allowance - Final Report](https://www.saskatoon.ca/sites/default/files/documents/city-clerk/communications_allowance_2015_-_compressed_for_website.pdf) |
| corpus/travel_training_expenses_2025.pdf | 200 | 518,090 | 7 | 8,285 | [2025 Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-clerk/2025%20Travel%20and%20Training%20Expense%20Report.pdf) |
| corpus/travel_training_expenses_2024.pdf | 200 | 565,584 | 7 | 8,757 | [2024 Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-clerk/City%20Council%20Travel%20and%20Training%20Expenses%20-%202024.pdf) |
| corpus/travel_training_expenses_2023.pdf | 200 | 235,981 | 6 | 9,594 | [2023 Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-clerk/reports-publications/Admin%20Report%20-%20City%20Council%20Travel%20and%20Training%20Expenses%20-%202023.pdf) |
| corpus/travel_training_expenses_2022.pdf | 200 | 27,806,728 | 190 | 77,278 | [2022 Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-clerk/reports-publications/2022%20City%20Council%20Travel%20and%20Training%20Expense%20Report.pdf) |
| corpus/travel_training_expenses_2021.pdf | 200 | 11,213,050 | 89 | 53,585 | [2021 Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/admin_report_-_city_council_travel_and_training_expenses_-_2021.pdf) |
| corpus/travel_training_expenses_2020.pdf | 200 | 19,538,107 | 91 | 25,505 | [2020 Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/admin_report_-_city_council_travel_and_training_expenses_-_2020.pdf) |
| corpus/travel_training_expenses_2019.pdf | 200 | 17,872,066 | 302 | 368,262 | [2019 Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/admin_report_-_city_council_travel_and_training_expenses_-_2019.pdf) |
| corpus/travel_training_expenses_2018.pdf | 200 | 37,242,171 | 413 | 480,988 | [2018 Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/leg_report_-_city_council_travel_and_training_-_2018.pdf) |
| corpus/travel_training_expenses_2017.pdf | 200 | 35,786,502 | 277 | 324,478 | [2017 Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/leg_report_-_city_council_travel_and_training_-_2017.pdf) |
| corpus/travel_training_expenses_2016_common.pdf | 200 | 157,399 | 3 | 2,190 | [2016 Common Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/attachment_2_-_common_travel_and_training_2016_-_councillors.pdf) |
| corpus/travel_training_expenses_2016_individual.pdf | 200 | 151,586 | 3 | 1,754 | [2016 Individual Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/attachment_1_-_individual_travel_and_training_2016_-_councillors.pdf) |
| corpus/travel_training_expenses_2016_other.pdf | 200 | 146,266 | 3 | 1,462 | [2016 Other Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/attachment_3_-_other_travel_and_training_2016_-_councillors.pdf) |
| corpus/travel_training_expenses_2016_mayor.pdf | 200 | 1,108,606 | 1 | 1,379 | [2016 Travel and Training Expense Report - Mayor's Office](https://www.saskatoon.ca/sites/default/files/documents/city-council/attachment_4_-_travel_expenses_-_2016_-_mayor.pdf) |
| corpus/travel_training_expenses_2015_common.pdf | 200 | 8,927 | 2 | 2,416 | [2015 Common Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/revised_-_attachment_2_-_common_travel_and_training_details_2015.pdf) |
| corpus/travel_training_expenses_2015_individual.pdf | 200 | 8,682 | 2 | 2,144 | [2015 Individual Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/revised_-_attachment_1_-_individual_travel_and_training_details_2015.pdf) |
| corpus/travel_training_expenses_2015_other.pdf | 200 | 8,411 | 2 | 1,879 | [2015 Other Travel and Training Expense Report](https://www.saskatoon.ca/sites/default/files/documents/city-council/attach_3_-_other_travel_and_training_details_2015.pdf) |
| corpus/travel_training_expenses_2015_mayor.pdf | 200 | 413,329 | 1 | 1,538 | [2015 Travel and Training Expense Report - Mayor's Office](https://www.saskatoon.ca/sites/default/files/documents/city-council/attachment_4_-_travel_and_training_mayor_2015.pdf) |

Each saved PDF has a sibling `.txt` with the same stem (plain `pdftotext`).
