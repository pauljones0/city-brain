# Campaign finance sources — Saskatoon

Compiled 2026-12-16 (America/Regina). Public sources only; no auth was
bypassed and no 403s were encountered. Fetches from saskatoon.ca were
spaced ~1 s apart (under the ~2 req/s cap).

## Bottom line: summary vs donor-level

- The 2016, 2020 and 2024 **summary** PDFs are per-candidate totals only:
  contributions, expenses (excluding fundraising), filing status, and
  whether the expense limit was exceeded. **None of them contains
  donor-level rows.**
- Donor-level detail exists in the individual candidate filings.
  Bylaw No. 8491 requires Schedule C, a list of cumulative contributions
  of $100.00 or more per contributor (plus Schedule A statutory
  declaration, Schedule B fundraising, Schedule D statement).
- For 2024 those filings are posted as scanned, image-only PDFs grouped
  by office/ward (verified for Ward 5, below), so donor rows require OCR,
  not pdftotext. They were **not** parsed into
  `corpus/campaign-finance.json` in this pass: that file is the 2024
  summary text only, with `donor_rows: []` and `donor_row_count: 0`.
- No indexed individual-filing PDFs for 2016 or 2020 surfaced in the
  searches tried (below). A 2020 council information report (eScribe,
  not fetched here) states the City Clerk was to post each candidate's
  Statement of Campaign Contributions and Expenses on the City website
  and lists filing details in its Appendix 3 — a lead for donor-level
  2020 filings, unconfirmed as still reachable.

## 2024 (parsed)

- Source text: `corpus/campaign_finance_2024.txt` (plain pdftotext of
  `corpus/campaign_finance_2024.pdf`, 2 pages, "Campaign Disclosure
  Summary", Appendix 1).
- Source URL (from `data.md`):
  https://www.saskatoon.ca/sites/default/files/documents/city-clerk/2024_Campaign_Disclosure_Summary.pdf
- Parser: `corpus/parse_campaign.py` → `corpus/campaign-finance.json`.
- Coverage: **46 candidates** — 5 mayor, 41 councillor
  (Ward 1: 5, 2: 6, 3: 3, 4: 3, 5: 5, 6: 5, 7: 4, 8: 8, 9: 1, 10: 1).
  Status: 43 submitted, 2 late (Ronald Mantyka, Ward 8, Feb 14 2025;
  Justin Wiens, Ward 7, Feb 18 2025), 1 did not file (Mike Harder,
  mayor). Nobody exceeded the limit (mayor $277,809.40; ward
  $27,780.94).
- Reported totals (sum of non-null rows): contributions
  **$852,339.66**, expenses **$858,730.95**.
- Dash cells: plain pdftotext drops "-". Verified against
  `pdftotext -layout` of the PDF: Franklin Arthurs, Jean Beliveau and
  Devyn Gregoire show "-" for contributions (their single amount is
  expenses); Mike Harder shows "- / -" and "-" for exceeded-limit.
  JSON encodes these as `null`, which is not asserted to mean $0, so the
  totals above exclude them.
- Verification: an independent parse of `pdftotext -layout` output
  matched all 46 JSON rows (amounts, status, exceeded flag) with zero
  mismatches, and layout sums equal JSON sums to the cent
  (85,233,966 / 85,873,095 cents). Spot-checks: Cynthia Block
  $212,615.26 / $205,609.35; Gordon Wyant $291,953.00 / $274,464.80;
  Edward Agbai $4,524.78 / $4,520.42 (source text has "$4,524. 78"
  spacing, normalized by the parser).

### Donor-level 2024 (inspected, not saved, not parsed)

Search surfaced
https://www.saskatoon.ca/sites/default/files/documents/city-clerk/2024_Ward_5_Campaign_Disclosure.pdf
("Councillor Campaign Disclosure - Ward 5"). Fetched once to /tmp on
stormtrooper for inspection only (HTTP 200, 2,964,235 bytes, 23 pages),
then deleted; it is not in `corpus/`. It has no text layer beyond the
cover page. OCR (pdftoppm + tesseract) of pages 2–6 confirmed scanned
individual filings: Schedule A (Randy Donauer, totals matching the
summary: $27,549.76 / $21,991.59), Schedule B, and Schedule C with an
attached contributor spreadsheet (cumulative ≥$100 contributors;
Schedule C total $23,100.00 for that candidate). Donor names are not
reproduced here. Conclusion: 2024 donor-level data is public but
scan/OCR-bound, apparently one PDF per ward/office; enumerating and
OCR-ing those is a separate job.

## 2020 (fetched, summary-only, not parsed)

- URL (verbatim from web search):
  https://Saskatoon.ca/sites/default/files/documents/city-council/elections/2020/candidate_disclosure_summary.pdf
- Saved as `corpus/campaign_finance_2020.pdf`: HTTP 200, 136,070 bytes,
  2 pages, sha256
  `ad95674fa0d751c257ee259749c832fb65f1e4ae85e4184b317596be0fbbc67d`.
- "2020 Candidate Disclosure Summary": **38 candidates** (6 mayor,
  32 councillor), 27 submitted, 10 late, 1 did not file
  (Christopher Sicotte, Ward 3). Limits: mayor $229,497.92, councillor
  $22,949.79. Filing deadlines Mar 15 2021 (mayor) / Feb 16 2021
  (councillor). No donor rows; text layer extracts cleanly with
  `pdftotext -layout` if a future pass parses it.
- Also found, not fetched: the same summary as Appendix 2 of the
  Apr 26 2021 council information report on eScribe
  (DocumentId=134070 / report DocumentId=134431), which describes the
  Schedule A–D filing contents including Schedule C contributors ≥$100.

## 2016 (fetched, summary-only, not parsed)

- URL (verbatim from web search):
  https://www.Saskatoon.ca/sites/default/files/documents/city-council/elections/2016/2016-disclosure-summary.pdf
- Saved as `corpus/campaign_finance_2016.pdf`: HTTP 200, 14,271 bytes,
  2 pages, sha256
  `c3a47df076aa751896bb0e184bca671765189d5fe8b359d6a83546fa9ccbbbc4`.
- "2016 Municipal Elections — Disclosure - Campaign Contributions and
  Expenses" (last updated April 6, 2017): **42 candidates** (5 mayor,
  37 councillor), 39 with money rows, 8 marked LATE, 1 DID NOT FILE
  (Mike McKague, Ward 6), 2 withdrew (Henry Dayday, mayor; Pappy
  Papagiannis, Ward 6). Limits: mayor $200,749.56, councillor
  $20,074.96. No donor rows; clean text layer.

