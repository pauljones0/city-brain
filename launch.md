# City Brain launch pack

Contextmaxxing deadline: Tuesday, Dec 15, 2026, 11:59 p.m. PT.
Category target: Best Agent Workflow. Secondary: Best Document Intelligence, Most Viral.
Fill every `[bracket]` from the real run before posting. Do not post a number that is not in `report.json`.

---

## 1. Public repo README (copy to repo root as README.md)

# City Brain: Promise Tracker

What did your city promise, what did it spend, and what quietly disappeared?

City Brain is an end to end agent skill. Council minutes, agendas, budgets, and procurement records go in. A cited promise scorecard, money trail, and red flag report come out.

Built for the Subquadratic Contextmaxxing Competition with SubQ Savant and SubQ Snap.

## How it uses Savant

Savant (`subq-savant-1.4`) reads the whole corpus in one long context request: council minutes, agenda packages, budgets, strategic plans, campaign platforms, and procurement records. No chunking. No RAG.

That matters because the findings live between documents:

- A promise made in a campaign survey, funded in one budget, then renamed or dropped in the next.
- A deadline that moved in a later report with no amendment motion.
- A commitment that vanished between years with no completion or cancellation record.
- Spending that does not match the promise it was supposed to fund.

A short context model with retrieval can find a document. It cannot reliably see what changed across all of them.

Savant extracts every concrete promise with a verbatim quote and the document it came from. Quotes are then checked word for word against the cited source in code. A quote that is not in the source is flagged and its verdict forced to unclear, no matter what any model said.

## How it uses Snap

Snap (`subq-snap-1.3`) is the fast decision layer. It scores each promise against the evidence with typed probabilities: kept, broken, in progress, not yet due, or unclear, plus evidence strength and risk. Snap takes up to 256 questions per call, so a whole scorecard is scored in a few fast calls instead of hundreds of slow generations.

The split is deliberate. Savant is slow and deep, so it reads once. Snap is fast and typed, so it gates and scores. Plain code does the arithmetic.

## Corruption warnings, in code

Red flags are deterministic rules over payments and procurement, never model vibes:

- Sole source concentration by vendor and department
- Split purchases just under a tender threshold
- Threshold hugging, vendor concentration, duplicate looking payments
- Change order creep, year end spend spikes, new vendor big first contracts
- Promise versus spend mismatch, quiet deadline moves, disappeared commitments

Every flag ships with its evidence citations, dollar exposure, a Snap probability, and plausible benign explanations. Flags are patterns worth human review. They are not findings of wrongdoing.

## Data in, report out

Inputs, Saskatoon first, any city with public records next:

- Council agendas and minutes (eScribe, searchable since 2016)
- Multi year budgets, finance reports, auditor reports
- bids&tenders awarded summaries (vendor and amount)
- Non standard procurement / sole source open dataset
- Council expense disclosures and campaign finance summaries
- Campaign platforms, candidate surveys, strategic plan priorities

Outputs from one `report.json`, so every surface shows identical numbers:

- `report.md`: scorecard, money trail, red flags, contradictions, timeline, method and limits
- `infographic.html`: standalone shareable summary, no external assets
- `report.json`: machine readable promise register, payments, flags, citations

Every claim carries a citation. No citation, no claim. Rules that could not run are listed with the reason, so missing coverage is reported instead of hidden.

## Run it

```bash
export SUBQ_API_KEY=your_key_here
python3 pipeline.py --docs path/to/documents --payments path/to/payments.json --out out
python3 pipeline.py --selftest   # offline mock test, no key, no network
```

Stdlib only. The API key is read from the environment and never stored in the repo.

## Honest limits

- Saskatoon publishes no cheque register or accounts payable ledger that we could find. Payments are traced through awarded tenders, sole source disclosures, expenses, and budget actuals. That gap is stated in every report.
- Closed meetings, missing years, and payments below disclosure thresholds are invisible to this tool.
- Automated analysis of public records. Flags are statistical and documentary patterns for human review, not findings of wrongdoing.

## Built with

SubQ Savant for whole corpus extraction and contradiction finding. SubQ Snap for typed verdicts with probabilities. Deterministic code for money math and red flag rules.

---

## 2. Demo script (60 seconds, screen recording)

Caption rule: each on screen caption 128 characters or less. Show real numbers only.

**0:00 to 0:08, corpus proof**
Screen: terminal / report header.
Caption: `[N] documents. [X] tokens. One Savant request. No chunking, no RAG.`
Say: "This is every council record we could pull for Saskatoon, read in one request."

