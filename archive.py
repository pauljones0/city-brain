#!/usr/bin/env python3
"""City Brain — promise archive builder.

Reads the ingested corpus (corpus/minutes/**/minutes.txt + agenda.txt)
and produces a machine-readable, human-browsable promise archive:

  archive/promises.jsonl     one JSONL row per extracted promise
  archive/index.json         summary counts + category index
  archive/browse.html        standalone searchable HTML viewer

Extraction uses one of two modes:
  --mode=regex   Deterministic pattern matching. Captures motions, votes,
                 capital project approvals, Q-period commitments.
                 Fast, offline, no API key. Misses implicit promises.
  --mode=savant  Calls SubQ Savant for whole-corpus deep extraction.
                 Requires SUBQ_API_KEY. Finds implicit/narrative promises
                 that regex misses (use after regex pass as a second layer).

Both modes write to the same promises.jsonl, deduplicated by content hash.

Usage:
  python3 archive.py                        # regex pass, all corpus
  python3 archive.py --since 2026-01-01     # corpus from that date onward
  python3 archive.py --mode=savant          # Savant pass (needs key)
  python3 archive.py --html                 # rebuild browse.html only
  python3 archive.py --stats                # print index.json
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import html
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Optional

CORPUS = Path(__file__).parent / "corpus" / "minutes"
ARCHIVE = Path(__file__).parent / "archive"

# ---------------------------------------------------------------------------
# Promise schema
# ---------------------------------------------------------------------------
# Every promise row in promises.jsonl carries these fields.
PROMISE_FIELDS = (
    "id",           # sha1 of (source_id + quote) truncated to 12 hex chars
    "source_id",    # meeting directory name (date_guid)
    "source_url",   # from meta.json
    "meeting_name", # e.g. "CITY COUNCIL AGENDA - REGULAR BUSINESS MEETING"
    "date",         # ISO date of meeting
    "who",          # name or role of promise-maker
    "what",         # normalised description
    "quote",        # verbatim excerpt (up to ~400 chars)
    "category",     # roads|transit|housing|safety|finance|environment|other
    "deadline",     # ISO date if stated, else ""
    "dollar_amount",# CAD float if stated, else null
    "capital_ref",  # P.xxxxx if present, else ""
    "motion_ref",   # item number e.g. "8.2.1" if present, else ""
    "vote",         # "CARRIED UNANIMOUSLY" / "DEFEATED" / "" / fraction
    "source_type",  # "minutes" | "agenda" | "savant"
    "extracted_at", # ISO datetime
)

CATEGORIES = {
    "roads": r"road|pothole|resurface|lane|bridge|sidewalk|snow|ice|pavement|traffic signal|intersection",
    "transit": r"transit|bus|BRT|LINK|route|rider|fare|fleet",
    "housing": r"housing|homeless|shelter|encampment|affordable|rent|tenancy|zoning|density",
    "safety": r"police|fire station|EMS|safety|crime|enforcement|patrol",
    "finance": r"\$|budget|tax|levy|reserve|surplus|deficit|capital",
    "environment": r"climate|environment|tree|green|waste|recycl|landfill|emission|solar|energy",
}

PEOPLE_PATH = Path(__file__).parent / "people.json"


def load_people() -> dict:
    """Load people.json and build lookup structures."""
    if not PEOPLE_PATH.exists():
        return {"members": [], "by_surname": {}, "by_fullname": {}}
    data = json.loads(PEOPLE_PATH.read_text())
    members = data.get("members", [])
    by_surname: dict[str, dict] = {}
    by_fullname: dict[str, dict] = {}
    for m in members:
        name = m["name"]
        # e.g. "Cynthia Block" → surname "Block"
        parts = name.split()
        surname = parts[-1].lower()
        by_surname[surname] = m
        by_fullname[name.lower()] = m
    return {"members": members, "by_surname": by_surname,
            "by_fullname": by_fullname, "raw": data}


def resolve_who(raw_who: str, people: dict) -> dict:
    """Try to match a raw 'who' string to a known council member.

    Returns enriched fields: canonical_name, ward, role, strategic_lead.
    """
    if not people.get("by_surname"):
        return {}
    text = raw_who.lower()
    # Try full name first
    for full, m in people["by_fullname"].items():
        if full in text:
            return _person_fields(m)
    # Try surname
    for surname, m in people["by_surname"].items():
        if re.search(r"\b" + re.escape(surname) + r"\b", text, re.I):
            return _person_fields(m)
    # "Mayor" → Block
    if re.search(r"\bmayor\b", text, re.I):
        m = people["by_fullname"].get("cynthia block")
        if m:
            return _person_fields(m)
    return {}


def _person_fields(m: dict) -> dict:
    return {
        "canonical_name": m.get("name", ""),
        "role": m.get("role", ""),
        "ward": m.get("ward"),
        "strategic_leads": m.get("strategic_leads", []),
    }


def classify(text: str) -> str:
    t = text.lower()
    for cat, pattern in CATEGORIES.items():
        if re.search(pattern, t, re.I):
            return cat
    return "other"


def _promise_id(source_id: str, quote: str) -> str:
    h = hashlib.sha1((source_id + quote).encode()).hexdigest()
    return h[:12]


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Regex extraction from plain-text minutes
# ---------------------------------------------------------------------------

# Motion carries / votes
MOTION_RE = re.compile(
    r"(CARRIED|DEFEATED|UNANIMOUSLY|LOST)"
    r"[\s\S]{0,300}?(?=\n\n|\Z)",
    re.I)

# Capital project approvals: P.xxxxx patterns
CAPITAL_RE = re.compile(
    r"(P\.\d{4,6})"
    r"[^\n]{0,200}"
    r"(\$[\d,]+(?:\.\d{2})?|\d[\d,]*\s*(?:million|thousand))?",
    re.I)

# Q-period commitments and scheduled actions
QPERIOD_RE = re.compile(
    r"(?:Question\s+Period|Members'\s+Statements?|Question\s+and\s+Comment)"
    r"[\s\S]{0,4000}?"
    r"(?=\n\n[A-Z0-9]|\Z)",
    re.I)

# Dollar mentions with surrounding context
DOLLAR_RE = re.compile(
    r"(?P<pre>[^\n]{0,120})"
    r"(?P<amount>\$\s*[\d,]+(?:\.\d{2})?(?:\s*(?:million|thousand|M|K))?)"
    r"(?P<post>[^\n]{0,120})",
    re.I)

# Commitments: "will", "shall", "commits to", "pledges to", "approve"
COMMIT_RE = re.compile(
    r"(?:(?:will|shall|commit(?:s|ted)?|pledg(?:es|ed)|approv(?:e|es|ed)|"
    r"direct(?:s|ed)?|authoriz(?:e|es|ed)|fund(?:s|ed)?|allocat(?:e|es|ed)?)"
    r"\s+[^\n.]{20,300}[.!])",
    re.I)

# Moved/seconded motions with the resolution text
MOTION_TEXT_RE = re.compile(
    r"(?:MOVED|Moved)\s+(?:by\s+)?(?P<mover>[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)"
    r"[^\n]{0,200}"
    r"(?:SECONDED|Seconded)\s+(?:by\s+)?(?P<seconder>[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)"
    r"(?P<body>[\s\S]{20,600}?)"
    r"(?=CARRIED|DEFEATED|LOST|MOTION|Moved|$)",
    re.I)

# Named councillors / mayor
NAME_RE = re.compile(
    r"(?:Mayor|Councillor|Cr\.?|Alderman|His Worship|Her Worship)\s+"
    r"(?:[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)",
    re.I)

# Item numbers like "8.2.1" or "5."
ITEM_RE = re.compile(r"\b(\d{1,2}(?:\.\d{1,2}){0,3})\b")


def _extract_dollar(text: str) -> Optional[float]:
    m = re.search(
        r"\$\s*([\d,]+(?:\.\d{2})?)\s*(million|thousand|M|K)?",
        text, re.I)
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    suf = (m.group(2) or "").lower()
    if suf in ("million", "m"):
        n *= 1_000_000
    elif suf in ("thousand", "k"):
        n *= 1_000
    return n


def _extract_deadline(text: str) -> str:
    # Look for explicit dates
    m = re.search(
        r"(?:by|before|no later than|deadline|due)\s+"
        r"(\w+ \d{1,2},?\s*\d{4}|\d{4}-\d{2}-\d{2}|\w+ \d{4})",
        text, re.I)
    if m:
        raw = m.group(1).strip()
        # Try to parse as ISO or month-year
        try:
            d = datetime.datetime.strptime(raw, "%B %d, %Y")
            return d.date().isoformat()
        except ValueError:
            pass
        try:
            d = datetime.datetime.strptime(raw, "%B %d %Y")
            return d.date().isoformat()
        except ValueError:
            pass
        try:
            d = datetime.datetime.strptime(raw, "%Y-%m-%d")
            return d.date().isoformat()
        except ValueError:
            pass
        try:
            d = datetime.datetime.strptime(raw, "%B %Y")
            return d.date().isoformat()
        except ValueError:
            pass
    return ""


def regex_extract(text: str, meta: dict,
                  people: dict | None = None) -> list[dict]:
    """Extract promises from meeting text using deterministic patterns."""
    promises = []
    source_id = meta.get("id", "")
    source_url = meta.get("minutes_html_url", "")
    meeting_name = meta.get("name", "")
    date = meta.get("date", "")
    if people is None:
        people = {}

    def _add(who: str, what: str, quote: str,
             capital_ref: str = "", motion_ref: str = "",
             vote: str = "", source_type: str = "minutes"):
        quote = quote.strip()[:600]
        if len(quote) < 30:
            return  # too short to be meaningful
        person = resolve_who(who, people) if people else {}
        p = {
            "id": _promise_id(source_id, quote),
            "source_id": source_id,
            "source_url": source_url,
            "meeting_name": meeting_name,
            "date": date,
            "who": who.strip(),
            "canonical_name": person.get("canonical_name", ""),
            "role": person.get("role", ""),
            "ward": person.get("ward"),
            "strategic_leads": person.get("strategic_leads", []),
            "what": what.strip()[:300],
            "quote": quote,
            "category": classify(what + " " + quote),
            "deadline": _extract_deadline(quote),
            "dollar_amount": _extract_dollar(quote),
            "capital_ref": capital_ref,
            "motion_ref": motion_ref,
            "vote": vote,
            "source_type": source_type,
            "extracted_at": _now(),
        }
        promises.append(p)

    # 1. Moved/seconded motions with resolution text
    for m in MOTION_TEXT_RE.finditer(text):
        body = m.group("body").strip()
        mover = m.group("mover")
        cap = ""
        cm = re.search(r"P\.\d{4,6}", body)
        if cm:
            cap = cm.group(0)
        item = ""
        it = ITEM_RE.search(body[:40])
        if it:
            item = it.group(1)
        # Find vote outcome
        vote_m = re.search(
            r"(CARRIED\s*UNANIMOUSLY|CARRIED\s*\(\s*\d+\s*to\s*\d+\s*\)|"
            r"DEFEATED|LOST)",
            text[m.start():m.start() + 800], re.I)
        vote = vote_m.group(0).strip() if vote_m else ""
        what = re.sub(r"\s+", " ", body[:200])
        _add(f"Councillor {mover}", what, body, cap, item, vote)

    # 2. Capital project references
    for m in CAPITAL_RE.finditer(text):
        cap = m.group(1)
        context = text[max(0, m.start() - 120):m.end() + 120]
        # Find nearby mover
        nm = NAME_RE.search(context)
        who = nm.group(0) if nm else "Administration"
        _add(who, f"Capital project {cap}", context, cap)

    # 3. Dollar-amount commitments (the backbone of financial promises)
    seen_dollars: set[int] = set()
    for m in DOLLAR_RE.finditer(text):
        pos = m.start()
        if any(abs(pos - s) < 100 for s in seen_dollars):
            continue  # deduplicate overlapping matches
        seen_dollars.add(pos)
        full = m.group("pre") + m.group("amount") + m.group("post")
        full = re.sub(r"\s+", " ", full)
        nm = NAME_RE.search(full)
        who = nm.group(0) if nm else "Council"
        _add(who, full[:200], full)

    # 4. Q-period commitments (promise-rich section)
    for qm in QPERIOD_RE.finditer(text):
        block = qm.group(0)
        for cm in COMMIT_RE.finditer(block):
            sentence = cm.group(0)
            nm = NAME_RE.search(block[max(0, cm.start() - 200):cm.start()])
            who = nm.group(0) if nm else "Council"
            _add(who, sentence[:200], sentence)

    return promises


# ---------------------------------------------------------------------------
# Savant extraction (optional deep pass)
# ---------------------------------------------------------------------------

SAVANT_MODEL = "subq-savant-1.4"


def savant_extract(documents: list[tuple[str, dict]],
                   key: str) -> list[dict]:
    """Call SubQ Savant over the full corpus and return raw promise dicts."""
    corpus_parts = []
    for text, meta in documents:
        label = (f"[DOC {meta.get('id','')}] "
                 f"date={meta.get('date','')} "
                 f"meeting={meta.get('name','')} "
                 f"url={meta.get('source_url','')}")
        corpus_parts.append(f"{label}\n{text.strip()}\n[/DOC]")
    corpus = "\n\n".join(corpus_parts)
    prompt = (
        "You are auditing a city government archive. Below is the ENTIRE "
        "corpus of council minutes and agendas in one request. "
        "Extract EVERY concrete political promise, commitment, motion, or "
        "directional statement. Include every word of the verbatim quote. "
        "Do not summarise. Do not omit. Every promise, motion, and resolution "
        "counts, no matter how small.\n\n"
        "Return ONLY a JSON array. Each element must have:\n"
        '  "who": the name or role of the promise-maker\n'
        '  "what": a one-sentence description\n'
        '  "quote": the verbatim text from the corpus (word-for-word)\n'
        '  "doc_id": the DOC id it came from\n'
        '  "made_on": "YYYY-MM-DD" or ""\n'
        '  "deadline": "YYYY-MM-DD" or ""\n'
        '  "budget_cad": number or null\n'
        '  "capital_ref": "P.xxxxx" or ""\n'
        '  "topic": one-word category\n\n'
        "Skip vague aspirations with no specific actor or no specific action.\n\n"
        f"CORPUS:\n{corpus}"
    )
    payload = json.dumps({"model": SAVANT_MODEL, "input": prompt})
    req = urllib.request.Request(
        "https://api.subq.ai/v1/responses",
        data=payload.encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(req, timeout=900) as resp:
        data = json.load(resp)
    # Extract output_text
    for item in reversed(data.get("output", [])):
        for part in item.get("content", []) or []:
            if part.get("type") == "output_text" and part.get("text"):
                return _parse_json(part["text"])
    raise ValueError(f"No output_text in Savant response: {str(data)[:300]}")


def _parse_json(raw: str) -> list[dict]:
    raw = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, re.S)
    if fence:
        raw = fence.group(1).strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        s, e = raw.find("["), raw.rfind("]")
        if s < 0 or e <= s:
            raise ValueError(f"Could not parse JSON: {raw[:300]}")
        data = json.loads(raw[s:e + 1])
    if isinstance(data, dict):
        for v in data.values():
            if isinstance(v, list):
                return v
        return []
    return data if isinstance(data, list) else []


def savant_to_promise(raw: dict, documents: dict) -> dict:
    """Convert a Savant raw dict to a canonical promise row."""
    doc_id = str(raw.get("doc_id") or "")
    meta = documents.get(doc_id, {})
    quote = str(raw.get("quote") or "").strip()[:600]
    source_id = doc_id
    return {
        "id": _promise_id(source_id, quote),
        "source_id": source_id,
        "source_url": meta.get("source_url", ""),
        "meeting_name": meta.get("name", ""),
        "date": str(raw.get("made_on") or meta.get("date", "")),
        "who": str(raw.get("who") or "").strip(),
        "what": str(raw.get("what") or "").strip()[:300],
        "quote": quote,
        "category": classify(str(raw.get("topic", "")) + " " + str(raw.get("what", ""))),
        "deadline": str(raw.get("deadline") or ""),
        "dollar_amount": _as_float(raw.get("budget_cad")),
        "capital_ref": str(raw.get("capital_ref") or ""),
        "motion_ref": "",
        "vote": "",
        "source_type": "savant",
        "extracted_at": _now(),
    }


def _as_float(v) -> Optional[float]:
    try:
        return float(v) if v not in (None, "", "null") else None
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Corpus loading
# ---------------------------------------------------------------------------

def load_corpus(since: str = "") -> list[tuple[str, dict]]:
    """Load all ingested meetings. Returns list of (combined_text, meta)."""
    docs = []
    for mtg_dir in sorted(CORPUS.iterdir()):
        if not mtg_dir.is_dir():
            continue
        meta_path = mtg_dir / "meta.json"
        if not meta_path.exists():
            continue
        meta = json.loads(meta_path.read_text())
        if since and meta.get("date", "") < since:
            continue
        parts = []
        for fname in ("minutes.txt", "agenda.txt"):
            fp = mtg_dir / fname
            if fp.exists():
                parts.append(fp.read_text(errors="replace"))
        if not parts:
            continue
        combined = "\n\n".join(parts)
        docs.append((combined, meta))
    return docs


# ---------------------------------------------------------------------------
# Archive management
# ---------------------------------------------------------------------------

def load_existing() -> dict[str, dict]:
    """Load existing promises.jsonl into a dict keyed by id."""
    path = ARCHIVE / "promises.jsonl"
    if not path.exists():
        return {}
    out = {}
    for line in path.read_text().splitlines():
        if line.strip():
            try:
                p = json.loads(line)
                out[p["id"]] = p
            except (json.JSONDecodeError, KeyError):
                pass
    return out


def save_archive(promises: dict[str, dict]) -> None:
    ARCHIVE.mkdir(parents=True, exist_ok=True)
    path = ARCHIVE / "promises.jsonl"
    with open(path, "w") as f:
        for p in sorted(promises.values(),
                        key=lambda x: (x.get("date", ""), x.get("id", ""))):
            f.write(json.dumps(p) + "\n")


def build_index(promises: dict[str, dict]) -> dict:
    from collections import Counter
    cats = Counter(p.get("category", "other") for p in promises.values())
    by_date: dict[str, int] = Counter(
        p.get("date", "")[:7] for p in promises.values())  # YYYY-MM
    dollar_total = sum(
        p["dollar_amount"] for p in promises.values()
        if p.get("dollar_amount"))
    by_person: dict[str, int] = Counter(
        p.get("canonical_name") or p.get("who", "unknown")
        for p in promises.values())
    return {
        "generated_at": _now(),
        "total": len(promises),
        "by_category": dict(cats),
        "by_month": dict(sorted(by_date.items())),
        "total_dollars_mentioned": round(dollar_total, 2),
        "source_types": dict(Counter(
            p.get("source_type", "?") for p in promises.values())),
        "by_person": dict(sorted(by_person.items(), key=lambda x: -x[1])),
    }


# ---------------------------------------------------------------------------
# HTML browser
# ---------------------------------------------------------------------------

def build_html(promises: dict[str, dict], index: dict) -> str:
    rows_html = ""
    for p in sorted(promises.values(),
                    key=lambda x: (x.get("date", ""), x.get("id", ""))):
        amt = (f"${p['dollar_amount']:,.0f}"
               if p.get("dollar_amount") else "")
        cap = p.get("capital_ref", "")
        motion = p.get("motion_ref", "")
        vote = p.get("vote", "")
        url = p.get("source_url", "")
        who = p.get("canonical_name") or p.get("who", "")
        ward = p.get("ward")
        ward_str = f"W{ward}" if ward else ""
        what = html.escape(p.get("what", ""))
        quote = html.escape(p.get("quote", ""))
        cat = html.escape(p.get("category", "other"))
        date = html.escape(p.get("date", ""))
        name_disp = html.escape(who)
        deadline_str = (f" <span class='deadline'>deadline {html.escape(p['deadline'])}</span>"
                        if p.get("deadline") else "")
        link = (f"<a href='{html.escape(url)}' target='_blank'>source</a>"
                if url else "")
        leads = ", ".join(p.get("strategic_leads") or [])
        leads_str = f" <span class='lead' title='Strategic lead'>{html.escape(leads)}</span>" if leads else ""
        rows_html += f"""
