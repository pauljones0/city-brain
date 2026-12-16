#!/usr/bin/env python3
"""Scrape Saskatoon eScribe PostMinutes corpus (large sample).

Uses the public calendar page-method documented in data.md / eScribe portals:
POST /MeetingsCalendarView.aspx/GetCalendarMeetings
  {"calendarStartDate":"YYYY-MM-DD","calendarEndDate":"YYYY-MM-DD"}
then GET Meeting.aspx?Id=<guid>&Agenda=PostMinutes&lang=English per meeting.

Sequential, polite delay, resumable (skips existing files), writes:
  corpus/meetings.jsonl   one row per meeting (metadata + counts)
  corpus/text/<date>_<guid>.txt   extracted plain text
  corpus/html/<date>_<guid>.html  raw HTML
  corpus/manifest.json    totals incl. token estimate

Token count: tiktoken cl100k_base if installed, else chars/4 estimate
(labelled as estimate in manifest).
Usage: python3 scrape_escribe.py [start YYYY-MM-DD] [end YYYY-MM-DD]
Default: 2024-01-01 to 2026-12-15.
"""
import json, re, sys, time, html, urllib.request, urllib.error
from pathlib import Path
from html.parser import HTMLParser

BASE = "https://pub-saskatoon.escribemeetings.com"
OUT = Path(__file__).resolve().parent
# AJAX headers are required by the eScribe page-method; a bare custom UA
# with no Referer/Origin/X-Requested-With gets no calendar data back.
# Header set verified against a working public Saskatoon eScribe client
# (bradsk88/SaskatoonMinutes app/escribe.py, read 2026-12-15).
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
      "Content-Type": "application/json; charset=utf-8",
      "X-Requested-With": "XMLHttpRequest",
      "Origin": BASE,
      "Referer": BASE + "/MeetingsCalendarView.aspx"}
DELAY = 0.35
TIMEOUT = 30  # fail fast; 120s x 36 months burned 72 min on 2026-12-15

def post_calendar(start, end):
    data = json.dumps({"calendarStartDate": start, "calendarEndDate": end}).encode()
    req = urllib.request.Request(BASE + "/MeetingsCalendarView.aspx/GetCalendarMeetings",
                                 data=data, headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read()).get("d", [])

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read().decode("utf-8", "replace")

def meeting_day(row):
    """eScribe StartDate is '/Date(<ms>)/' with Saskatoon wall-clock stored
    as Toronto time, so read the timestamp in America/Toronto or evening
    meetings land a day late. FormattedStart is the fallback."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    raw = str(row.get("StartDate") or "")
    m = re.search(r"/Date\((\d+)\)/", raw)
    if m:
        dt = datetime.fromtimestamp(int(m.group(1)) / 1000, ZoneInfo("America/Toronto"))
        return dt.strftime("%Y-%m-%d")
    for key in ("StartDate", "FormattedStart"):
        m = re.search(r"\d{4}-\d{2}-\d{2}", str(row.get(key) or ""))
        if m:
            return m.group(0)
    return "unknown-date"

class Text(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts = []; self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"): self.skip += 1
        if tag in ("p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4"):
            self.parts.append("\n")
    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self.skip: self.skip -= 1
    def handle_data(self, d):
        if not self.skip and d.strip(): self.parts.append(d.strip() + " ")

def to_text(h):
    p = Text(); p.feed(h)
    t = html.unescape("".join(p.parts))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", t)).strip()

def count_tokens(text):
    try:
        import tiktoken
        return len(tiktoken.get_encoding("cl100k_base").encode(text)), "tiktoken-cl100k_base"
    except Exception:
        return round(len(text) / 4), "estimate-chars/4"

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--probe":
        # One month, calendar only: proves egress + headers in seconds
        # before committing to a multi-year run. Usage: --probe 2026-10
        ym = sys.argv[2] if len(sys.argv) > 2 else "2026-10"
        y, m = int(ym[:4]), int(ym[5:7])
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        rows = post_calendar(f"{y:04d}-{m:02d}-01", f"{ny:04d}-{nm:02d}-01")
        print(f"probe {ym}: {len(rows)} meetings")
        for row in rows[:5]:
            print(" ", meeting_day(row), row.get("Id") or row.get("MeetingId"),
                  row.get("MeetingName") or row.get("Name") or row.get("MeetingType") or "")
        return
    start = sys.argv[1] if len(sys.argv) > 1 else "2024-01-01"
    end = sys.argv[2] if len(sys.argv) > 2 else "2026-12-15"
    (OUT / "text").mkdir(exist_ok=True); (OUT / "html").mkdir(exist_ok=True)
    # month windows keep responses bounded
    from datetime import date
    y, m = int(start[:4]), int(start[5:7]); ey, em = int(end[:4]), int(end[5:7])
    meetings = {}
    fails = 0
    while (y, m) <= (ey, em):
        s = f"{y:04d}-{m:02d}-01"
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        e = f"{ny:04d}-{nm:02d}-01"
        try:
            rows = post_calendar(s, e)
            print(s, len(rows), flush=True)
            fails = 0
            for row in rows:
                mid = row.get("Id") or row.get("MeetingId") or ""
                if mid: meetings[mid] = row
        except Exception as ex:
            print("calendar fail", s, ex, flush=True)
            fails += 1
            if fails >= 2 and not meetings:
                # Site/egress is down, not one bad month. Stop instead of
                # timing out month by month; rerun resumes from disk.
                print("aborting: 2 calendar failures, no meetings yet", flush=True)
                return
        y, m = ny, nm; time.sleep(DELAY)
    rows_out, total_chars, total_tokens, method, fetched, skipped = [], 0, 0, "", 0, 0
    for mid, row in sorted(meetings.items(), key=lambda kv: str(kv[1].get("StartDate", ""))):
        day = meeting_day(row)
        name = (row.get("MeetingName") or row.get("Name")
                or row.get("MeetingType") or row.get("Type") or "")
        txt_path = OUT / "text" / f"{day}_{mid}.txt"
        url = f"{BASE}/Meeting.aspx?Id={mid}&Agenda=PostMinutes&lang=English"
        if txt_path.exists() and txt_path.stat().st_size > 200:
            text = txt_path.read_text(errors="replace"); skipped += 1
        else:
            try:
                h = get(url)
            except Exception as ex:
                print("fetch fail", mid, ex, flush=True); continue
            (OUT / "html" / f"{day}_{mid}.html").write_text(h)
            text = to_text(h)
            if len(text) < 200:  # no post-minutes published
                continue
            txt_path.write_text(text); fetched += 1; time.sleep(DELAY)
        tok, method = count_tokens(text)
        total_chars += len(text); total_tokens += tok
        rows_out.append({"id": mid, "date": day, "name": name, "url": url,
                         "chars": len(text), "tokens": tok,
                         "file": f"text/{txt_path.name}"})
    with open(OUT / "meetings.jsonl", "w") as f:
        for r in rows_out: f.write(json.dumps(r) + "\n")
    manifest = {"source": BASE, "window": [start, end],
                "meetings_with_postminutes": len(rows_out),
                "fetched_this_run": fetched, "skipped_existing": skipped,
                "total_chars": total_chars, "total_tokens": total_tokens,
                "token_method": method}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))

if __name__ == "__main__":
    main()
