# City Brain — Report, Infographic, and Corruption-Warning Design

Contextmaxxing entry (deadline Tue Dec 15, 2026, 11:59pm PT). City Brain is an
E2E agent skill: council minutes / agendas / budgets / payments in → SubQ
Savant long-context extraction → SubQ Snap structured verdicts → cited
report + infographic out. This doc designs the output side and the
corruption-warning rule engine. It is the spec the pipeline builds to.

Design constraints carried from the build:
- Savant is slow (deep read, minutes); Snap is fast (<1s, 256 questions,
  2,500 options, probabilities). Output must show that split: Snap verdicts
  are probabilities, never bare yes/no; Savant supplies cited evidence.
- Every claim in the report carries a citation (source doc + page/section +
  verbatim quote). No citation, no claim. This is the anti-hallucination
  contract and the judges' "claims verified" test.
- Corruption output is warnings / red flags for human review, never
  accusations. Language rule below is mandatory in every surface.
- Mobile-first, no-scroll summary, minimal words (outage-map lessons apply:
  customer POV, KISS, first screen answers "what happened to my money and
  the promises made to me").

---

## 1. Report structure (the deliverable)

One report per run (e.g. per council term, per year, or per topic query).
Generated as Markdown + HTML from the same JSON, so the infographic, the X
demo, and the repo README all render identical numbers.

### 1.0 Header / verdict strip
- City, period covered, corpus size: `N documents · X tokens read in one
  Savant request · M promises tracked · $Y payments traced`.
- Corpus-size line is mandatory and prominent: it is the long-context proof
  (top-tier entries show multi-million-token single requests).
- One-line verdict: e.g. "41% of tracked promises kept, 23% broken, 36%
  still open. 7 payment red flags need review."

### 1.1 Promise scorecard (core section)
Table, one row per promise:
| Promise (short) | Who | Made (date, source) | Deadline | Status | Snap p(kept) | Evidence |
- Status taxonomy (closed set): `kept`, `partially kept`, `broken`,
  `in progress`, `not yet due`, `abandoned / superseded`, `unverifiable`.
- Status is decided by code from Snap probability + evidence presence, not
  by Savant prose: p ≥ 0.75 + ≥1 citation → kept; p ≤ 0.25 + citation →
  broken; between → partially kept / in progress by deadline; no evidence
  either way → unverifiable (never silently dropped).
- Each row expands to: verbatim promise quote, verbatim evidence quotes,
  links to source PDFs with page numbers.
- Aggregate block above the table: counts and % by status, by person, by
  topic (roads, transit, housing, taxes, safety…), and median days late
  for broken/late promises.

### 1.2 Money trail (payments section)
- Total spend traced, by vendor (top 20), by department, by year.
- Promise-to-spend joins: for each promise with a dollar figure, promised
  $ vs actually spent $, variance %, and where the money went instead if
  traceable.
- Vendor concentration: top vendor share, Herfindahl index over vendors,
  repeat-vendor table (vendor, contracts, total, sole-source count).

### 1.3 Red flags (corruption warnings, see §3)
- Ranked list, severity first. Each flag: rule ID, plain-language
  description, the transactions/documents involved, dollar exposure,
  Snap probability, and the exact evidence citations.
- Explicit "checked and clean" list: rules that ran and found nothing, so
  absence of a flag is itself reported (coverage honesty).

### 1.4 Contradictions and disappeared commitments
- Statements that changed across documents: promise reworded, deadline
  quietly moved, budget line renamed/removed, risk warning dropped between
  years (the Elide pattern applied to a city).
- Side-by-side verbatim quotes, old vs new, with dates. This is the
  section chunked RAG structurally cannot produce; lead the demo with it.

### 1.5 Timeline
- Chronological event spine: promise made → budget allocated → contract
  awarded → payment(s) → deadline → outcome. One timeline per major
  promise/topic; a global timeline in the appendix.

### 1.6 Method and limits (mandatory, short)
- Sources ingested (with URLs and retrieval dates), token count, models
  used (Savant for extraction/reasoning, Snap for verdicts), thresholds,
  known gaps (closed meetings, missing years, payments below disclosure
  threshold), and the standing disclaimer (§3.4).
- Reproducibility: command to re-run, corpus manifest hash.

### 1.7 Appendix
- Full promise register (machine-readable JSON/CSV alongside), payment
  table, source manifest.

---

## 2. Infographic design

One shareable image (X demo) + one interactive HTML page (live demo).
Same data, same numbers; the image is a rendered crop of the page's top.

### 2.1 Layout (top to bottom, mobile-first, no scroll for the summary)
1. **Headline strip**: "Saskatoon Promise Tracker" + period + corpus proof
   line ("Read 3.1M tokens of council records in one request").
2. **Score donut**: kept / partial / broken / open, with % labels. The
   single most shareable element; big numerals.
3. **Promise ledger bars**: per-person horizontal stacked bars
   (kept/partial/broken/open), sorted by broken share. Names only for
   elected officials in public records.
4. **Money flow**: promised $ vs spent $ per topic, paired bars with
   variance callouts; or a simple Sankey budget → department → top
   vendors if data supports it. Paired bars are the safe default.
5. **Red-flag cards**: top 3–5 flags as cards: severity chip, one-line
   plain description, $ exposure, "evidence" link. Amber/red chips, but
   wording stays "flag for review" (§3.4).
6. **Contradiction spotlight**: one old-vs-new quote pair, side by side,
   dates attached. This is the viral hook.
7. **Footer**: sources, method one-liner, "Built with SubQ Savant + Snap",
   repo link, disclaimer microcopy.

### 2.2 Visual rules
- Palette: neutral civic (ink navy / slate) + status colors kept=green,
  partial=amber, broken=red, open=grey-blue. Status colors are the only
  saturated colors; everything else muted. Works in light and dark.
- Type: one sans, numerals tabular; headline ≥ 28px on mobile, body ≥ 14px.
- Every chart labelled in plain words, no jargon ("promises kept", not
  "fulfilment rate"). No chart without its denominator ("of 87 promises").
- Accessibility: status never conveyed by color alone (labels + icons),
  alt text generated from the same JSON, contrast ≥ 4.5:1.
- Export: PNG 1600×2000 (4:5, X-friendly) + SVG; HTML page is the live
  demo with expandable evidence rows.

### 2.3 Demo narrative (60 seconds, for the X post/video)
1. Corpus proof: N docs, X tokens, one request.
2. Donut: the score.
3. One broken promise with verbatim quotes.
4. One red flag with the payment trail.
5. "Chunking can't see this" — the contradiction spotlight.

---

## 3. Corruption-warning rules

Two layers: deterministic rules in code (auditable, threshold-based) and
Snap judgment questions (probabilities over the whole context). A warning
fires only with cited evidence attached. Severity = f(dollar exposure,
rule weight, Snap probability), ranked, capped display at top 20 with the
full list in the appendix.

### 3.1 Payment / procurement rules (deterministic)
- **R1 Sole-source concentration**: vendor receives ≥3 sole-source
  (non-competitive) contracts in period, or sole-source share of vendor's
  city revenue ≥50%. Severity scales with total $.
- **R2 Split purchases**: multiple payments/contracts to same vendor +
  department just below a competitive-bid or approval threshold within a
  rolling 90 days (each ≥80% of threshold, sum ≥150% of threshold).
  Thresholds are config, sourced from the city's procurement policy doc
  in the corpus; if policy not in corpus, rule reports "not run".
- **R3 Threshold hugging**: statistically excess mass of contract values
  in [90%, 100%) of an approval threshold vs [100%, 110%).
- **R4 Vendor concentration**: single vendor ≥15% of a department's
  traced spend, or department HHI above config threshold.
- **R5 Change-order creep**: contract final paid ≥130% of awarded amount,
  or ≥3 change orders. (Needs award + payment join; if join unavailable,
  rule reports coverage gap instead of guessing.)
- **R6 Round-number payments**: excess share of payments at exact round
  thousands vs expected distribution — weak signal, low severity alone,
  only surfaces combined with another flag on same vendor.
- **R7 Year-end spend spike**: department spends ≥2× its monthly median
  in final month of fiscal year ("use it or lose it" pattern).
- **R8 Duplicate / near-duplicate payments**: same vendor, amount within
  1%, ≤14 days apart, no distinct invoice/contract reference.
- **R9 New-vendor big first contract**: vendor's first traced contract is
  in the top decile by value with no prior smaller engagements.
- **R10 Dormant-then-large**: vendor inactive ≥2 years, then receives a
  top-quartile contract.

### 3.2 Promise / governance rules (deterministic + Snap)
- **R11 Promise–spend mismatch**: promise with stated $; traced spend on
  that commitment <50% or >200% of promised by deadline.
- **R12 Quiet deadline move**: same commitment appears in later documents
  with a later deadline and no explicit amendment motion found.
- **R13 Disappeared commitment**: promise/budget line present in year N,
  absent in N+1 with no completion or cancellation record.
- **R14 Reworded commitment**: material scope change between versions
  (Snap p(material change) ≥0.7) with no amendment record.
- **R15 Conflict adjacency**: contract awarded to a vendor named in the
  same minutes as a declared pecuniary interest, delegation, or
  sponsorship involving a decision-maker. Flag = adjacency only, wording
  per §3.4; never asserts a conflict occurred.
- **R16 In-camera growth**: share of meeting time/items closed to public
  rising ≥10 points year-over-year (governance transparency signal).
- **R17 Single-bid "competitive" awards**: competitive process with one
  bid received, repeated for same vendor/department ≥2 times.

### 3.3 Snap judgment layer
Snap scores each candidate flag and each promise with narrow questions
(one judgment per question, per Snap guidance), e.g.:
- p(this payment pattern is consistent with splitting to avoid a threshold)
- p(this promise was kept) / p(materially reworded) / p(still open)
- p(these two documents contradict each other on the same commitment)
Code thresholds the probabilities; Savant writes the cited explanation
only for flags that pass. Snap never sees a leading question ("is this
corrupt?") — questions ask about observable patterns only.

### 3.4 Language and safety rules (mandatory, all surfaces)
- Output vocabulary: "red flag", "pattern worth review", "unexplained by
  the documents provided". Never "corrupt", "fraud", "kickback", "stole",
  or any assertion of intent or wrongdoing by a named person.
- Every flag shows: what pattern matched, the evidence, plausible benign
  explanations (e.g. emergency procurement, framework agreement,
  threshold change), and what document would resolve it.
- Standing disclaimer in report + infographic footer: "Automated analysis
  of public records. Flags are statistical/documentary patterns for human
  review, not findings of wrongdoing."
- Named individuals appear only as promise-makers / voters from public
  records; payment flags name vendors and departments, not staff.
- If evidence is thin (single source, OCR-uncertain), flag is downgraded
  to "low confidence" or withheld; withheld count is reported.

### 3.5 Scoring and ranking
`severity = rule_weight × log10(1 + dollars_exposed) × snap_p`
(rule_weight 1–3 by rule class: splitting/sole-source/conflict-adjacency
= 3; concentration/change-order/mismatch = 2; round-number/spike = 1).
Display bands: high / medium / low by severity tertiles within the run,
with raw score shown. Ranking is for review order, not a guilt score;
say so in the report.

---

## 4. Data contract (what the pipeline must emit)

`report.json` is the single source for Markdown, HTML, and infographic:
```json
{
  "meta": {"city": "", "period": "", "documents": 0, "tokens_one_request": 0,
           "sources": [{"url": "", "retrieved": "", "sha256": ""}]},
  "promises": [{"id": "", "text": "", "who": "", "made": "", "deadline": "",
                "status": "kept|partial|broken|in_progress|not_yet_due|abandoned|unverifiable",
                "snap_p_kept": 0.0, "topic": "", "promised_dollars": null,
                "spent_dollars": null,
                "citations": [{"doc": "", "page": 0, "quote": ""}]}],
  "payments": {"total": 0, "by_vendor": [], "by_department": [], "hhi": 0.0},
  "flags": [{"rule": "R2", "severity": 0.0, "band": "high|medium|low",
             "description": "", "dollars_exposed": 0, "snap_p": 0.0,
             "benign_explanations": [], "citations": []}],
  "rules_run": [{"rule": "R1", "ran": true, "found": 0, "note": ""}],
  "contradictions": [{"old": {"date": "", "quote": "", "citation": {}},
                      "new": {"date": "", "quote": "", "citation": {}}}]
}
```
Validation gates before render: every promise/flag has ≥1 citation; every
status in the closed taxonomy; percentages recomputed from rows, never
hand-entered; rules that could not run are listed with reasons.

---

## 5. Build order (tonight, deadline-aware)

1. `report.json` emitter + validator (gates above).
2. Markdown report renderer (sections §1) — this alone is a submittable
   demo artifact.
3. Deterministic rules R1, R2, R4, R7, R8, R11 (need only payments +
   promises tables); R3/R5/R6 if joins exist.
4. Snap scoring pass over promises + candidate flags.
5. HTML infographic (§2) + PNG export.
6. Remaining rules + contradiction spotlight as time allows; each rule
   ships independently behind `rules_run` coverage reporting.
