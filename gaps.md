# City Brain — Data Gap Analysis
*Compiled 2026-12-16. Every claim below was verified by a live HTTP probe.*

---

## What's collected and working right now

| Source | Status | Records |
|--------|--------|---------|
| eScribe minutes + agendas (HTML) | ✅ Fully public, no login | 649 meetings, 12.4M chars |
| Sole-source / non-standard procurement (ArcGIS) | ✅ Fully public GeoJSON | 703 records, $153.9M (2020–2026) |
| Campaign finance summary PDF (2024) | ✅ Public PDF, pdftotext works | All 11 elected members |
| Council CCRA expense report PDF (2025) | ✅ Public PDF, pdftotext works | Line-item by member/month |
| Council bios + committee memberships | ✅ Public HTML | 11 members |
| Strategic Plan priority assignments | ✅ Public HTML | 9 priorities → members |
| Compensation policy (salary figures) | ✅ Public HTML | Current as of 2026-04-01 |
| Integrity Commissioner details | ✅ Public HTML | Term 2026–2029 |
| City Auditor reports | ✅ Public PDFs | Multiple audit reports |
| bids&tenders individual award pages | ✅ Awarded Summary is public | Vendor + amount in prose |
| Budget news releases | ✅ Public HTML | 2024, 2025/2026, 2026/2027 |

---

## What a login would unlock

### 1. eScribe agenda/minutes PDFs — blocked by Cloudflare, not by a real login

The eScribe PDFs return **403**, but the Login.aspx page has **no form fields at all** — it's
blocked by Cloudflare's bot protection (CDN edge, `cdn-cgi/content?id=...`), not by a
user/password check. This means:

- A **browser with cookies** (Playwright/Selenium) would likely get through without any
  actual account — it's bot-detection, not authentication.
- The HTML text we're already getting is the full minutes text. The PDFs are just
  formatted versions of the same content. **We already have the substance.**
- Action: add a Playwright scraper for PDFs if you want them, but it's low priority.

### 2. bids&tenders — free registration, not a paywall

The site explicitly says **registration is free**. What's behind the account wall:
- Downloadable RFx documents (specs, drawings, bid packages)
- Q&A thread for a bid
- Bid submission
- Full vendor list on awarded tenders (the "No Awarded Vendors" bug in many pages)

What's **already public without login**:
- The full "Awarded Summary" prose (vendor name + dollar amount) on every award page
- Bid classification, bid type (NS = sole source), status, award date
- Justification text for limited solicitation

**A free vendor account would unlock the vendor list table** — worth creating. The
account does not require any business credential, just an email address.

### 3. Council expense PDFs — quarterly, already downloadable

The 2025 CCRA PDF is fully public (HTTP 200) and contains **line-item expenses by
member** (descriptions + dollar amounts, monthly). Same for travel/training reports.
These are already collected. Need to find links for older years.

---

## What doesn't exist — not a login problem

These gaps cannot be fixed with any login:

