# City Brain — Saskatoon promise tracker: data ingestion map

Compiled 2026-12-15 (America/Regina) from public web search + page fetches.
Scope: council agendas/minutes, budgets/financials, payments/procurement, campaign promises.
All URLs below were returned verbatim by search/fetch tools. Do not reconstruct others.

## TL;DR for the builder

- **Meetings are the spine.** Saskatoon runs eScribe: `pub-saskatoon.escribemeetings.com`.
  Agenda packages are PDFs via `FileStream.ashx?DocumentId=<id>`; post-minutes are HTML
  via `Meeting.aspx?Id=<guid>&Agenda=PostMinutes&lang=English`. Searchable since 2016.
- **Money has no cheque register.** No public accounts-payable / payments-to-vendors ledger
  was found. Payment proxies, in strength order: (1) bids&tenders awarded summaries with
  vendor + amount, (2) sole-source (non-standard procurement ≥$25k) open-data dataset,
  (3) council expense disclosures, (4) budget vs actuals in finance reports.
- **Promises are scattered.** No official promise registry. Sources: 2024 campaign
  coverage/surveys, mayoral platform reporting, 2026-2029 Strategic Plan priorities,
  budget news releases (commitments with dollars), council motions in minutes.
- **Corruption-warning signals available today:** sole-source frequency/value by vendor
  and department, repeat non-standard awards, contract amendments "(a)", ACAN use,
  vendor concentration in awarded tenders, promise-vs-budget mismatch, expense outliers.
  These are flags for review, never proof of corruption. Label them that way in output.

## 1. Council agendas / minutes

### Entry points
- Meetings hub: http://www.saskatoon.ca/meeting
  - Agendas posted Wed 4:00 p.m. the week before; minutes unofficial until approved next meeting.
  - Keyword search over agendas/minutes since 2016; pre-Apr-2016 in Council/Boards archives.
  - RSS feed for new Council / GPC / SPC / advisory agendas (subscribe for incremental ingest).
- How to interact / schedule: https://www.saskatoon.ca/city-hall/city-council-boards-committees/interacting-council-committees
  - Regular Business typically last Wednesday monthly 9:30 a.m., Public Hearing 6:00 p.m.,
    Council Chamber, 222 3rd Avenue North. Livestream + archived video per meeting.

### Sample records scraped
1. Post-minutes HTML (full text, 1,521 lines fetched):
   https://pub-saskatoon.escribemeetings.com/Meeting.aspx?Id=3b512d57-b95d-420a-afc9-a69af7be4844&Agenda=PostMinutes&lang=English
   - Regular Business Meeting, Oct 28, 2026. Structure: moved/seconded, in-favour lists
     (Mayor Block + councillors named), CARRIED UNANIMOUSLY (10 to 0), absent noted.
   - Money motions inline, e.g. $1,200,000 slope-failure remediation funded from Waste
     Processing Capital and Replacement Reserve to P.02050; Capital P.02051 Landfill
     Optimization +$3,039,900 ICIP-funded; P.01281 +$84,000. Capital project IDs (P.xxxxx)
     are join keys to budgets.
   - Question period gives promise-adjacent commitments with dates (road reopenings,
     warming centres opening Nov 1, signal installation targets).
2. Agenda package PDF pattern (committee, Mar 5, 2025):
   https://pub-saskatoon.escribemeetings.com/FileStream.ashx?DocumentId=231263
3. Public Hearing agenda PDF (Feb 26, 2025):
   https://pub-saskatoon.escribemeetings.com/FileStream.ashx?DocumentId=230984
4. Regular Business minutes PDF (Jan 29, 2025):
   https://pub-saskatoon.escribemeetings.com/filestream.ashx?DocumentId=231098
   - Includes conflict-of-interest declarations (e.g. item 3.1) — useful integrity signal.
5. Pre-2016 archive PDF sample (Apr 27, 2015 minutes):
   https://www.saskatoon.ca/sites/default/files/documents/city-clerk/boards-committees/agendas-minutes/2015/m_council_270415.pdf

### Ingestion notes
- Enumerate meetings from the hub/RSS, then fetch agenda PDF + post-minutes HTML per meeting.
  DocumentId is sequential-ish; do not brute-force blindly — crawl hub links.
