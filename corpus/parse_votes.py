#!/usr/bin/env python3
"""Parse motion votes from eScribe minutes.txt files into corpus/votes.jsonl
+ corpus/votes-summary.json.

Anchor: a result line starting CARRIED or DEFEATED (the only vote-result
lines eScribe emits). For each, look backwards to the previous result line
(or start of file) for Moved By/Seconded By, the motion text, and named
vote lists (In Favour / For / Against / Absent / Conflict / Abstain headers
followed by a comma-separated name list).

Quirks handled:
- Council consent-agenda sub-items repeat "That ... CARRIED UNANIMOUSLY"
  with no mover and no named list (adopted as one motion). Kept as records
  with moved_by=null / has_mover=false so consumers can filter them out.
- Advisory committees/boards record voice votes: Moved By + CARRIED, no names.
- Police Commission uses "For (N)" instead of "In Favour: (N)".
- Header colon is optional ("In Favour (4)" vs "In Favour: (4)").
- Withdrawn / no-seconder motions have no result line: not votes, excluded
  from votes.jsonl, counted in the summary coverage block.
- Only 422 of 649 meeting dirs have minutes.txt (rest agenda-only).
"""
import json, re, collections, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent  # repo root (corpus/..)
CORPUS = ROOT / "corpus"
MINUTES = CORPUS / "minutes"

RESULT_RE = re.compile(r"^(CARRIED|DEFEATED)\b(.*)$")
HEADER_RE = re.compile(
    r"^(In Favour|For|Against|Absent|Conflict|Abstain(?:ed)?)\s*:?\s*\((\d+)\)\s*$")
MOVED_RE = re.compile(r"^Moved [Bb]y:\s*(.+?)\s*$")
SECONDED_RE = re.compile(r"^Seconded [Bb]y:\s*(.+?)\s*$")
ITEM_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?\s*$")  # "6." and "6.1" both occur
WITHDRAWN_RE = re.compile(
    r"(MOTION WAS WITHDRAWN|no seconder)", re.I)
TALLY_RE = re.compile(r"\((\d+) to (\d+)\)")

FIELD = {"In Favour": "for", "For": "for", "Against": "against",
         "Absent": "absent", "Conflict": "conflict",
         "Abstain": "abstain", "Abstained": "abstain"}


def clean(s):
    s = s.replace("\u200b", " ").replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def split_names(text):
    text = clean(text).rstrip(".")
    if not text:
        return []
    parts = re.split(r",\s*|\s+and\s+", text)
    out = []
    for p in parts:
        p = re.sub(r"^and\s+", "", clean(p)).rstrip(".")
        if p and p.lower() != "and":
            out.append(p)
    return out


def member_key(name):
    """'Mayor C. Clark' / 'Commissioner Mayor Clark' / 'Councillor Block'
    -> 'Clark' / 'Clark' / 'Block'. Council lists are surname-only, so this
    merges title/initial variants of the same person across terms/bodies."""
    n = re.sub(r"^(Commissioner\s+|Councillor\s+|Mayor\s+)+", "", name)
    n = re.sub(r"^([A-Z]\.\s*)+", "", n)
    return clean(n)


def parse_meeting(meeting, lines):
    records, stats = [], collections.Counter()
    # indices of result lines
    results = [i for i, ln in enumerate(lines) if RESULT_RE.match(ln.strip())]
    prev_end = 0
    # track last agenda item heading (number line + following title line)
    item_ref, item_title = None, None
    headings = {}
    for i, ln in enumerate(lines):
        m = ITEM_RE.match(ln.strip())
        if m:
            title = ""
            for j in range(i + 1, min(i + 4, len(lines))):
                if lines[j].strip():
                    title = clean(lines[j])
                    break
            headings[i] = (m.group(1), title[:160])

    for r_i, ri in enumerate(results):
        block = lines[prev_end:ri]          # since previous result
        result_line = clean(lines[ri])
        prev_end = ri + 1
        for h_i in sorted(k for k in headings if k < ri):
            item_ref, item_title = headings[h_i]

        moved_by = seconded_by = None
        lists = {f: [] for f in
                 ("for", "against", "abstain", "absent", "conflict")}
        declared = {}
        motion_lines, in_motion = [], False
        i = 0
        while i < len(block):
            ln = block[i].strip()
            mm, sm, hm = MOVED_RE.match(ln), SECONDED_RE.match(ln), HEADER_RE.match(ln)
            if mm:
                moved_by, in_motion = clean(mm.group(1)), True
                motion_lines = []  # restart: text after last mover is the motion
            elif sm:
                seconded_by = clean(sm.group(1))
            elif hm:
                field = FIELD[hm.group(1)]
                declared[field] = int(hm.group(2))
                in_motion = False
                # name list = following non-empty lines until blank/header/result
                names, j = [], i + 1
                while j < len(block) and block[j].strip() \
                        and not HEADER_RE.match(block[j].strip()):
                    names.append(block[j].strip())
                    j += 1
                lists[field] = split_names(" ".join(names))
                i = j - 1
            elif in_motion and ln:
                motion_lines.append(clean(ln))
            i += 1

        if not motion_lines:
            # no mover (consent sub-item etc.): last non-empty paragraph
            paras, cur = [], []
            for ln in block:
                if ln.strip():
                    cur.append(clean(ln))
                elif cur:
                    paras.append(" ".join(cur)); cur = []
            if cur:
                paras.append(" ".join(cur))
            paras = [p for p in paras if not re.match(
                r"^(In Favour|For|Against|Absent|Conflict|Abstain)\s*:?\s*\(\d+\)", p)]
            motion_lines = [paras[-1]] if paras else []

        motion = clean(" ".join(motion_lines))
        named = any(lists[f] for f in lists)
        tally = TALLY_RE.search(result_line)
        for f, n in declared.items():
            if len(lists[f]) != n:
                stats["count_mismatch"] += 1
        rec = {
            "date": meeting["date"],
            "meeting_id": meeting["id"],
            "meeting_title": meeting["name"],
            "item": item_ref,
            "item_title": item_title,
            "moved_by": moved_by,
            "seconded_by": seconded_by,
            "has_mover": moved_by is not None,
            "motion": motion[:600],
            "result": result_line,
            "carried": result_line.startswith("CARRIED"),
            "unanimous": "UNANIMOUSLY" in result_line,
            "tally_for": int(tally.group(1)) if tally else None,
            "tally_against": int(tally.group(2)) if tally else None,
            "for": lists["for"],
            "against": lists["against"],
            "abstain": lists["abstain"],
            "absent": lists["absent"],
            "conflict": lists["conflict"],
            "named_vote": named,
            "source_file": f"corpus/minutes/{meeting['date']}_{meeting['id']}/minutes.txt",
            "source_line": ri + 1,
        }
        records.append(rec)
    stats["withdrawn_or_no_seconder"] = sum(
        1 for ln in lines if WITHDRAWN_RE.search(ln))
    return records, stats


