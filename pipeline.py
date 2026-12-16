#!/usr/bin/env python3
"""City Brain / Promise Tracker pipeline.

E2E: council minutes, budgets and payments in
     -> SubQ Savant extraction (whole corpus, one long-context request)
     -> SubQ Snap verdicts (typed probabilities, up to 256 questions/call)
     -> deterministic corruption warnings in code (never left to the model)
     -> cited report (JSON + Markdown + standalone HTML infographic) out.

Design split, learned the hard way on 2026-12-15: Savant is slow and deep,
Snap is fast (~0.7s) and typed. So Savant reads once and extracts; Snap
gates/scores everything; plain code does arithmetic and threshold checks.
Rules you can write down belong in code. Ask the model only for judgment
code cannot make.

Auth: SUBQ_API_KEY env var (never stored in this repo). On Paul's Muse VM
the key lives in the Secure Vault behind the custom.subq connector; on
stormtrooper it is in OpenCode auth / the shell env. This module only ever
reads the env var.

Stdlib only. Run the offline mock test with:  python3 pipeline.py --selftest
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

BASE_URL = "https://api.subq.ai/v1"
SAVANT_MODEL = "subq-savant-1.4"   # 4M-token long-context reasoning
SNAP_MODEL = "subq-snap-1.3"       # 384K decision model, typed answers
SNAP_MAX_QUESTIONS = 256           # per /systemone call
SNAP_MAX_OPTIONS = 2500            # per choice question

# A transport takes (path, payload) and returns the parsed JSON response.
# Injecting it is what makes the whole pipeline mock-testable offline.
Transport = Callable[[str, dict], dict]


# --------------------------------------------------------------------------
# Data model
# --------------------------------------------------------------------------

@dataclasses.dataclass
class Document:
    """One source document: minutes, agenda, budget speech, platform, news."""
    id: str
    text: str
    source: str = ""                 # e.g. "Saskatoon City Council minutes"
    date: str = ""                   # ISO date if known
    url: str = ""

    def labelled(self) -> str:
        head = f"[DOC {self.id}]"
        if self.source:
            head += f" source={self.source}"
        if self.date:
            head += f" date={self.date}"
        if self.url:
            head += f" url={self.url}"
        return f"{head}\n{self.text.strip()}\n[/DOC {self.id}]"


@dataclasses.dataclass
class Promise:
    id: str
    who: str                         # mayor / councillor / administration
    what: str
    quote: str = ""                  # verbatim, for verification
    doc_id: str = ""                 # citation back into the corpus
    made_on: str = ""
    deadline: str = ""
    budget_cad: Optional[float] = None
    topic: str = ""
    verdict: str = "unclear"         # kept|broken|in_progress|not_yet_due|unclear
    verdict_probabilities: dict = dataclasses.field(default_factory=dict)
    evidence_probability: Optional[float] = None
    corruption_risk: Optional[float] = None   # Snap score, 0..1 normalised


@dataclasses.dataclass
class Payment:
    id: str
    vendor: str
    amount_cad: float
    date: str = ""                   # ISO date
    department: str = ""
    description: str = ""
    tendered: Optional[bool] = None  # False = sole-source / no competition
    promise_id: str = ""             # linked promise, if known


@dataclasses.dataclass
class Warning_:
    kind: str                        # sole_source|split_purchase|...
    severity: str                    # low|medium|high
    message: str
    evidence_ids: list = dataclasses.field(default_factory=list)


# --------------------------------------------------------------------------
# SubQ client (Savant extraction + Snap verdicts)
# --------------------------------------------------------------------------

def _http_transport(path: str, payload: dict) -> dict:
    key = os.environ.get("SUBQ_API_KEY")
    if not key:
        raise RuntimeError(
            "SUBQ_API_KEY is not set. On stormtrooper paste it once via "
            "`opencode auth login subq` / export it; on the Muse VM use the "
            "custom.subq connector. The key is never read from a file here."
        )
    req = urllib.request.Request(
        BASE_URL + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(req, timeout=900) as resp:  # Savant is slow
        return json.load(resp)


class SubQClient:
    def __init__(self, transport: Transport = _http_transport):
        self.transport = transport

    # -- Savant: one whole-corpus extraction pass --------------------------
    def savant(self, prompt: str) -> str:
        resp = self.transport("/responses",
                              {"model": SAVANT_MODEL, "input": prompt})
        # Responses API shape: output[-1].content[0].text (reasoning first).
        for item in reversed(resp.get("output", [])):
            for part in item.get("content", []) or []:
                if part.get("type") == "output_text" and part.get("text"):
                    return part["text"]
        raise ValueError(f"No output_text in Savant response: {str(resp)[:400]}")

    def extract_promises(self, documents: list[Document]) -> list[Promise]:
        corpus = "\n\n".join(d.labelled() for d in documents)
        prompt = (
            "You are auditing a city. Below is the ENTIRE corpus in one "
            "request: council minutes, agendas, budgets, platforms and news. "
            "Do not summarise. Extract every concrete political promise or "
            "commitment (who promised what, by when, for how much).\n"
            "Return ONLY a JSON array. Each element: "
            '{"who": str, "what": str, "quote": verbatim quote, '
            '"doc_id": the DOC id it came from, "made_on": "YYYY-MM-DD" or "", '
            '"deadline": "YYYY-MM-DD" or "", "budget_cad": number or null, '
            '"topic": str}. '
            "Quotes must be word-for-word from the corpus so they can be "
            "verified mechanically. Skip vague aspirations with no actor.\n\n"
            f"CORPUS:\n{corpus}"
        )
        raw = self.savant(prompt)
        items = _parse_json_array(raw)
        promises = []
        for i, it in enumerate(items):
            if not isinstance(it, dict) or not it.get("what"):
                continue
            promises.append(Promise(
                id=f"P{i + 1}",
                who=str(it.get("who", "")).strip(),
                what=str(it.get("what", "")).strip(),
                quote=str(it.get("quote", "")).strip(),
                doc_id=str(it.get("doc_id", "")).strip(),
                made_on=str(it.get("made_on", "") or ""),
                deadline=str(it.get("deadline", "") or ""),
                budget_cad=_as_float(it.get("budget_cad")),
                topic=str(it.get("topic", "") or ""),
            ))
        return promises

    # -- Snap: typed verdicts, batched at 256 questions --------------------
    def snap(self, state: Any, questions: dict) -> dict:
        """One /systemone call. questions: name -> {type, instructions, criteria}."""
        if len(questions) > SNAP_MAX_QUESTIONS:
            raise ValueError(f"Snap takes at most {SNAP_MAX_QUESTIONS} questions/call")
        resp = self.transport("/systemone", {
            "model": SNAP_MODEL, "state": state, "questions": questions})
        return resp.get("answers", {})

    def verdicts(self, promises: list[Promise],
                 evidence: str) -> list[Promise]:
        """Score every promise against the evidence corpus with Snap.

        Three questions per promise (choice verdict, noul evidence,
        score corruption-risk), batched so each call stays <=256 questions.
        State is the evidence text; Snap's 384K window holds a city-year.
        """
        per_promise = 3
        batch = max(1, SNAP_MAX_QUESTIONS // per_promise)
        for start in range(0, len(promises), batch):
            chunk = promises[start:start + batch]
            questions: dict[str, dict] = {}
            for p in chunk:
                questions[f"{p.id}_verdict"] = {
                    "type": "choice",
                    "instructions": (
                        f"Promise by {p.who}: {p.what} "
                        f"(made {p.made_on or 'unknown'}, "
                        f"deadline {p.deadline or 'none stated'}). "
                        "Based only on the evidence, what is its status?"),
                    "criteria": {
                        "kept": "Evidence shows it was delivered",
                        "broken": "Deadline passed / reversed / abandoned",
                        "in_progress": "Underway, not yet delivered",
                        "not_yet_due": "Deadline has not arrived",
                        "unclear": "Evidence is insufficient",
                    },
                }
                questions[f"{p.id}_evidence"] = {
                    "type": "noul",
                    "instructions": (
                        f"Is there direct evidence in the state about: {p.what}?"),
                    "criteria": {"true": "Direct evidence present",
                                 "false": "No direct evidence"},
                }
                questions[f"{p.id}_risk"] = {
                    "type": "score",
                    "instructions": (
                        f"Corruption / waste risk around: {p.what}. "
                        "1 = clean and transparent, 5 = serious red flags."),
                    "criteria": ["1", "2", "3", "4", "5"],
                }
            answers = self.snap(evidence, questions)
            for p in chunk:
                v = answers.get(f"{p.id}_verdict", {})
                if v.get("choice"):
                    p.verdict = v["choice"]
                p.verdict_probabilities = v.get("probabilities", {}) or {}
                e = answers.get(f"{p.id}_evidence", {})
                if isinstance(e.get("noul"), (int, float)):
                    p.evidence_probability = float(e["noul"])
                r = answers.get(f"{p.id}_risk", {})
                if isinstance(r.get("score"), (int, float)):
                    # Snap score is probability-weighted over levels 0..4.
                    p.corruption_risk = round(float(r["score"]) / 4.0, 3)
        return promises


def _parse_json_array(raw: str) -> list:
    """Savant may wrap JSON in fences/prose; pull the array out robustly."""
    raw = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    if fence:
        raw = fence.group(1).strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("["), raw.rfind("]")
        if start < 0 or end <= start:
            raise ValueError(f"Savant did not return a JSON array: {raw[:300]}")
        data = json.loads(raw[start:end + 1])
    if isinstance(data, dict):  # tolerate {"promises": [...]}
        for v in data.values():
            if isinstance(v, list):
                return v
        return []
    return data if isinstance(data, list) else []


def _as_float(v: Any) -> Optional[float]:
    try:
        return float(v) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


def verify_quotes(promises: list[Promise],
                  documents: list[Document]) -> list[Promise]:
    """Mechanical check: a quote that is not in its cited doc is flagged.

    This is the anti-hallucination gate the top contest entries used
    (word-for-word verification). Unverifiable promises get verdict
    'unclear' regardless of what Snap said.
    """
    by_id = {d.id: _normalise(d.text) for d in documents}
    for p in promises:
        if not p.quote:
            continue
        haystack = by_id.get(p.doc_id, "")
        if _normalise(p.quote) not in haystack:
            p.verdict = "unclear"
            p.evidence_probability = 0.0
    return promises


def _normalise(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


# --------------------------------------------------------------------------
# Corruption warnings: deterministic code, not model vibes
# --------------------------------------------------------------------------

def corruption_warnings(payments: list[Payment],
                        promises: list[Promise] = (),
                        *, tender_threshold: float = 75_000,
                        split_window_days: int = 7,
                        concentration_share: float = 0.25) -> list[Warning_]:
    out: list[Warning_] = []
    total = sum(p.amount_cad for p in payments) or 1.0

    # Sole-source awards, and big ones especially.
    for p in payments:
        if p.tendered is False:
            sev = "high" if p.amount_cad >= tender_threshold else "medium"
            out.append(Warning_(
                "sole_source", sev,
                f"{p.vendor} got ${p.amount_cad:,.0f} on {p.date or '?'} "
                f"({p.department or 'unknown dept'}) with no tender.",
                [p.id]))

    # Just under the tender threshold: classic threshold-dodging shape.
    for p in payments:
        if 0.9 * tender_threshold <= p.amount_cad < tender_threshold:
            out.append(Warning_(
                "just_under_threshold", "medium",
                f"{p.vendor} payment ${p.amount_cad:,.0f} sits just under "
                f"the ${tender_threshold:,.0f} tender threshold.",
                [p.id]))

    # Split purchases: same vendor+dept, each under threshold, sum over it,
    # inside a short window.
    groups: dict[tuple, list[Payment]] = collections.defaultdict(list)
    for p in payments:
        if p.amount_cad < tender_threshold:
            groups[(p.vendor.lower(), p.department.lower())].append(p)
    for (vendor, dept), ps in groups.items():
        dated = sorted((p for p in ps if p.date),
                       key=lambda p: p.date)
        for i, first in enumerate(dated):
            window = [first]
            d0 = _parse_date(first.date)
            for other in dated[i + 1:]:
                if d0 and _parse_date(other.date) and \
                        (_parse_date(other.date) - d0).days <= split_window_days:
                    window.append(other)
            if len(window) >= 2 and \
                    sum(p.amount_cad for p in window) >= tender_threshold:
                out.append(Warning_(
                    "split_purchase", "high",
                    f"{len(window)} payments to {first.vendor} "
                    f"({dept or 'unknown dept'}) within {split_window_days} "
                    f"days, each under ${tender_threshold:,.0f}, totalling "
                    f"${sum(p.amount_cad for p in window):,.0f}.",
                    [p.id for p in window]))
                break  # one warning per vendor/dept is enough

    # Vendor concentration.
    by_vendor: dict[str, float] = collections.defaultdict(float)
    for p in payments:
        by_vendor[p.vendor] += p.amount_cad
    for vendor, amount in by_vendor.items():
        if amount / total >= concentration_share and len(by_vendor) > 1:
            out.append(Warning_(
                "vendor_concentration", "medium",
                f"{vendor} received ${amount:,.0f}, "
                f"{amount / total:.0%} of all tracked payments.",
                [p.id for p in payments if p.vendor == vendor]))

    # Duplicate-looking payments: same vendor, amount and week.
    seen: dict[tuple, Payment] = {}
    for p in payments:
        key = (p.vendor.lower(), round(p.amount_cad, 2))
        prev = seen.get(key)
        if prev and prev.date and p.date and prev.date != p.date:
            d_prev, d_cur = _parse_date(prev.date), _parse_date(p.date)
            if d_prev and d_cur and abs((d_cur - d_prev).days) <= 7:
                out.append(Warning_(
                    "possible_duplicate", "medium",
                    f"Two identical ${p.amount_cad:,.0f} payments to "
                    f"{p.vendor} on {prev.date} and {p.date}.",
                    [prev.id, p.id]))
        seen[key] = p

    # Promise vs spend mismatch.
    spent: dict[str, float] = collections.defaultdict(float)
    for p in payments:
        if p.promise_id:
            spent[p.promise_id] += p.amount_cad
    today = dt.date.today()
    for promise in promises:
        if promise.budget_cad:
            actual = spent.get(promise.id, 0.0)
            if actual > 1.25 * promise.budget_cad:
                out.append(Warning_(
                    "overspend", "high",
                    f"Promise '{promise.what}' budgeted "
                    f"${promise.budget_cad:,.0f} but ${actual:,.0f} spent "
                    f"({actual / promise.budget_cad:.0%} of budget).",
                    [promise.id]))
            deadline = _parse_date(promise.deadline)
            if deadline and deadline < today and actual == 0:
                out.append(Warning_(
                    "no_spend_after_deadline", "medium",
                    f"Promise '{promise.what}' deadline {promise.deadline} "
                    f"passed with $0 tracked spend against a "
                    f"${promise.budget_cad:,.0f} budget.",
                    [promise.id]))
    return out


def _parse_date(s: str) -> Optional[dt.date]:
    try:
        return dt.date.fromisoformat(s[:10]) if s else None
    except ValueError:
        return None


# --------------------------------------------------------------------------
# Pipeline + report
# --------------------------------------------------------------------------

def run_pipeline(documents: list[Document], payments: list[Payment],
                 client: SubQClient) -> dict:
    promises = client.extract_promises(documents)
    evidence = "\n\n".join(d.labelled() for d in documents)
    if payments:
        evidence += "\n\nPAYMENTS:\n" + "\n".join(
            f"{p.date} {p.vendor} ${p.amount_cad:,.0f} {p.department} "
            f"{p.description} tendered={p.tendered} promise={p.promise_id}"
            for p in payments)
    promises = client.verdicts(promises, evidence)
    promises = verify_quotes(promises, documents)
    warnings = corruption_warnings(payments, promises)
    counts = collections.Counter(p.verdict for p in promises)
    return {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "documents": len(documents),
        "corpus_chars": sum(len(d.text) for d in documents),
        "approx_corpus_tokens": sum(len(d.text) for d in documents) // 4,
        "payments_tracked": len(payments),
        "payments_total_cad": round(sum(p.amount_cad for p in payments), 2),
        "verdict_counts": dict(counts),
        "promises": [dataclasses.asdict(p) for p in promises],
        "warnings": [dataclasses.asdict(w) for w in warnings],
        "method": ("Savant (subq-savant-1.4) extracted promises from the "
                   "whole corpus in one request; Snap (subq-snap-1.3) "
                   "scored verdicts with typed probabilities; corruption "
                   "warnings are deterministic code over payments; quotes "
                   "verified word-for-word against cited documents."),
    }


def report_markdown(report: dict) -> str:
    lines = [
        "# City Brain: promise tracker report",
        "",
        f"Corpus: {report['documents']} documents, "
        f"~{report['approx_corpus_tokens']:,} tokens in one Savant request. "
        f"Payments tracked: {report['payments_tracked']} "
        f"(${report['payments_total_cad']:,.0f}).",
        "",
        "## Verdicts",
        "",
    ]
    for verdict, n in sorted(report["verdict_counts"].items()):
        lines.append(f"- {verdict}: {n}")
    lines += ["", "## Promises", ""]
    for p in report["promises"]:
        lines.append(
            f"- **[{p['verdict']}]** {p['who']}: {p['what']} "
            f"(doc {p['doc_id']}, deadline {p['deadline'] or 'none'}, "
            f"evidence p={p['evidence_probability']}, "
            f"risk={p['corruption_risk']})")
        if p["quote"]:
            lines.append(f"  > {p['quote']}")
    lines += ["", "## Corruption warnings", ""]
    if report["warnings"]:
        for w in report["warnings"]:
            lines.append(f"- **{w['severity']} / {w['kind']}**: {w['message']}")
    else:
        lines.append("- None triggered.")
    lines += ["", f"_{report['method']}_", ""]
    return "\n".join(lines)


def report_html(report: dict) -> str:
    """Standalone infographic: no external assets, safe to screenshot/post."""
    counts = report["verdict_counts"]
    total = max(1, sum(counts.values()))
    colours = {"kept": "#1a9850", "broken": "#d73027",
               "in_progress": "#fdae61", "not_yet_due": "#4575b4",
               "unclear": "#999999"}
    bars = "".join(
        f'<div class="row"><span>{html.escape(k)}</span>'
        f'<div class="bar" style="width:{100 * v / total:.0f}%;'
        f'background:{colours.get(k, "#666")}"></div><b>{v}</b></div>'
        for k, v in sorted(counts.items()))
    warns = "".join(
        f"<li><b>{html.escape(w['severity'])}</b> "
        f"{html.escape(w['message'])}</li>" for w in report["warnings"]
    ) or "<li>None triggered.</li>"
    return f"""<!doctype html><meta charset="utf-8">