- Parse: meeting type/date, item numbers (8.2.1 style), report codes in brackets
  (e.g. [PDCS2024-0105], [CK 225-4-3]), moved/seconded, vote split, dollar amounts,
  capital project IDs, file numbers. Savant extraction over whole packages; Snap verdicts
  only on extracted structured rows.
- Third-party mirror seen (do not depend on it): https://canada.theboringparts.com/city/pub-saskatoon/2025/
  claims 267 substantive 2025 meetings with summaries. Useful cross-check for coverage counts.

## 2. Budgets and financials

### Entry points
- Multi-Year Budget hub: https://www.saskatoon.ca/city-hall/budget-finances/multi-year-budget
- Finance reports / annual report / public accounts:
  https://www.saskatoon.ca/city-hall/budget-finances/our-performance-finance-related-reports/finance-related-reports
- City Auditor reports (integrity layer):
  https://www.saskatoon.ca/city-hall/mayor-city-councillors/independent-office-city-auditor/audit-reports

### Sample figures scraped (promise-vs-spend anchors)
- 2026/2027 budget approved Nov 28, 2025 (news release CF25-11651):
  https://static1.squarespace.com/static/6777183a56959136ce502c8c/t/692e3e92584f721266e476e3/1764638354738/City+of+Saskatoon+Budget+2026-2027.pdf
  - Roads/resurfacing/snow: $84.4M (2026), $89.4M (2027).
  - Facility Maintenance: $18.17M (2026), $19.26M (2027), described as largest ever.
  - Transit police support: $600k (2026), $1.00M (2027).
  - Property tax: 6.70% (2026), 5.81% (2027) after $4.92M / $549,100 reductions.
- Preliminary 2026/2027 forecast:
  https://www.saskatoon.ca/news-releases/investing-growth-delivering-service-priorities-preliminary-20262027-multi-year-business-plan-budget
  - Transit capital $52.7M (fleet + LINK BRT); deliberations Nov 25-27, 2025.
- Forecast briefing PDF: https://www.saskatoon.ca/sites/default/files/2026-2027%20Budget%20Forecast-Media%20Briefing.pdf
  - Phase-ins: Link operating $3.5M (2027), East Leisure Centre $400k/$400k,
    Fire Stations 10/11 $399,200 / $2,459,600. Inflation $14.2M/$15.9M, growth $8.2M/$4.9M.
- 2027 budget approval (Nov 25, 2026): tax increase cut to 5.26% from 5.81% planned;
  majority of increases to Transportation, Police, Fire.
  https://www.saskatoon.ca/news-releases/city-council-approves-2027-budget-supporting-core-services-roads-transit-public-safety-and-growing
- 2024 actuals: civic surplus $12.27M (1.96% favourable) on $626.18M budget;
  reserves $359.4M at year-end; AAA stable (S&P). Snow & Ice deficit $6.48M,
  Transit surplus $4.96M.
  https://www.saskatoon.ca/news-releases/city-saskatoon-2024-annual-report-now-available-online
  https://Saskatoon.Ca/news-releases/preliminary-2024-year-end-financials-city-expects-surplus-civic-operations-budget
- EY Financial Review Audit (Jan 15, 2025): deficits 2020-2022, snow borrowing 2023.
  https://www.saskatoon.ca/sites/default/files/documents/city-clerk/reports-publications/City%20of%20Saskatoon%20-%20Financial%20Review%20Audit%20-%20Final%20Report%20vF.pdf

### Ingestion notes
- Treat each budget line as a dated commitment: {year, program, amount, source release}.
  Promise tracker joins campaign/strategic priorities -> budget lines -> year-end actuals.
- Capital project IDs from minutes (P.xxxxx) are the bridge between votes and spend.

## 3. Payments / procurement (proxies — no cheque register found)

### 3a. bids&tenders awarded summaries — best vendor+amount source
- Portal: saskatoon.bidsandtenders.ca (notices/awards free without registration;
  documents/bidding need account). Procurement >$75,000 also on SaskTenders.ca.
