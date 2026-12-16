#!/usr/bin/env python3
"""Scrape Saskatoon eScribe — full corpus ingest for the promise-tracker archive.

For every meeting in the requested date window, we save:
  corpus/meetings.jsonl          one JSONL row per meeting (metadata + file refs)
  corpus/minutes/<date>_<id>/    per-meeting directory:
      minutes.html               post-minutes HTML (if published)
      minutes.txt                plain text extracted from above
      agenda.html                merged/agenda HTML (if published)
      agenda.txt                 plain text
      agenda.pdf                 merged agenda PDF (if published)
      minutes.pdf                minutes PDF (if published)
      meta.json                  meeting metadata + all document links
  corpus/manifest.json           run totals

Calendar API key is `ID` (uppercase). MeetingDocumentLink contains every
document with its Type (PostMinutes, Merged, Agenda, AdditionalDocuments, Video).

Token count: tiktoken cl100k_base if installed, else chars/4 estimate.

Usage:
  python3 scrape_escribe.py                   # 2024-01-01 → today
  python3 scrape_escribe.py 2025-01-01        # custom start
  python3 scrape_escribe.py 2025-01-01 2025-12-31
  python3 scrape_escribe.py --probe 2026-10   # calendar-only probe, 1 month
  python3 scrape_escribe.py --stats           # just print manifest totals
"""
import json
import os
import re
import sys
import time
import html
import datetime
import urllib.request
import urllib.error
from html.parser import HTMLParser
from pathlib import Path

BASE = "https://pub-saskatoon.escribemeetings.com"
OUT = Path(__file__).resolve().parent
DELAY = 0.4           # seconds between HTTP requests
TIMEOUT = 45          # seconds per request
# Headers required by the eScribe page-method endpoint.
AJAX_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
    "Content-Type": "application/json; charset=utf-8",
    "X-Requested-With": "XMLHttpRequest",
    "Origin": BASE,
    "Referer": BASE + "/MeetingsCalendarView.aspx",
}
GET_HEADERS = {"User-Agent": AJAX_HEADERS["User-Agent"]}


# ---------------------------------------------------------------------------
# Network helpers
# ---------------------------------------------------------------------------

def post_calendar(start: str, end: str) -> list:
    """POST to the calendar page-method and return the meeting list."""
    payload = json.dumps({"calendarStartDate": start,
                          "calendarEndDate": end}).encode()
    req = urllib.request.Request(
        BASE + "/MeetingsCalendarView.aspx/GetCalendarMeetings",
        data=payload, headers=AJAX_HEADERS)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read()).get("d", [])


def get_bytes(url: str) -> bytes:
    if not url.startswith("http"):
        url = BASE + url
    req = urllib.request.Request(url, headers=GET_HEADERS)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def get_text(url: str) -> str:
    return get_bytes(url).decode("utf-8", "replace")


# ---------------------------------------------------------------------------
# Date extraction
# ---------------------------------------------------------------------------

def meeting_date(row: dict) -> str:
    """Return ISO date string (YYYY-MM-DD).

    eScribe StartDate is 'YYYY/MM/DD HH:MM:SS' in this portal (not a /Date()
    timestamp as in some older versions). Fall back to FormattedStart regex.
    """
    raw = str(row.get("StartDate") or "")
    # 'YYYY/MM/DD ...' format
    m = re.match(r"(\d{4})/(\d{2})/(\d{2})", raw)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    # Legacy '/Date(<ms>)/' format
    m = re.search(r"/Date\((\d+)\)/", raw)
    if m:
        try:
            from zoneinfo import ZoneInfo
            ts = int(m.group(1)) / 1000
            dt = datetime.datetime.fromtimestamp(ts, ZoneInfo("America/Toronto"))
            return dt.strftime("%Y-%m-%d")
        except Exception:
            pass
    # FormattedStart: "Friday, 16 October 2026 @ ..."
    for key in ("FormattedStart", "StartDate"):
        m = re.search(r"\d{4}-\d{2}-\d{2}", str(row.get(key) or ""))
        if m:
            return m.group(0)
    return "unknown-date"


# ---------------------------------------------------------------------------
# HTML → plain text
# ---------------------------------------------------------------------------

class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        if tag in ("p", "div", "br", "tr", "li",
                   "h1", "h2", "h3", "h4", "td", "th"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.parts.append(data.strip() + " ")


def html_to_text(h: str) -> str:
    p = _TextExtractor()
    p.feed(h)
    t = html.unescape("".join(p.parts))
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


# ---------------------------------------------------------------------------
# Token counting
# ---------------------------------------------------------------------------

def count_tokens(text: str) -> tuple[int, str]:
    try:
        import tiktoken
        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text)), "tiktoken-cl100k_base"
    except Exception:
        return round(len(text) / 4), "estimate-chars/4"