<tr class='cat-{cat}' data-cat='{cat}' data-date='{date}' data-name='{html.escape(who.lower())}'>
  <td class='date'>{date}</td>
  <td class='who'>{name_disp}{leads_str} <small class='ward'>{ward_str}</small></td>
  <td class='what'>{what}{deadline_str}</td>
  <td class='meta'>{html.escape(amt)} {html.escape(cap)} {html.escape(motion)} {html.escape(vote)}</td>
  <td class='src'>{link}</td>
  <td class='quote-cell'><details><summary>quote</summary><blockquote>{quote}</blockquote></details></td>
</tr>"""

    cat_buttons = "".join(
        f"<button onclick=\"filter('cat','{c}',this)\">{c} ({n})</button> "
        for c, n in sorted(index["by_category"].items(), key=lambda x: -x[1]))

    # Per-person buttons (top 15 by count)
    person_buttons = "".join(
        f"<button onclick=\"filter('name','{n.lower()}',this)\">{n} ({cnt})</button> "
        for n, cnt in list(index.get("by_person", {}).items())[:15]
        if n and n not in ("unknown", "Council", "Administration"))

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>City Brain — Promise Archive</title>
<style>
*{{box-sizing:border-box}}
body{{font-family:system-ui,sans-serif;margin:0;padding:1rem 2rem;background:#f8f9fa}}
h1{{margin-bottom:.25rem}}
.meta-line{{color:#666;font-size:.9rem;margin-bottom:1rem}}
.filters{{margin-bottom:.5rem;display:flex;flex-wrap:wrap;gap:.4rem;align-items:center}}
.filters button{{padding:.3rem .7rem;border:1px solid #ccc;border-radius:4px;
  background:#fff;cursor:pointer;font-size:.82rem}}
.filters button:hover{{background:#e9ecef}}
.filters button.active{{background:#0d6efd;color:#fff;border-color:#0d6efd}}
.filter-label{{font-weight:600;font-size:.85rem;color:#444;white-space:nowrap}}
input[type=search]{{padding:.35rem .6rem;border:1px solid #ccc;border-radius:4px;
  font-size:.9rem;width:280px}}
table{{width:100%;border-collapse:collapse;font-size:.84rem}}
th{{background:#343a40;color:#fff;padding:.5rem .6rem;text-align:left;
  position:sticky;top:0;z-index:10}}
td{{padding:.4rem .6rem;border-bottom:1px solid #dee2e6;vertical-align:top}}
tr:hover td{{background:#f1f3f5}}
.cat-roads td:first-child{{border-left:3px solid #fd7e14}}
.cat-transit td:first-child{{border-left:3px solid #0d6efd}}
.cat-housing td:first-child{{border-left:3px solid #198754}}
.cat-safety td:first-child{{border-left:3px solid #dc3545}}
.cat-finance td:first-child{{border-left:3px solid #6f42c1}}
.cat-environment td:first-child{{border-left:3px solid #20c997}}
.cat-other td:first-child{{border-left:3px solid #adb5bd}}
.date{{white-space:nowrap;width:95px}}
.who{{width:150px}}
.ward{{color:#999;font-size:.75rem}}
.lead{{background:#ffc;border-radius:3px;padding:.1rem .3rem;font-size:.74rem;color:#555}}
.meta{{width:150px;color:#555;font-size:.8rem}}
.src{{width:55px}}
.deadline{{background:#fff3cd;padding:.1rem .3rem;border-radius:3px;font-size:.8rem}}
blockquote{{font-size:.82rem;color:#333;border-left:3px solid #dee2e6;
  padding-left:.6rem;margin:.4rem 0;white-space:pre-wrap;word-break:break-word}}
details summary{{cursor:pointer;color:#0d6efd;font-size:.8rem}}
.hidden{{display:none}}
#count{{color:#666;font-size:.85rem;margin-bottom:.5rem}}
</style>
</head>
<body>
<h1>🏛 City Brain — Promise Archive</h1>
<p class="meta-line">
  {index['total']:,} promises extracted &nbsp;·&nbsp;
  ${index['total_dollars_mentioned']:,.0f} CAD mentioned &nbsp;·&nbsp;
  Generated {index['generated_at'][:10]}
</p>

<div class="filters">
  <span class="filter-label">Category:</span>
  <button class="active" onclick="filter('cat','all',this)">all ({index['total']})</button>
  {cat_buttons}
</div>
<div class="filters">
  <span class="filter-label">Person:</span>
  <button onclick="filter('name','all',this)">all</button>
  {person_buttons}
</div>
<div class="filters">
  <input type="search" id="q" placeholder="Search who / what / quote…" oninput="applyFilters()">
  &nbsp;
  <label><input type="checkbox" id="dollarsOnly" onchange="applyFilters()"> $ only</label>
  &nbsp;
  <label><input type="checkbox" id="deadlineOnly" onchange="applyFilters()"> deadline only</label>
</div>
<div id="count"></div>

<table id="tbl">
<thead>
<tr>
  <th>Date</th><th>Who / Ward</th><th>What</th><th>Amount / Ref</th><th>Source</th><th>Verbatim</th>
</tr>
</thead>
<tbody>
{rows_html}
</tbody>
</table>

<script>
var activeCat='all', activeName='all';
function filter(type, val, btn){{
  if(type==='cat') activeCat=val;
  else activeName=val;
  document.querySelectorAll('.filters button').forEach(b=>b.classList.remove('active'));
  if(btn) btn.classList.add('active');
  applyFilters();
}}
function applyFilters(){{
  var q=document.getElementById('q').value.toLowerCase();
  var dollarsOnly=document.getElementById('dollarsOnly').checked;
  var deadlineOnly=document.getElementById('deadlineOnly').checked;
  var n=0;
  document.querySelectorAll('#tbl tbody tr').forEach(function(r){{
    var catOk=activeCat==='all'||r.dataset.cat===activeCat;
    var nameOk=activeName==='all'||r.dataset.name.includes(activeName);
    var txt=r.textContent.toLowerCase();
    var qOk=!q||txt.includes(q);
    var dOk=!dollarsOnly||r.querySelector('.meta').textContent.includes('$');
    var dlOk=!deadlineOnly||r.querySelector('.deadline');
    var show=catOk&&nameOk&&qOk&&dOk&&dlOk;
    r.classList.toggle('hidden',!show);
    if(show) n++;
  }});
  document.getElementById('count').textContent='Showing '+n+' of {index['total']:,} promises';
}}
applyFilters();
</script>
</body>
</html>"""


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mode", default="regex",
                    choices=["regex", "savant"],
                    help="Extraction mode (default: regex)")
    ap.add_argument("--since", default="",
                    help="Only process meetings on/after this ISO date")
    ap.add_argument("--html", action="store_true",
                    help="Rebuild browse.html from existing promises.jsonl")
    ap.add_argument("--stats", action="store_true",
                    help="Print index.json and exit")
    args = ap.parse_args()

    ARCHIVE.mkdir(parents=True, exist_ok=True)

    if args.stats:
        idx = ARCHIVE / "index.json"
        if idx.exists():
            print(idx.read_text())
        else:
            print("No index.json yet. Run archive.py first.")
        return

    # Load existing promises for deduplication
    existing = load_existing()

    if args.html:
        idx_path = ARCHIVE / "index.json"
        index = json.loads(idx_path.read_text()) if idx_path.exists() else build_index(existing)
        (ARCHIVE / "browse.html").write_text(build_html(existing, index))
        print(f"browse.html rebuilt: {len(existing):,} promises")
        return

    # Load corpus
    print(f"Loading corpus (since={args.since or 'all'})…", flush=True)
    docs = load_corpus(since=args.since)
    print(f"  {len(docs)} meeting documents loaded", flush=True)

    people = load_people()
    print(f"  {len(people['members'])} council members loaded from people.json",
          flush=True)
    new_count = 0

    if args.mode == "regex":
        for text, meta in docs:
            extracted = regex_extract(text, meta, people)
            for p in extracted:
                if p["id"] not in existing:
                    existing[p["id"]] = p
                    new_count += 1
        print(f"regex: {new_count} new promises added", flush=True)

    elif args.mode == "savant":
        key = os.environ.get("SUBQ_API_KEY")
        if not key:
            print("ERROR: SUBQ_API_KEY not set", file=sys.stderr)
            sys.exit(1)
        # Build doc lookup for enrichment
        doc_lookup = {meta.get("id", ""): meta for _, meta in docs}
        # Savant prefers large batches; send all at once if corpus fits
        # For very large corpora (>3M tokens) consider batching by year
        print(f"Calling Savant over {len(docs)} documents…", flush=True)
        raw_promises = savant_extract(docs, key)
        print(f"  Savant returned {len(raw_promises)} candidates", flush=True)
        for raw in raw_promises:
            if not isinstance(raw, dict):
                continue
            p = savant_to_promise(raw, doc_lookup)
            if p["quote"] and p["id"] not in existing:
                existing[p["id"]] = p
                new_count += 1
        print(f"savant: {new_count} new promises added", flush=True)

    # Save
    save_archive(existing)
    index = build_index(existing)
    (ARCHIVE / "index.json").write_text(json.dumps(index, indent=2))
    (ARCHIVE / "browse.html").write_text(build_html(existing, index))

    print(f"\nArchive: {len(existing):,} total promises")
    print(f"browse.html: {ARCHIVE / 'browse.html'}")
    print(json.dumps(index["by_category"], indent=2))


if __name__ == "__main__":
    main()