- Vendor info page: https://www.saskatoon.ca/business-development/doing-business-city/bid-vendor-information
- Samples scraped:
  - RFQ 25-0025 Materials Testing, awarded May 21, 2025, split awards:
    Tetra Tech Canada Inc. $306,225 + $189,500; Allnorth Consultants Ltd. $276,775 + $238,750;
    Englobe Corp. $174,300 + $255,025; Thurber Engineering Ltd. $245,550;
    Clifton Engineering Group $54,925; WSP Canada $49,575 + $15,085 (excl. taxes).
    https://saskatoon.bidsandtenders.ca/Module/Tenders/en/Tender/Detail/108959ec-93b1-4732-94bd-427f457123eb
  - NS 25-0135 smart meters/AMI, sole-source to Elster Solutions LLC, $6,120,000 / 5 years,
    awarded Jun 20, 2025. https://saskatoon.bidsandtenders.ca/Module/Tenders/en/Tender/Detail/7502b532-d545-404c-a08b-b7f43b865e91
  - NS 26-0129 emergency snow pushing, Arnold Earthmoving Ltd., $75,000, Jan 30, 2026.
    https://saskatoon.bidsandtenders.ca/Module/Tenders/en/Tender/Detail/35d2e750-0105-4d2d-887a-e27fbbf12a82
  - NS 25-0412 Love Food Hate Waste, FoodMesh, $25,000, Jul 24, 2025.
    https://saskatoon.bidsandtenders.ca/Module/Tenders/en/Tender/Detail/d3a3457b-2e9d-435a-929c-5f8dd25f7739
  - NS 25-0187 backwash pump VFD, Siemens Canada Ltd., $27,664.61, Feb 28, 2025.
    https://saskatoon.bidsandtenders.ca/Module/Tenders/en/Tender/Detail/0b1b2457-2691-491f-aab0-623e6b1653ee
  - Pattern: NS = non-standard/sole-source, many award pages omit amount
    (e.g. catering, speedskating oval, eScribe software). Missing-amount rate is itself a metric.
- Third-party tender mirrors (cross-check only): https://www.procuredata.ca/department/?name=City%20of%20Saskatoon

### 3b. Sole-source open dataset — corruption-flag core
- Policy page: https://www.saskatoon.ca/business-development/doing-business-city/non-standard-procurement-sole-source
  - Non-standard procurements ≥$25,000, all departments, updated quarterly.
  - Agencies/boards/commissions excluded. "(a)" = amendment. Columns include Reason, ACAN.
- Dataset (ArcGIS Hub, JS app — fetch via ArcGIS REST, page text extraction fails):
  https://data-citysaskatoon.opendata.arcgis.com/datasets/9470d912e6204cb8964ff19e16cb8521_0/explore
  - Next step for builder: resolve the underlying FeatureServer layer from the dataset ID
    and query JSON/CSV. Do not scrape the Hub HTML.
- Open Data hub: https://opendata.saskatoon.ca/ (categories: Transit, City Administration,
  Land Surface, Transportation). Landing page:
  https://www.saskatoon.ca/services-residents/connect-your-city/open-data
  - Note: platform migrated Aug 26, 2024; not all legacy datasets moved.

### 3c. Council expenses + campaign finance
- Council Member Expenses: https://www.saskatoon.ca/city-hall/mayor-city-councillors/council-member-expenses
  - CCRA allowance (Policy C01-027): itemized, posted within 60 days of quarter-end.
  - Travel/training (Policy C01-023): annual per-councillor totals.
  - 2025 CCRA summary: https://Saskatoon.Ca/sites/default/files/documents/city-clerk/2025%20Communications%20Allowance.pdf
- 2024 campaign disclosure: https://www.saskatoon.ca/sites/default/files/documents/city-clerk/2024_Campaign_Disclosure_Summary.pdf
  - Mayor limit $277,809.40. Cynthia Block contributions $212,615.26, expenses $205,609.35.
    Gordon Wyant $291,953.00 / $274,464.80. Ward limit $27,780.94.
  - Donor-level detail, if needed, is in individual filings — not in the summary. Gap to close.