# ---------------------------------------------------------------------------
# Document-link helpers
# ---------------------------------------------------------------------------

def _links_by_type(row: dict) -> dict[str, list[dict]]:
    """Group MeetingDocumentLink entries by their Type field."""
    result: dict[str, list[dict]] = {}
    for link in row.get("MeetingDocumentLink") or []:
        t = str(link.get("Type") or "unknown")
        result.setdefault(t, []).append(link)
    return result


def _pick(links: list[dict], fmt: str) -> str | None:
    """Pick the first link matching a Format substring (case-insensitive)."""
    for lnk in links:
        if fmt.lower() in str(lnk.get("Format") or "").lower():
            return str(lnk.get("Url") or "")
    return None


# ---------------------------------------------------------------------------
# Per-meeting ingest
# ---------------------------------------------------------------------------

def ingest_meeting(row: dict, out_root: Path,
                   force: bool = False) -> dict | None:
    """Download all documents for one meeting.

    Returns a metadata dict for meetings.jsonl, or None if the meeting
    has no published documents worth keeping (future meetings, etc.).
    """
    mid = str(row.get("ID") or "")
    if not mid:
        return None

    day = meeting_date(row)
    name = str(row.get("MeetingName") or row.get("MeetingType") or "")
    mtg_dir = out_root / "minutes" / f"{day}_{mid}"

    # Build URL list from MeetingDocumentLink (the authoritative source)
    by_type = _links_by_type(row)

    # Identify the HTML minutes URL (PostMinutes type, HTML format)
    pm_links = by_type.get("PostMinutes", [])
    minutes_html_url = _pick(pm_links, "HTML")
    minutes_pdf_url = _pick(pm_links, ".pdf")

    # Identify the HTML agenda URL (Merged type first, then Agenda)
    merged_links = by_type.get("Merged", by_type.get("Agenda", []))
    agenda_html_url = _pick(merged_links, "HTML")
    agenda_pdf_url = _pick(merged_links, ".pdf")

    # Nothing to save?
    if not any([minutes_html_url, minutes_pdf_url,
                agenda_html_url, agenda_pdf_url]):
        return None

    # Skip if fully done unless forced
    meta_path = mtg_dir / "meta.json"
    if meta_path.exists() and not force:
        meta = json.loads(meta_path.read_text())
        return meta  # already complete

    mtg_dir.mkdir(parents=True, exist_ok=True)

    meta = {
        "id": mid,
        "date": day,
        "name": name,
        "meeting_type": str(row.get("MeetingType") or ""),
        "has_video": bool(row.get("HasVideo")),
        "meeting_passed": bool(row.get("MeetingPassed")),
        "source_url": str(row.get("Url") or ""),
        "minutes_html_url": (BASE + minutes_html_url) if minutes_html_url else "",
        "minutes_pdf_url": (BASE + minutes_pdf_url) if minutes_pdf_url else "",
        "agenda_html_url": (BASE + agenda_html_url) if agenda_html_url else "",
        "agenda_pdf_url": (BASE + agenda_pdf_url) if agenda_pdf_url else "",
        "files": {},
        "chars_minutes": 0,
        "chars_agenda": 0,
        "tokens": 0,
        "token_method": "",
    }

    total_text = ""

    # Fetch minutes HTML + extract text
    if minutes_html_url:
        try:
            h = get_text(minutes_html_url)
            (mtg_dir / "minutes.html").write_text(h)
            txt = html_to_text(h)
            (mtg_dir / "minutes.txt").write_text(txt)
            meta["files"]["minutes_html"] = "minutes.html"
            meta["files"]["minutes_txt"] = "minutes.txt"
            meta["chars_minutes"] = len(txt)
            total_text += txt + "\n\n"
            time.sleep(DELAY)
        except Exception as ex:
            print(f"  minutes HTML fail {mid}: {ex}", flush=True)

    # Fetch agenda HTML + extract text
    if agenda_html_url:
        try:
            h = get_text(agenda_html_url)
            (mtg_dir / "agenda.html").write_text(h)
            txt = html_to_text(h)
            (mtg_dir / "agenda.txt").write_text(txt)
            meta["files"]["agenda_html"] = "agenda.html"
            meta["files"]["agenda_txt"] = "agenda.txt"
            meta["chars_agenda"] = len(txt)
            total_text += txt + "\n\n"
            time.sleep(DELAY)
        except Exception as ex:
            print(f"  agenda HTML fail {mid}: {ex}", flush=True)

    # Fetch minutes PDF (binary — save only, don't parse here)
    if minutes_pdf_url:
        try:
            pdf = get_bytes(minutes_pdf_url)
            (mtg_dir / "minutes.pdf").write_bytes(pdf)
            meta["files"]["minutes_pdf"] = "minutes.pdf"
            time.sleep(DELAY)
        except Exception as ex:
            print(f"  minutes PDF fail {mid}: {ex}", flush=True)

    # Fetch agenda PDF
    if agenda_pdf_url:
        try:
            pdf = get_bytes(agenda_pdf_url)
            (mtg_dir / "agenda.pdf").write_bytes(pdf)
            meta["files"]["agenda_pdf"] = "agenda.pdf"
            time.sleep(DELAY)
        except Exception as ex:
            print(f"  agenda PDF fail {mid}: {ex}", flush=True)

    if total_text:
        tok, method = count_tokens(total_text)
        meta["tokens"] = tok
        meta["token_method"] = method

    meta_path.write_text(json.dumps(meta, indent=2))
    return meta