def main():
    meetings = [json.loads(l) for l in open(CORPUS / "meetings.jsonl")]
    by_id = {m["id"]: m for m in meetings}
    all_recs, totals = [], collections.Counter()
    meetings_with_minutes = meetings_with_votes = 0
    for d in sorted(MINUTES.iterdir()):
        f = d / "minutes.txt"
        if not f.exists():
            continue
        meetings_with_minutes += 1
        date, _, mid = d.name.partition("_")
        meeting = by_id.get(mid, {"id": mid, "date": date, "name": None})
        lines = f.read_text(errors="replace").splitlines()
        recs, stats = parse_meeting(meeting, lines)
        totals.update(stats)
        if recs:
            meetings_with_votes += 1
        all_recs.extend(recs)

    all_recs.sort(key=lambda r: (r["date"], r["meeting_id"], r["source_line"]))
    with open(CORPUS / "votes.jsonl", "w") as fh:
        for r in all_recs:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    members = {}
    for r in all_recs:
        for field in ("for", "against", "abstain", "absent", "conflict"):
            for name in r[field]:
                k = member_key(name)
                m = members.setdefault(k, {"for": 0, "against": 0, "abstain": 0,
                                           "absent": 0, "conflict": 0,
                                           "variants": collections.Counter()})
                m[field] += 1
                m["variants"][name] += 1
    members_out = {}
    for k in sorted(members, key=lambda k: -(members[k]["for"] + members[k]["against"])):
        m = members[k]
        members_out[k] = {f: m[f] for f in
                          ("for", "against", "abstain", "absent", "conflict")}
        members_out[k]["votes_cast"] = m["for"] + m["against"] + m["abstain"]
        members_out[k]["variants"] = dict(m["variants"].most_common())

    named = [r for r in all_recs if r["named_vote"]]
    summary = {
        "generated_from": "corpus/minutes/*/minutes.txt (eScribe PostMinutes text)",
        "coverage": {
            "meetings_in_meetings_jsonl": len(meetings),
            "meetings_with_minutes_txt": meetings_with_minutes,
            "meetings_without_minutes_txt": len(meetings) - meetings_with_minutes,
            "meetings_with_votes": meetings_with_votes,
            "date_range": [min(r["date"] for r in all_recs),
                           max(r["date"] for r in all_recs)],
            "motions_total": len(all_recs),
            "named_votes": len(named),
            "unnamed_voice_or_unanimous": len(all_recs) - len(named),
            "unanimous_result_lines": sum(r["unanimous"] for r in all_recs),
            "carried": sum(r["carried"] for r in all_recs),
            "defeated": sum(not r["carried"] for r in all_recs),
            "with_mover": sum(r["has_mover"] for r in all_recs),
            "no_mover_consent_or_unmoved": sum(not r["has_mover"] for r in all_recs),
            "named_with_against_list": sum(bool(r["against"]) for r in all_recs),
            "withdrawn_or_no_seconder_lines_excluded": totals["withdrawn_or_no_seconder"],
            "declared_count_mismatches": totals["count_mismatch"],
            "by_year": dict(sorted(collections.Counter(
                r["date"][:4] for r in all_recs).items())),
            "by_meeting_title": dict(collections.Counter(
                r["meeting_title"] for r in all_recs).most_common()),
            "notes": [
                "One record per CARRIED/DEFEATED result line in minutes.txt.",
                "no_mover records are mostly council consent-agenda sub-items "
                "adopted as one motion (result repeated per item, no names); "
                "filter has_mover=true for discrete moved motions.",
                "Unnamed records are voice votes (advisory committees/boards) "
                "or consent expansions; named lists exist mainly for Council, "
                "SPC/GPC committees and Police Commission.",
                "Abstentions are never a named header in this corpus; the one "
                "narrative abstention (2025-05-21, Councillor Pearce) is not "
                "captured as a list. Conflict declarations are captured.",
                "Member totals key on surname (titles/initials stripped) to "
                "merge e.g. Mayor C. Clark / Mayor Clark / Commissioner Mayor "
                "Clark and Councillor Block / Mayor Block; see variants.",
            ],
        },
        "members": members_out,
    }
    with open(CORPUS / "votes-summary.json", "w") as fh:
        json.dump(summary, fh, indent=2, ensure_ascii=False)
    print(json.dumps(summary["coverage"], indent=2)[:3000])
    print("members:", len(members_out))


if __name__ == "__main__":
    main()