### 3d. Aggregate spend context
- Supply Chain Management Annual Report 2023 (covers 2022-2023):
  https://pub-saskatoon.escribemeetings.com/filestream.ashx?DocumentId=213292
  - Saskatchewan spend: 2022 $251,734,344 (73%), 2023 $257,451,704 (70%).
  - Indigenous procurement target: 5% of spend by 2026. Purchasing Policy C02-045.

## 4. Promises — where they actually live

### Mayor / council, 2024 election (Mayor Cynthia Block, elected Nov 13, 2024, ~45%)
- Platform themes reported: basic infrastructure, housing/homelessness (task force),
  modern transit (LINK BRT), downtown revitalization, reconciliation/inclusion,
  density near transit, affordability, community safety incl. 24/7 youth drop-in proposal.
- Sources:
  - https://en.wikipedia.org/wiki/Cynthia_Block (secondary; verify against primary)
  - https://strongtownsyxe.com/survey-response/cynthia-block.html (candidate survey, primary-ish:
    inward/upward growth, LINK pledge, City Centre Plan, arena only if no property-tax impact)
  - http://www.commonsensesaskatoon.com/election_2024_campaign_roundup_day_10 (daily promise roundups)
  - https://theskoop.ca/p/election-day-again
- Early delivery markers: Dec 2024 tax increase cut from ~6% to <5%; encampment/emergency
  shelter plan unlocking federal funds; homelessness task force + transit modernization
  named top 2025 priorities.

### Strategic Plan 2026-2029 (adopted Feb 25, 2026) — official promise scaffold
- https://www.saskatoon.ca/news-releases/city-adopts-new-strategic-plan-2026-2029
- Ten council priorities incl. Housing and Homelessness, Community Safety, Downtown,
  Transportation, Urban and Regional Growth (+ core services, culture/parks, economic
  development, environment, reconciliation/EDI per draft coverage).
- Use these as promise categories; attach budget lines + minutes motions + outcomes.

### Promise extraction schema (proposed)
{promiser, role, date, source_url, verbatim_short, category, measurable_target,
 deadline, budget_line_refs[], minutes_refs[], status: kept|in_progress|broken|unverifiable,
 evidence_urls[], snap_probability}
Rule: no status without evidence URL. "Unverifiable" is a valid, publishable verdict.

## 5. Corruption / integrity warning rules (flags, not accusations)
1. Sole-source share: NS value / total awarded value, by department and quarter.
2. Repeat sole-source vendor: same vendor ≥3 NS awards in 12 months.
3. Amendment creep: "(a)" contracts where amended total >> original.
4. Threshold clustering: awards just under $25k (dataset floor) or $75k (SaskTenders floor)
   — needs bids&tenders full list; dataset alone cannot see under-$25k.
5. Missing amounts on NS award pages (transparency metric).
6. Vendor concentration: top-10 vendor share of awarded dollars (materials-testing sample
   shows split awards to a small engineering pool — normal or not, flag for context).
7. Promise-spend mismatch: priority with rhetoric but flat/declining budget line.
8. Expense outliers: CCRA/travel per member vs peers, quarter spikes pre-election.
9. Conflict declarations vs votes on related items (minutes item 3.x).
10. Audit recommendation aging (City Auditor dashboard).

## 6. Gaps / next ingestion steps
- No cheque register / AP ledger found. If it exists, it is not linked from Open Data,
  procurement, or finance pages checked. Consider LAFOIP request; note Paul's p-card
  access requests are a separate track.
- ArcGIS dataset needs REST resolution (dataset ID above) for sole-source rows.
- eScribe enumeration: crawl hub + RSS; store agenda PDF, minutes HTML, video link per meeting.
- Campaign donor-level filings and councillor platform pages (wards) not yet collected.
- News archive (StarPhoenix/CBC) for promise quotes: paywall/licence care; cite, don't republish.
- Saskatoon Police / boards / commissions spend excluded from sole-source dataset — separate ingest.

## 7. Suggested pipeline shape
ingest (eScribe, bids&tenders, ArcGIS REST, budget PDFs, expenses)
-> normalize (meetings, motions, awards, budget lines, promises tables)
-> Savant whole-corpus extraction with citations (one request per corpus slice)
-> Snap structured verdicts (kept/broken, flag severity) with probabilities
-> report/infographic out, every claim linked to source URL + item/row ID.