# ---------------------------------------------------------------------------
# Month iteration
# ---------------------------------------------------------------------------

def month_windows(start: str, end: str):
    """Yield (start_str, end_str) pairs, one calendar month at a time."""
    y, m = int(start[:4]), int(start[5:7])
    ey, em = int(end[:4]), int(end[5:7])
    while (y, m) <= (ey, em):
        s = f"{y:04d}-{m:02d}-01"
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        e = f"{ny:04d}-{nm:02d}-01"
        yield s, e
        y, m = ny, nm


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    if "--stats" in sys.argv:
        mf = OUT / "manifest.json"
        if mf.exists():
            print(mf.read_text())
        else:
            print("No manifest yet. Run the scraper first.")
        return

    if "--probe" in sys.argv:
        idx = sys.argv.index("--probe")
        ym = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else "2026-10"
        y, m = int(ym[:4]), int(ym[5:7])
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        rows = post_calendar(f"{y:04d}-{m:02d}-01", f"{ny:04d}-{nm:02d}-01")
        print(f"probe {ym}: {len(rows)} meetings")
        for row in rows[:8]:
            day = meeting_date(row)
            mid = row.get("ID", "?")
            by_type = _links_by_type(row)
            has_minutes = bool(by_type.get("PostMinutes"))
            has_agenda = bool(by_type.get("Merged") or by_type.get("Agenda"))
            print(f"  {day} {mid[:8]}…  mins={has_minutes} agenda={has_agenda}"
                  f"  {row.get('MeetingName', '')[:60]}")
        return

    today = datetime.date.today().isoformat()
    start = sys.argv[1] if len(sys.argv) > 1 else "2024-01-01"
    end = sys.argv[2] if len(sys.argv) > 2 else today
    force = "--force" in sys.argv

    (OUT / "minutes").mkdir(exist_ok=True)

    # Collect all meeting rows, deduped by ID
    meetings: dict[str, dict] = {}
    consecutive_fails = 0
    for s, e in month_windows(start, end):
        try:
            rows = post_calendar(s, e)
            print(f"{s}: {len(rows)} meetings", flush=True)
            consecutive_fails = 0
            for row in rows:
                mid = row.get("ID") or ""
                if mid:
                    meetings[mid] = row
        except Exception as ex:
            print(f"calendar fail {s}: {ex}", flush=True)
            consecutive_fails += 1
            if consecutive_fails >= 3 and not meetings:
                print("aborting: 3 calendar failures with no meetings yet",
                      flush=True)
                return
        time.sleep(DELAY)

    print(f"\nTotal unique meetings: {len(meetings)}", flush=True)

    # Ingest each meeting
    rows_out: list[dict] = []
    total_chars = 0
    total_tokens = 0
    token_method = ""
    fetched = skipped = 0

    for mid, row in sorted(meetings.items(),
                           key=lambda kv: meeting_date(kv[1])):
        day = meeting_date(row)
        # Is this meeting already on disk and not forced?
        mtg_dir = OUT / "minutes" / f"{day}_{mid}"
        already_done = (mtg_dir / "meta.json").exists() and not force
        if already_done:
            meta = json.loads((mtg_dir / "meta.json").read_text())
            skipped += 1
        else:
            print(f"  fetching {day} {row.get('MeetingName','')[:60]}",
                  flush=True)
            meta = ingest_meeting(row, OUT, force=force)
            if meta:
                fetched += 1
        if meta:
            rows_out.append(meta)
            total_chars += meta.get("chars_minutes", 0) + meta.get("chars_agenda", 0)
            total_tokens += meta.get("tokens", 0)
            if not token_method:
                token_method = meta.get("token_method", "")

    # Write meetings.jsonl
    with open(OUT / "meetings.jsonl", "w") as f:
        for r in rows_out:
            f.write(json.dumps(r) + "\n")

    manifest = {
        "source": BASE,
        "window": [start, end],
        "run_at": today,
        "meetings_found": len(meetings),
        "meetings_with_documents": len(rows_out),
        "fetched_this_run": fetched,
        "skipped_existing": skipped,
        "total_chars": total_chars,
        "total_tokens": total_tokens,
        "token_method": token_method or "estimate-chars/4",
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print("\n" + json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