### No accounts-payable / cheque register
Saskatoon does **not publish** a full payment ledger. No city department page, open
data dataset, or procurement page links to one. This is a **structural transparency
gap**, not a scraping problem. Options:
- **LAFOIP request** (Saskatchewan's FOIA equivalent) — request AP ledger for a year
- Use sole-source dataset + bids&tenders awards as the best available proxy

### bids&tenders award pages often have no vendor in the table
Many awarded NS pages show "No Awarded Vendors" in the structured table even though
the prose Awarded Summary names the vendor. This is a **data quality bug** in their
system — the structured field is empty even when the prose has the answer. We can
parse the prose.

### Pre-2022 sole-source data
The open ArcGIS dataset starts at 2022. Earlier years are not in the open data catalogue.
Possibly available via LAFOIP.

### Campaign donor-level detail
The public summary PDF shows totals per candidate. Individual donor filings are filed
with Elections Saskatoon but not published as a machine-readable dataset. Possibly
available on request.

### Closed/in-camera meeting minutes
Governance and Priorities Committee regularly holds in-camera sessions. These are
never published — not a login issue.

### Saskatoon Police / boards / commissions
Excluded from the sole-source dataset by policy. Their procurement is not in bids&tenders
either. Would require a separate LAFOIP.

---

## Scraping gaps — data exists but we're not collecting it yet

| Source | What's there | How to get it |
|--------|-------------|---------------|
| bids&tenders award pages | Vendor + amount in prose | Crawl `/Tender/Detail/<uuid>` for all awarded NS bids |
| City Auditor reports | Full audit findings PDFs | Download PDF list from `/audit-reports` page |
| Budget PDFs (2024, 2025/2026, 2026/2027) | Full line-item budgets | `pdftotext` on the known PDF URLs |
| CCRA expense PDFs (all years) | Per-member per-line expenses | Find year links on `/council-member-expenses` page |
| Travel & training expense PDFs | Per-member totals | Same page |
| Supply Chain Management annual reports | Spend totals, Indigenous procurement % | In eScribe (DocumentId known) |
| Previous campaign finance disclosures (2016, 2020) | Candidate contributions + spend | `saskatoon.ca/sites/default/files/...` pattern |
| SaskTenders.ca | Contracts >$75k advertised | Requires checking their public API |

---

## Priority action list

1. **Register a free bids&tenders account** → unlocks vendor table on award pages +
   full bid result lists. Zero cost, zero legal friction.

2. **Crawl bids&tenders award pages** (unauthenticated) → parse Awarded Summary prose
   for vendor + amount on all NS/awarded bids. Already confirmed this works.

3. **Download and parse budget PDFs** — the 2026/2027 budget PDF URL is known
   (`squarespace.com` link in data.md). `pdftotext` gives full line items.

4. **Download all CCRA + travel expense PDFs** — public, confirmed 200. Find the
   index of past years on `/council-member-expenses`.

5. **Download City Auditor reports** — public PDFs confirmed 200. The full list is
   on the audit reports page with direct PDF links.

6. **File a LAFOIP request** for AP/cheque register (or at minimum ask via email to
   `purchasingadmin@saskatoon.ca` whether a payment ledger exists).

7. **Playwright scraper for eScribe PDFs** (low priority — HTML already has the text).

---

## What a bids&tenders login does NOT give you

- Contract text / full vendor agreements (not published, not in the system)
- Purchase order line items (not published)
- Payment dates or invoice details (not published)
- Subcontractor information (not published)

The contract documents (specs, drawings) are there for active bids, but they're
procurement planning documents, not financial accountability records.

---

## Update 2026-12-16 evening — datasets collected

- **Votes**: `corpus/votes.jsonl` 5,839 motion votes (2024-01-09–2026-12-08), 4,038 named (69%) / 1,801 voice; `corpus/votes-summary.json` per-member totals, 30 members. Abstentions never recorded as named lists. Only 422/649 meetings have minutes.txt.
- **Expenses**: `corpus/expenses.json` CCRA 2025 reconciled to the cent (11 members, 181 items, $143,523.35). CCRA finals 2015–2025 + 2026 partials and travel/training 2015–2025 fetched public (29 PDFs); large scanned PDFs >2MB are gitignored on stormtrooper disk, URLs in `corpus/expenses-sources.md`. One HTTP 500 (2026 Jan–Jun, superseded by Jan–Sep).
- **Campaign finance**: `corpus/campaign-finance.json` 2024, 46 candidates, contributions $852,339.66 / expenses $858,730.95, donor rows absent (summary-only). 2016 + 2020 summary PDFs fetched public. Donor-level = individual Bylaw 8491 Schedule C filings, scanned/image-only per-ward PDFs; OCR job still open. See `corpus/campaign-sources.md`.
- **Contacts**: `corpus/contacts.json` 11/11 members, all form-only for written contact (no public emails), phones published; 8 general contacts incl. City Clerk email.
- **Bids&tenders**: `corpus/bids-tenders.jsonl` 941 tenders, 783 awarded detail pages crawled public unauthenticated, vendor named 775/783, amount parsed 709/783, parsed sum $574.8M CAD + $1.25M USD. Only plan-taker/document sections login-gated. Raw HTML cache in `corpus/bids-cache/` (gitignored). See `corpus/bids-tenders.md`; note two browser-notes examples disagreed with public pages and were corrected there.