## Sources tried

Web searches (2026-12-16): `site:saskatoon.ca 2020/2016 campaign
disclosure summary PDF`; `"Campaign Disclosure Summary" Saskatoon 2016
OR 2020`; `"2016 Candidate Disclosure" Saskatoon mayor councillor
contributions` (found the 2016 PDF); `site:saskatoon.ca/.../elections/2016
disclosure`; `"Disclosure of Campaign Contributions" Saskatoon 2016
Charlie Clark Don Atchison`; donor-level probes `site:saskatoon.ca
"Campaign Disclosure" "Ward" 2024 PDF Schedule C contributors`,
`site:saskatoon.ca 2020 "Schedule C" campaign contributions`,
`site:saskatoon.ca/sites/default/files/documents/city-clerk 2024
campaign disclosure mayor ward`. The 2024 Ward 5 filing PDF surfaced
from the summary search; the Schedule C probes returned only Bylaw 8491
and the 2021 Municipal Review Commission report, no individual
2016/2020 filings. Direct fetches: 2016 summary (200), 2020 summary
(200), 2024 Ward 5 filings (200, inspection only). No 403/404 responses
were received, so nothing is recorded as blocked; 2016/2020 donor-level
filings are "not found via search", not "blocked".

## Files

- `corpus/parse_campaign.py` — parser (2024 summary text → JSON),
  with dash-cell disambiguation and spot-check assertions.
- `corpus/campaign-finance.json` — 46 candidates, donor rows 0.
- `corpus/campaign_finance_2016.pdf`, `corpus/campaign_finance_2020.pdf`
  — fetched summaries, unparsed.
- `corpus/campaign-sources.md` — this file.