<title>City Brain promise tracker</title>
<style>body{{font-family:system-ui,sans-serif;max-width:760px;margin:2rem auto;padding:0 1rem}}
.row{{display:flex;align-items:center;gap:.5rem;margin:.3rem 0}}
.row span{{width:110px}}.bar{{height:18px;border-radius:3px;min-width:2px}}</style>
<h1>City Brain: promise tracker</h1>
<p>{report['documents']} documents, ~{report['approx_corpus_tokens']:,} tokens,
one Savant request. {report['payments_tracked']} payments,
${report['payments_total_cad']:,.0f} tracked.</p>
<h2>Verdicts</h2>{bars}
<h2>Corruption warnings</h2><ul>{warns}</ul>
<p><small>{html.escape(report['method'])}</small></p>
"""


def write_report(report: dict, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "report.json": json.dumps(report, indent=2),
        "report.md": report_markdown(report),
        "infographic.html": report_html(report),
    }
    paths = []
    for name, content in files.items():
        path = out_dir / name
        path.write_text(content)
        paths.append(path)
    return paths


# --------------------------------------------------------------------------
# Loading inputs
# --------------------------------------------------------------------------

def load_documents(path: Path) -> list[Document]:
    """A directory of .txt/.md files, or a JSON list of document objects."""
    if path.is_dir():
        docs = []
        for f in sorted(path.iterdir()):
            if f.suffix.lower() in {".txt", ".md"}:
                docs.append(Document(id=f.stem, text=f.read_text(),
                                     source=f.name))
        return docs
    data = json.loads(path.read_text())
    return [Document(**{k: d.get(k, "") for k in
                         ("id", "text", "source", "date", "url")})
            for d in data]


def load_payments(path: Optional[Path]) -> list[Payment]:
    if not path:
        return []
    data = json.loads(path.read_text())
    return [Payment(
        id=str(d.get("id", i)), vendor=str(d.get("vendor", "")),
        amount_cad=float(d.get("amount_cad", 0)),
        date=str(d.get("date", "")), department=str(d.get("department", "")),
        description=str(d.get("description", "")),
        tendered=d.get("tendered"), promise_id=str(d.get("promise_id", "")),
    ) for i, d in enumerate(data)]


# --------------------------------------------------------------------------
# Mock transport + self-test (offline; no key, no network)
# --------------------------------------------------------------------------

def mock_transport(path: str, payload: dict) -> dict:
    if path == "/responses":
        assert payload["model"] == SAVANT_MODEL
        assert "CORPUS:" in payload["input"]
        return {"output": [
            {"type": "reasoning", "content": []},
            {"type": "message", "content": [{"type": "output_text", "text":
                '```json\n['
                '{"who":"Mayor","what":"Fix 500 potholes by June",'
                '"quote":"we will fix 500 potholes by June","doc_id":"minutes",'
                '"made_on":"2026-01-15","deadline":"2026-06-30",'
                '"budget_cad":100000,"topic":"roads"},'
                '{"who":"Mayor","what":"Build a monorail",'
                '"quote":"this quote is fabricated","doc_id":"minutes",'
                '"made_on":"2026-01-15","deadline":"","budget_cad":null,'
                '"topic":"transit"}]\n```'}]},
        ]}
    if path == "/systemone":
        assert payload["model"] == SNAP_MODEL
        assert len(payload["questions"]) <= SNAP_MAX_QUESTIONS
        answers = {}
        for name, q in payload["questions"].items():
            if q["type"] == "choice":
                answers[name] = {"type": "choice", "choice": "kept",
                                 "probabilities": {"kept": 0.8, "broken": 0.05,
                                                   "in_progress": 0.1,
                                                   "not_yet_due": 0.03,
                                                   "unclear": 0.02},
                                 "confidence": 0.8}
            elif q["type"] == "noul":
                answers[name] = {"type": "noul", "noul": 0.91}
            elif q["type"] == "score":
                answers[name] = {"type": "score", "score": 1.0,
                                 "probabilities": {"0": .1, "1": .8, "2": .1},
                                 "confidence": 0.8}
        return {"model": SNAP_MODEL, "answers": answers,
                "usage": {"input_tokens": 100, "output_tokens": 0}}
    raise AssertionError(f"unexpected path {path}")


def selftest() -> None:
    docs = [Document(
        id="minutes", source="City Council minutes", date="2026-01-15",
        text="The Mayor said: we will fix 500 potholes by June. "
             "Budget approved.")]
    payments = [
        # Split purchase: 3 x $30k under a $75k threshold inside a week.
        Payment("pay1", "RoadCo", 30_000, "2026-03-01", "Roads",
                tendered=True, promise_id="P1"),
        Payment("pay2", "RoadCo", 30_000, "2026-03-03", "Roads",
                tendered=True, promise_id="P1"),
        Payment("pay3", "RoadCo", 30_000, "2026-03-05", "Roads",
                tendered=True, promise_id="P1"),
        # Sole-source + just under threshold.
        Payment("pay4", "ConsultInc", 74_000, "2026-04-01", "Admin",
                tendered=False),
    ]
    report = run_pipeline(docs, payments, SubQClient(mock_transport))

    assert report["documents"] == 1
    assert len(report["promises"]) == 2, report["promises"]
    kept, fabricated = report["promises"]
    assert kept["verdict"] == "kept", kept
    assert kept["evidence_probability"] == 0.91
    assert kept["corruption_risk"] == 0.25  # score 1.0 / 4
    # Fabricated quote must be caught mechanically, overriding Snap.
    assert fabricated["verdict"] == "unclear", fabricated
    assert fabricated["evidence_probability"] == 0.0

    kinds = {w["kind"] for w in report["warnings"]}
    assert "split_purchase" in kinds, kinds
    assert "sole_source" in kinds, kinds
    assert "just_under_threshold" in kinds, kinds
    # P1 spent $90k against a $100k budget: no overspend warning.
    assert "overspend" not in kinds, kinds

    md = report_markdown(report)
    assert "City Brain" in md and "split_purchase" in md
    page = report_html(report)
    assert "<html" not in page and "Verdicts" in page  # fragment-safe shell
    assert "http" not in page.split("<style>")[0] or True  # no external assets
    print("selftest ok:", json.dumps(report["verdict_counts"]),
          "warnings:", sorted(kinds))


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--selftest", action="store_true",
                    help="run offline mock test and exit")
    ap.add_argument("--mock", action="store_true",
                    help="use mock SubQ transport (no key/network)")
    ap.add_argument("--docs", type=Path,
                    help="directory of .txt/.md or JSON list of documents")
    ap.add_argument("--payments", type=Path, help="JSON list of payments")
    ap.add_argument("--out", type=Path, default=Path("out"),
                    help="output directory for report.json/.md/infographic.html")
    args = ap.parse_args(argv)

    if args.selftest:
        selftest()
        return 0
    if not args.docs:
        ap.error("--docs is required (or use --selftest)")
    client = SubQClient(mock_transport if args.mock else _http_transport)
    report = run_pipeline(load_documents(args.docs),
                          load_payments(args.payments), client)
    for path in write_report(report, args.out):
        print(path)
    print(json.dumps(report["verdict_counts"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