**0:08 to 0:20, the score**
Screen: infographic donut and per person bars.
Caption: `[N] promises tracked. [X]% kept, [Y]% broken, [Z]% still open.`
Say: "Every promise extracted with a verbatim quote, then scored by Snap with probabilities."

**0:20 to 0:35, one broken or disappeared promise**
Screen: promise row expanded, old quote beside new quote, dates visible.
Caption: `Promised [date]. Quietly gone by [date]. Both quotes, word for word.`
Say: "Chunked retrieval finds documents. It does not notice a commitment disappearing between them."

**0:35 to 0:50, money and red flag**
Screen: money trail, then top red flag card with evidence link.
Caption: `$[X] traced. [N] red flags for review, each with its evidence.`
Say: "Payments are checked by rules in code: sole source, split purchases, threshold hugging. Flags for review, not accusations."

**0:50 to 1:00, close**
Screen: repo, run command, report files.
Caption: `City Brain. Data in, cited report out. Repo linked below.`
Say: "Point it at your city. Public records in, cited scorecard out."

Backup 20 second cut for X if the full video is not ready: corpus proof, donut, contradiction pair, repo. Same captions, no new claims.

---

## 3. X post draft

Do not send without Paul approving the exact text. Replace brackets from `report.json` and the live repo.

### Main post

> I fed [X] tokens of Saskatoon council minutes, budgets, and procurement records to @subquadratic Savant in one request. No chunking, no RAG.
>
> It extracted [N] promises with verbatim quotes. Snap scored every verdict. Code flagged [N] payment patterns for review.
>
> [X]% kept. [Y]% broken. One commitment quietly disappeared between budgets.
>
> City Brain: public records in, cited scorecard out.
> Repo: [repo URL]
> Demo: [demo URL or attached video]
>
> #BuiltWithSavant #contest

### Thread replies (optional, only if every number is real)

1. `Why long context: the finding is between documents. A promise in a platform, money in one budget, silence in the next. Retrieval finds pages. It misses disappearances.`
2. `Why Snap: Savant reads once, slow and deep. Snap scores 256 typed questions per call with probabilities. Code does the money math.`
3. `Every quote is checked word for word against its source. A fabricated quote gets flagged by code, whatever the model said.`
4. `Red flags are patterns for human review, with benign explanations attached. Not accusations. Method and limits are in the repo.`

### Alt text for infographic

`Saskatoon Promise Tracker. [N] promises: [X]% kept, [Y]% broken, [Z]% open. $[amount] in payments traced, [N] red flags for review. Built with SubQ Savant and Snap.`

---

## 4. Entry checklist

### Build proof
- [ ] Real run completed, `report.json` / `report.md` / `infographic.html` generated from real Saskatoon data
- [ ] Corpus size recorded: documents, tokens in one Savant request, promises tracked, dollars traced
- [ ] Every promise and flag in the demo has at least one citation, spot checked by hand
- [ ] Percentages recomputed from rows, not typed in
- [ ] Rules that could not run are listed with reasons
- [ ] `python3 pipeline.py --selftest` passes on a clean checkout

### Public repo
- [ ] Repo is public, README above at root, Savant and Snap use explained
- [ ] No API key, token, or private data anywhere in history
- [ ] Data sources and retrieval dates listed, licences respected, quotes short and cited
- [ ] Demo artifact in repo or linked: infographic, sample report, video
- [ ] Run command in README works as written

### X post
- [ ] Paul approved exact post text, numbers, repo link, and demo
- [ ] Post tags @subquadratic, includes #BuiltWithSavant and #contest, repo link, and demo
- [ ] Infographic attached with alt text, captions 128 characters or less
- [ ] Post is public, link copied exactly

### Entry form
- [ ] Form at subq.ai/contextmax entry section submitted before Dec 15, 2026, 11:59 p.m. PT
- [ ] Form includes exact X post link and exact public repo link
- [ ] Category framing: Best Agent Workflow, with Document Intelligence and Most Viral as secondary
- [ ] Confirmation saved (screenshot or email), submission time noted in Regina time

### Safety and honesty
- [ ] No person accused of corruption, fraud, or wrongdoing anywhere in repo, report, video, or post
- [ ] Disclaimer present: flags are patterns for human review, not findings of wrongdoing
- [ ] Named individuals only as promise makers or voters from public records
- [ ] Known gaps stated: no cheque register found, closed meetings invisible, disclosure thresholds
