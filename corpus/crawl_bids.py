#!/usr/bin/env python3
"""Public unauthenticated crawl of Saskatoon bids&tenders.

Source: https://saskatoon.bidsandtenders.ca/Module/Tenders/en/Home/BidsHomepage
The homepage list is loaded by POST /Module/Tenders/en/Tender/Search/{nodeId}
(the same request the page's own JS makes, with the page's anti-forgery token
and anonymous session cookie; no login). Awarded tender detail pages
/Module/Tenders/en/Tender/Detail/{guid}/ are also public; the Awarded /
Submitted vendor tables are embedded in the page as ExtJS JSON stores, and
some tenders carry an "Awarded Summary" prose section with the amount.

Outputs (in this directory):
  bids-tenders.jsonl   one row per tender in the list (all statuses);
                       awarded rows are enriched from their detail page
  bids-tenders.md      run summary, parse rates, blockers, caveats
Cache (resumable, do not commit):
  bids-cache/search_all_start{N}.json   raw list-search responses
  bids-cache/detail/{guid}.html         raw detail HTML
  bids-cache/detail/{guid}.error.json   recorded fetch failures

Etiquette: identifiable User-Agent, >=0.55s between request starts
(<2 req/s), exponential backoff on 429/5xx, hard stop + verbatim record
on 403 / login redirect / bot-challenge. No login is attempted and no
access control is bypassed; sections the site gates behind login are
recorded as such, not fetched.

Redaction: structured contact fields (PrimaryContact, Email, Address1,
PostalCode, purchasing representatives) are dropped; only company +
city/province/country are kept. Prose fields are scrubbed of email
addresses, phone numbers and postal codes.

Usage:
  python3 crawl_bids.py                  # list (cached) + awarded details
  python3 crawl_bids.py --refresh-list   # re-fetch list pages
  python3 crawl_bids.py --parse-only     # no network; rebuild outputs from cache
  python3 crawl_bids.py --list-only      # enumerate list only, no details/outputs
  python3 crawl_bids.py --limit-details 5
  python3 crawl_bids.py --retry-errors   # re-try detail fetches that errored
"""
import argparse
import collections
import datetime
import html
import http.cookiejar
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://saskatoon.bidsandtenders.ca"
HOME_PATH = "/Module/Tenders/en"
LIST_URL = BASE + HOME_PATH + "/Home/BidsHomepage"
UA = ("CityBrainResearch/1.0 (+https://github.com/pauljones0/city-brain; "
      "public unauthenticated crawl, max 2req/s)")
OUT = Path(__file__).resolve().parent
CACHE = OUT / "bids-cache"
DETAIL_CACHE = CACHE / "detail"
TIMEOUT = 45
LOGIN_WALL = ("This information is only available to invited bidders and "
              "registered plan takers. To view this information you must "
              "login to your account.")
CHALLENGE_MARKERS = ("just a moment", "attention required", "cf-challenge",
                     "verify you are human", "are you a robot")


class StopCrawl(Exception):
    """Blocker that ends fetching; outputs are still written from cache."""


class Fetcher:
    def __init__(self, min_interval=0.55):
        self.min_interval = min_interval
        self.last_start = 0.0
        self.requests = 0
        self.blockers = []
        jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar))

    def _throttle(self):
        wait = self.min_interval - (time.monotonic() - self.last_start)
        if wait > 0:
            time.sleep(wait)
        self.last_start = time.monotonic()

    def fetch(self, url, data=None, what=""):
        """Return (status, final_url, text). Backoff on 429/5xx; StopCrawl
        on 403/challenge after recording the blocker verbatim."""
        delay = 30
        for attempt in range(5):
            self._throttle()
            self.requests += 1
            req = urllib.request.Request(
                url, data=data,
                headers={"User-Agent": UA,
                         "Accept": "text/html,application/json"})
            try:
                with self.opener.open(req, timeout=TIMEOUT) as r:
                    body = r.read().decode("utf-8", "replace")
                    status, final = r.status, r.geturl()
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace")
                status, final = e.code, e.geturl()
                retry_after = e.headers.get("Retry-After") if e.headers else None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                if attempt == 4:
                    raise StopCrawl(f"network error fetching {what or url}: {e!r}")
                print(f"  network error {e!r}; backoff {delay}s", flush=True)
                time.sleep(delay)
                delay *= 2
                continue
            low = body[:4000].lower()
            if status == 403 or any(m in low for m in CHALLENGE_MARKERS):
                blocker = {
                    "what": what or url, "url": url, "status": status,
                    "final_url": final,
                    "body_snippet": re.sub(r"\s+", " ", body)[:500],
                }
                self.blockers.append(blocker)
                raise StopCrawl(
                    f"HTTP {status} / possible bot wall at {what or url}: "
                    f"{blocker['body_snippet'][:300]}")
            if status == 429 or status >= 500:
                if attempt == 4:
                    blocker = {"what": what or url, "url": url,
                               "status": status, "final_url": final,
                               "body_snippet": re.sub(r"\s+", " ", body)[:500]}
                    self.blockers.append(blocker)
                    raise StopCrawl(
                        f"HTTP {status} persisted after backoff at "
                        f"{what or url}: {blocker['body_snippet'][:300]}")
                wait = delay
                if status == 429 and retry_after:
                    try:
                        wait = max(wait, min(int(retry_after), 600))
                    except ValueError:
                        pass
                print(f"  HTTP {status} at {what or url}; backoff {wait}s "
                      f"(attempt {attempt + 1})", flush=True)
                time.sleep(wait)
                delay *= 2
                continue
            return status, final, body
        raise StopCrawl(f"unreachable fetch loop for {url}")


# --------------------------------------------------------------------------
# List enumeration
# --------------------------------------------------------------------------

def homepage_token(fetcher):
    status, final, body = fetcher.fetch(LIST_URL, what="bids homepage")
    m = re.search(r'id="NodeId" value="([^"]+)"', body)
    t = re.search(r'bidDetailAntiForgery.*?value="([^"]+)"', body, re.S)
    if not m or not t:
        raise StopCrawl(
            f"homepage HTTP {status} at {final} lacked NodeId/token; "
            f"snippet: {re.sub(chr(92)+'s+', ' ', body)[:300]}")
    return m.group(1), t.group(1)


def fetch_list(fetcher, refresh=False):
    """All tenders via the homepage search endpoint, 100/page."""
    items, total, start = [], None, 0
    node_id = token = None
    while total is None or start < total:
        cache_file = CACHE / f"search_all_start{start}.json"
        if cache_file.exists() and not refresh:
            payload = json.loads(cache_file.read_text())
        else:
            if node_id is None:
                node_id, token = homepage_token(fetcher)
            qs = urllib.parse.urlencode({
                "status": "", "limit": 100, "start": start, "dir": "DESC",
                "from": "", "to": "", "sort": "DateClosing DESC,Id"})
            url = f"{BASE}{HOME_PATH}/Tender/Search/{node_id}?{qs}"
            data = urllib.parse.urlencode(
                {"keywords": "", "__RequestVerificationToken": token}).encode()
            status, final, body = fetcher.fetch(url, data=data,
                                                what=f"list search start={start}")
            try:
                payload = json.loads(body)
            except json.JSONDecodeError:
                raise StopCrawl(
                    f"list search start={start} HTTP {status} at {final} "
                    f"was not JSON: {re.sub(r'\\s+', ' ', body)[:300]}")
            if not payload.get("success"):
                raise StopCrawl(f"list search start={start} success!=true: "
                                f"{body[:300]}")
            CACHE.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(body)
        total = payload["total"]
        items.extend(payload["data"])
        print(f"list start={start}: {len(payload['data'])} rows, "
              f"total={total}", flush=True)
        if not payload["data"]:
            break
        start += 100
    return items, total


# --------------------------------------------------------------------------
# Detail parsing
# --------------------------------------------------------------------------

def strip_tags(s):
    if s is None:
        return None
    s = re.sub(r"<br[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"</(p|div|li|tr)>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\u200b", "")
    lines = [re.sub(r"\s+", " ", x).strip() for x in s.splitlines()]
    return "\n".join(x for x in lines if x).strip() or None


def scrub_prose(s):
    """Drop emails / phone numbers / postal codes from prose fields."""
    if not s:
        return s
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email redacted]", s)
    s = re.sub(r"\b[A-Za-z]\d[A-Za-z][ -]?\d[A-Za-z]\d\b",
               "[postal code redacted]", s)
    s = re.sub(r"\b(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b",
               "[phone redacted]", s)
    return s


def embedded_store(page, proxy_id):
    """ExtJS PagingMemoryProxy JSON array for a store, or None."""
    i = page.find(f'proxyId:"{proxy_id}"')
    if i < 0:
        return None
    j = page.find("PagingMemoryProxy(", i)
    if j < 0:
        return None
    k = page.find("[", j)
    try:
        data, _ = json.JSONDecoder().raw_decode(page[k:])
        return data
    except json.JSONDecodeError:
        return None


AMOUNT_RE = re.compile(r"\$\s*([\d,]+(?:\.\d{1,2})?)")
# Summary prose sometimes omits the $: "USD22,500.00", "value of 123315.22",
# "Dollars (126,295.81)", "for 34,199.00 excluding".
AMOUNT_ALT_RES = [
    re.compile(r"\b(?:USD|CDN|CAD)\s*([\d,]+\.\d{2})"),
    re.compile(r"value of\s+([\d,]+\.\d{2})", re.I),
    re.compile(r"\(\s*([\d,]+\.\d{2})\s*\)"),
    re.compile(r"\bfor\s+([\d,]+\.\d{2})\s*,?\s+excluding", re.I),
]


def parse_amounts(text):
    if not text:
        return []
    found = []  # (position, value)
    for rx in [AMOUNT_RE] + AMOUNT_ALT_RES:
        for m in rx.finditer(text):
            try:
                found.append((m.start(1),
                              float(m.group(1).replace(",", ""))))
            except ValueError:
                pass
    found.sort()
    out, seen_pos = [], set()
    for pos, val in found:
        if pos in seen_pos:
            continue
        seen_pos.add(pos)
        out.append(val)
    return out


def vendor_row(rec, amount_key=None):
    city = (rec.get("City") or "").strip() or None
    if city and re.fullmatch(r"[A-Za-z]\d[A-Za-z][ -]?\d[A-Za-z]\d", city):
        city = None  # postal code entered in the city field; redact
    row = {
        "company": (rec.get("CompanyName") or "").strip() or None,
        "city": city,
        "province_state": (rec.get("ProvinceState") or "").strip() or None,
        "country": (rec.get("Country") or "").strip() or None,
    }
    if amount_key:
        raw = strip_tags(rec.get(amount_key) or "")
        amounts = parse_amounts(raw)
        if not amounts and raw and \
                re.fullmatch(r"[\d,]+(?:\.\d{1,2})?", raw.strip()):
            amounts = [float(raw.strip().replace(",", ""))]
        row["award_amount_raw"] = raw
        row["award_amount"] = amounts[0] if amounts else None
        row["award_amounts_all"] = amounts
        row["submission_name"] = (rec.get("SubmissionName") or "").strip() or None
    return row


def detail_table(page):
    """Bid Details <th>label</th><td>value</td> pairs -> {label: raw_html}."""
    out = {}
    for m in re.finditer(r"<th[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>",
                         page, re.S | re.I):
        label = strip_tags(m.group(1))
        if label:
            out[label.rstrip(":").strip()] = m.group(2)
    return out


def category_paths(raw_html):
    """Flatten the Categories tree <li> nesting into 'A > B' paths."""
    if not raw_html:
        return []
    m = re.search(r'id="divCat">(.*)', raw_html, re.S)
    frag = m.group(1) if m else raw_html
    paths, stack = [], []
    for tok in re.finditer(r"<li[^>]*>|</li>|<ul[^>]*>|</ul>|([^<]+)", frag):
        t = tok.group(0)
        if t.startswith("<li"):
            stack.append("")
        elif t == "</li>":
            if stack:
                name = stack.pop().strip()
                if name:
                    paths.append(" > ".join(
                        [s.strip() for s in stack if s.strip()] + [name]))
        elif tok.group(1) and stack:
            stack[-1] += html.unescape(tok.group(1))
    # Keep only leaf-ish paths (drop a path that is a strict prefix of another)
    return [p for p in paths
            if not any(q != p and q.startswith(p + " > ") for q in paths)]


def summary_prose(page):
    m = re.search(r"<h2>\s*(?:Awarded Summary|Bid Summary)\s*</h2>\s*"
                  r"(.*?)(?=<div id=\"pnlAwarded_Container\"|<h2>)",
                  page, re.S | re.I)
    if not m:
        return None
    text = scrub_prose(strip_tags(m.group(1)))
    if text:
        text = re.sub(r"^(?:Awarded Summary|Bid Summary)\s*\n?", "",
                      text).strip()
    return text if text and len(text) > 2 else None


def parse_detail(page):
    table = detail_table(page)
    get = lambda label: scrub_prose(strip_tags(table.get(label) or "")) \
        if label in table else None
    awarded_store = embedded_store(page, "Awarded")
    submitted_store = embedded_store(page, "Submitted")
    summary = summary_prose(page)
    summary_amounts = parse_amounts(summary)
    tax = None
    if summary:
        m = re.search(r"((?:excluding|including|plus|subject to)[^.]{0,60}tax[^.]*)",
                      summary, re.I)
        if m:
            tax = m.group(1).strip()
    awarded = [vendor_row(r, "Value") for r in (awarded_store or [])]
    summary_vendor = None
    if summary and not awarded:
        # "... awarded ... to X for/to <verb>/on behalf of/, a ...";
        # purpose "for" is lowercase in the prose, company names may
        # contain capital "For" (Center For Trauma Informed Practices).
        term = (r"(?=\s+(?:(?-i:for)\s|to\s+[a-z]|in the amount|"
                r"at a\s|with a\s|on behalf of\b)|,\s+(?:a|an)\s)")
        m = re.search(r"awarded[^.]{0,100}?\bto\s+(.+?)" + term,
                      summary, re.I) or \
            re.search(r"procurement\s+to\s+(.+?)" + term, summary, re.I) or \
            re.search(r"has awarded\s+(?!(?:a|an|the|non)\b)(.+?)" + term,
                      summary, re.I)
        if m:
            cand = re.sub(r"^the\s+", "", m.group(1).strip(" ,;"))
            if 2 < len(cand) <= 140 and "$" not in cand and \
                    "value of" not in cand.lower():
                summary_vendor = cand
    summary_currency = None
    if summary and summary_amounts:
        summary_currency = "USD" if re.search(
            r"\bUSD\b|USD\s*\$|\$\s*[\d,]+(?:\.\d+)?\s*\(?USD",
            summary) else "CAD"
    return {
        "classification": get("Bid Classification"),
        "bid_type": get("Bid Type"),
        "bid_number_detail": get("Bid Number"),
        "bid_name_detail": get("Bid Name"),
        "status_detail": get("Bid Status"),
        "date_awarded_raw": get("Bid Awarded Date"),
        "date_closing_detail_raw": get("Bid Closing Date"),
        "question_deadline_raw": get("Question Deadline"),
        "duration_months": get("Duration in months"),
        "description_detail": get("Description"),
        "limited_solicitation_justification":
            get("Circumstances Justifying the use of Limited "
                "Solicitation Process"),
        "trade_agreements": (lambda v: v.replace("Show Trade Agreements [+]",
                                                 "").strip() or None)(
            get("Trade Agreements") or "") if "Trade Agreements" in table else None,
        "categories": category_paths(table.get("Categories") or ""),
        "awarded_summary": summary,
        "awarded_summary_amount": summary_amounts[0] if summary_amounts else None,
        "awarded_summary_amounts_all": summary_amounts,
        "awarded_summary_tax_treatment": tax,
        "awarded_summary_vendor": summary_vendor,
        "awarded_summary_currency": summary_currency,
        "awarded_vendors": awarded,
        "submitted_vendors": [vendor_row(r) for r in (submitted_store or [])],
        "awarded_store_present": awarded_store is not None,
        "login_wall_sections": page.count(LOGIN_WALL),
    }


# --------------------------------------------------------------------------
# Row assembly
# --------------------------------------------------------------------------

def ms_date(v):
    if not v:
        return None
    m = re.search(r"/Date\((-?\d+)\)/", str(v))
    if not m:
        return None
    dt = datetime.datetime.fromtimestamp(int(m.group(1)) / 1000,
                                         datetime.timezone.utc)
    return dt.isoformat().replace("+00:00", "Z")


def parse_display_date(s):
    if not s:
        return None
    s = re.sub(r"\s*\([A-Z]{3,4}\)\s*$", "", s).strip()
    for fmt in ("%a %b %d, %Y %I:%M:%S %p", "%a %b %d, %Y %I:%M %p",
                "%a %b %d, %Y"):
        try:
            return datetime.datetime.strptime(s, fmt).date().isoformat() \
                if "H" not in fmt and "%I" not in fmt else \
                datetime.datetime.strptime(s, fmt).isoformat()
        except ValueError:
            continue
    return None


BID_NUMBER_RE = re.compile(
    r"^([A-Z]{1,5}(?:\s*[A-Z]{1,3})?\s*\d{2,4}-\d{3,5}[A-Z]?\d?(?:-\d)?)\b")


def build_row(item, detail, detail_error):
    title = (item.get("Title") or "").strip()
    m = BID_NUMBER_RE.match(title)
    bid_number = m.group(1).strip() if m else None
    bid_name = title
    if bid_number and title[len(m.group(1)):].lstrip().startswith("-"):
        bid_name = title[len(m.group(1)):].lstrip()[1:].strip()
    row = {
        "bid_number": bid_number,
        "title": title,
        "bid_name": bid_name,
        "status": item.get("Status"),
        "scope": item.get("Scope"),
        "tender_id": item.get("Id"),
        "detail_url": f"{BASE}{HOME_PATH}/Tender/Detail/{item.get('Id')}/",
        "date_available": ms_date(item.get("DateAvailable")),
        "date_available_display": item.get("DateAvailableDisplay") or None,
        "date_closing": ms_date(item.get("DateClosing")),
        "date_closing_display": item.get("DateClosingDisplay") or None,
        "date_planned_issue": ms_date(item.get("DatePlannedIssue")),
        "description": scrub_prose(strip_tags(item.get("Description") or "")),
        "submitted_count_list": item.get("Submitted"),
        "plan_takers_count_list": item.get("PlanTakers"),
        "documents_count_list": item.get("Documents"),
        "addenda_count_list": item.get("Addendums"),
        "detail_fetched": detail is not None,
        "detail_error": detail_error,
    }
    if detail:
        d = dict(detail)
        row["bid_number"] = d.pop("bid_number_detail") or bid_number
        row["bid_name"] = d.pop("bid_name_detail") or bid_name
        row["date_awarded"] = parse_display_date(d.get("date_awarded_raw"))
        # Amount rollup: table first, summary prose as fallback.
        table_amounts = [v["award_amount"] for v in d["awarded_vendors"]
                         if v.get("award_amount") is not None]
        row.update(d)
        row["award_amount_total_table"] = (
            round(sum(table_amounts), 2) if table_amounts else None)
        row["award_amount"] = (
            row["award_amount_total_table"]
            if row["award_amount_total_table"] is not None
            else d.get("awarded_summary_amount"))
        row["award_amount_source"] = (
            "awarded_vendors_table" if table_amounts else
            "awarded_summary_prose" if d.get("awarded_summary_amount") is not None
            else None)
        row["awarded_vendor_names"] = [v["company"] for v in d["awarded_vendors"]
                                       if v.get("company")]
        if not row["awarded_vendor_names"] and d.get("awarded_summary_vendor"):
            row["awarded_vendor_names"] = [d["awarded_summary_vendor"]]
    return row


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh-list", action="store_true")
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--list-only", action="store_true")
    ap.add_argument("--retry-errors", action="store_true")
    ap.add_argument("--limit-details", type=int, default=None)
    ap.add_argument("--min-interval", type=float, default=0.55)
    args = ap.parse_args()

    CACHE.mkdir(parents=True, exist_ok=True)
    DETAIL_CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / ".gitignore").write_text("*\n!.gitignore\n")

    fetcher = Fetcher(args.min_interval)
    stop_reason = None
    items, total = [], None
    try:
        if args.parse_only:
            # Rebuild list from cache files only.
            start = 0
            while (CACHE / f"search_all_start{start}.json").exists():
                payload = json.loads(
                    (CACHE / f"search_all_start{start}.json").read_text())
                total = payload["total"]
                items.extend(payload["data"])
                start += 100
            print(f"parse-only: {len(items)} list rows from cache, "
                  f"total={total}", flush=True)
        else:
            items, total = fetch_list(fetcher, refresh=args.refresh_list)
    except StopCrawl as e:
        stop_reason = str(e)
        print(f"STOP (list): {stop_reason}", flush=True)

    by_status = collections.Counter(i.get("Status") for i in items)
    print(f"list rows={len(items)} total_reported={total} "
          f"by_status={dict(by_status)}", flush=True)
    if args.list_only:
        prefixes = collections.Counter()
        for i in items:
            m = BID_NUMBER_RE.match((i.get("Title") or "").strip())
            prefixes[m.group(1).split()[0] if m else "(no match)"] += 1
        print("bid-number prefixes:", dict(prefixes), flush=True)
        for i in items:
            if not BID_NUMBER_RE.match((i.get("Title") or "").strip()):
                print("  no bid-number match:", i.get("Title"), flush=True)
        return 0

    awarded_items = [i for i in items if i.get("Status") == "Awarded"]
    if args.limit_details is not None:
        awarded_items = awarded_items[:args.limit_details]
    fetched = cached = errors = 0
    if stop_reason is None and not args.parse_only:
        for n, item in enumerate(awarded_items, 1):
            tid = item["Id"]
            html_file = DETAIL_CACHE / f"{tid}.html"
            err_file = DETAIL_CACHE / f"{tid}.error.json"
            if html_file.exists() and html_file.stat().st_size > 0:
                cached += 1
                continue
            if err_file.exists() and not args.retry_errors:
                errors += 1
                continue
            url = f"{BASE}{HOME_PATH}/Tender/Detail/{tid}/"
            try:
                status, final, body = fetcher.fetch(
                    url, what=f"detail {item.get('Title')}")
            except StopCrawl as e:
                stop_reason = str(e)
                print(f"STOP (detail {n}/{len(awarded_items)}): "
                      f"{stop_reason}", flush=True)
                break
            if status != 200 or "/Login/" in final or \
                    "Bid Number" not in body:
                err = {"tender_id": tid, "title": item.get("Title"),
                       "url": url, "status": status, "final_url": final,
                       "body_snippet": re.sub(r"\s+", " ", body)[:500],
                       "recorded_utc": datetime.datetime.now(
                           datetime.timezone.utc).isoformat()}
                err_file.write_text(json.dumps(err, indent=2))
                fetcher.blockers.append(err)
                errors += 1
                print(f"  detail error HTTP {status} final={final} "
                      f"{item.get('Title')}", flush=True)
                continue
            html_file.write_text(body)
            if err_file.exists():
                err_file.unlink()
            fetched += 1
            if n % 50 == 0 or n == len(awarded_items):
                print(f"details {n}/{len(awarded_items)} "
                      f"fetched={fetched} cached={cached} errors={errors}",
                      flush=True)

    # Build rows for every list item; enrich awarded from cache.
    rows = []
    for item in items:
        detail, detail_error = None, None
        if item.get("Status") == "Awarded":
            html_file = DETAIL_CACHE / f"{item['Id']}.html"
            err_file = DETAIL_CACHE / f"{item['Id']}.error.json"
            if html_file.exists() and html_file.stat().st_size > 0:
                detail = parse_detail(html_file.read_text(errors="replace"))
            elif err_file.exists():
                detail_error = json.loads(err_file.read_text())
            else:
                detail_error = {"error": "detail not fetched (crawl stopped "
                                         "or limited before reaching it)"}
        rows.append(build_row(item, detail, detail_error))

    rows.sort(key=lambda r: (r.get("date_closing") or "", r.get("title") or ""),
              reverse=True)
    jsonl_path = OUT / "bids-tenders.jsonl"
    with jsonl_path.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    write_md(rows, total, by_status, fetcher, stop_reason,
             fetched, cached, errors, args)
    print(f"wrote {jsonl_path} rows={len(rows)}; requests={fetcher.requests} "
          f"fetched={fetched} cached={cached} errors={errors} "
          f"stop={stop_reason}", flush=True)
    return 0


def write_md(rows, total, by_status, fetcher, stop_reason,
             fetched, cached, errors, args):
    awarded = [r for r in rows if r["status"] == "Awarded"]
    with_detail = [r for r in awarded if r["detail_fetched"]]
    with_vendor = [r for r in awarded if r.get("awarded_vendor_names")]
    with_amount = [r for r in awarded if r.get("award_amount") is not None]
    with_both = [r for r in awarded
                 if r.get("awarded_vendor_names")
                 and r.get("award_amount") is not None]
    summary_only = [r for r in awarded
                    if r.get("award_amount_source") == "awarded_summary_prose"]
    neither = [r for r in awarded if not r.get("awarded_vendor_names")
               and r.get("award_amount") is None]
    multi = [r for r in awarded if len(r.get("awarded_vendors") or []) > 1]
    usd_rows = [r for r in with_amount
                if r.get("award_amount_source") == "awarded_summary_prose"
                and r.get("awarded_summary_currency") == "USD"]
    total_awarded = sum(r["award_amount"] for r in with_amount
                        if r not in usd_rows)
    total_usd = sum(r["award_amount"] for r in usd_rows)
    vendor_totals = collections.Counter()
    vendor_counts = collections.Counter()
    for r in awarded:
        for v in r.get("awarded_vendors") or []:
            if v.get("company"):
                vendor_counts[v["company"]] += 1
                if v.get("award_amount") is not None:
                    vendor_totals[v["company"]] += v["award_amount"]
        if not r.get("awarded_vendors") and r.get("awarded_summary_vendor"):
            vendor_counts[r["awarded_summary_vendor"]] += 1
            if r.get("awarded_summary_amount") is not None:
                vendor_totals[r["awarded_summary_vendor"]] += \
                    r["awarded_summary_amount"]
    cache_files = list(CACHE.rglob("*"))
    cache_bytes = sum(p.stat().st_size for p in cache_files if p.is_file())
    detail_files = list(DETAIL_CACHE.glob("*.html"))
    now = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%d %H:%M UTC")
    pct = lambda n, d: f"{n}/{d} ({100 * n / d:.1f}%)" if d else f"{n}/0"

    lines = []
    lines.append("# Saskatoon bids&tenders — public crawl")
    lines.append("")
    lines.append(f"Generated {now} by `corpus/crawl_bids.py` "
                 f"(public, unauthenticated; no login attempted).")
    lines.append("")
    lines.append("## Source and method")
    lines.append("")
    lines.append(f"- List: `{LIST_URL}` — the page's own search endpoint "
                 f"`POST {HOME_PATH}/Tender/Search/{{nodeId}}` "
                 f"(status=all, limit=100/page), anonymous session + the "
                 f"page's anti-forgery token.")
    lines.append("- Awarded details: "
                 f"`{HOME_PATH}/Tender/Detail/{{guid}}/` — vendor tables are "
                 "embedded ExtJS JSON stores in the public HTML; some "
                 "tenders add an \"Awarded Summary\" prose amount.")
    lines.append(f"- Etiquette: User-Agent `{UA}`; "
                 f">={args.min_interval}s between request starts "
                 f"(<2 req/s); backoff on 429/5xx; hard stop on 403 / "
                 f"login redirect / bot challenge.")
    if args.parse_only:
        lines.append("- This summary was rebuilt from the raw cache "
                     "(`--parse-only`, no network requests); the cache "
                     "holds every fetched list/detail response, so the "
                     "counts below are the crawl's counts.")
    else:
        lines.append(f"- Requests this run: {fetcher.requests} "
                     f"(details fetched {fetched}, from cache {cached}, "
                     f"errors {errors}).")
    lines.append(f"- Cache: `corpus/bids-cache/` "
                 f"({len(detail_files)} detail HTML files, "
                 f"{cache_bytes / 1e6:.1f} MB total; gitignored, not "
                 f"committed). Re-running resumes from cache; "
                 f"`--parse-only` rebuilds outputs with no network.")
    lines.append("- Redaction: contact person, email, street address and "
                 "postal code fields are dropped (company + "
                 "city/province/country only); prose is scrubbed of "
                 "emails, phone numbers and postal codes. Purchasing "
                 "representatives are not recorded.")
    lines.append("")
    lines.append("## Counts")
    lines.append("")
    lines.append(f"- List rows enumerated: **{len(rows)}** "
                 f"(endpoint reported total {total}; browser notes "
                 f"2026-12-16: 941 total / 783 awarded).")
    for status, n in sorted(by_status.items(), key=lambda kv: -kv[1]):
        lines.append(f"  - {status}: {n}")
    lines.append(f"- Awarded detail pages parsed: "
                 f"{pct(len(with_detail), len(awarded))} of awarded.")
    lines.append("")
    lines.append("## Awarded vendor / amount parse rates")
    lines.append("")
    lines.append(f"- Awarded vendor named (table, else summary prose): "
                 f"{pct(len(with_vendor), len(awarded))}")
    lines.append(f"- Award amount parsed (table, else summary prose): "
                 f"{pct(len(with_amount), len(awarded))}")
    lines.append(f"- Both vendor and amount: {pct(len(with_both), len(awarded))}")
    lines.append(f"- Amount only from summary prose (no table amount): "
                 f"{len(summary_only)}")
    lines.append(f"- Neither vendor nor amount: {len(neither)}")
    lines.append(f"- Multiple awarded vendors: {len(multi)}")
    lines.append(f"- Sum of parsed award amounts: "
                 f"${total_awarded:,.2f} CAD (first amount per "
                 f"vendor-table entry, else summary amount; tax "
                 f"treatment varies and is recorded per row where "
                 f"stated — treat as a floor, not audited spend), plus "
                 f"${total_usd:,.2f} USD across {len(usd_rows)} "
                 f"summary-prose awards stated in USD "
                 f"(`awarded_summary_currency`).")
    lines.append("")
    lines.append("### Top awarded vendors by parsed total")
    lines.append("")
    lines.append("| Vendor | Awards | Parsed total |")
    lines.append("|---|---|---|")
    for company, amt in vendor_totals.most_common(20):
        lines.append(f"| {company} | {vendor_counts[company]} | "
                     f"${amt:,.2f} |")
    lines.append("")
    lines.append("### Awarded by classification / bid type")
    lines.append("")
    for key in ("classification", "bid_type"):
        counts = collections.Counter(r.get(key) or "(none)"
                                     for r in with_detail)
        lines.append(f"- {key}: " + ", ".join(
            f"{k} {v}" for k, v in counts.most_common()))
    dates = sorted(r["date_awarded"] for r in with_detail
                   if r.get("date_awarded"))
    if dates:
        lines.append(f"- Awarded-date range parsed: {dates[0]} to {dates[-1]} "
                     f"({len(dates)} rows).")
    lines.append("")
    lines.append("## Blockers / login walls")
    lines.append("")
    if stop_reason:
        lines.append(f"- **Crawl stopped:** {stop_reason}")
    else:
        lines.append("- No 429/403/login-redirect/bot-challenge blocker "
                     "stopped this crawl.")
    for b in fetcher.blockers:
        lines.append(f"- Blocker: `{json.dumps(b, ensure_ascii=False)[:600]}`")
    wall_rows = [r for r in with_detail if r.get("login_wall_sections")]
    lines.append(f"- Detail pages still show login-gated sections "
                 f"({len(wall_rows)}/{len(with_detail)} awarded pages, "
                 f"verbatim notice): \"{LOGIN_WALL}\" "
                 f"Those sections (e.g. plan takers / documents / "
                 f"addenda / meetings, depending on the tender) were not "
                 f"fetched; the bid details, awarded table and submitted "
                 f"companies on the same page are public.")
    lines.append("")
    lines.append("## Caveats")
    lines.append("")
    lines.append("- One JSONL row per list tender (all statuses); only "
                 "Awarded rows are enriched from detail pages, so "
                 "classification / awarded date / vendors are null for "
                 "Open/Closed/Cancelled/Terminated rows.")
    lines.append("- `award_amount` is the sum of the first dollar amount "
                 "in each awarded-vendor table entry, falling back to "
                 "the first amount in the Awarded Summary prose "
                 "(`award_amount_source` says which; "
                 "`award_amounts_all` / `awarded_summary_amounts_all` "
                 "keep every amount found). Multi-year / unit-price / "
                 "tax-inclusive vs tax-exclusive values are as published.")
    lines.append("- Non-standard (NS) awards often have an empty vendor "
                 "table (\"No Awarded Vendors\") with the amount only in "
                 "summary prose; `awarded_summary_vendor` is "
                 "regex-extracted from that prose (\"awarded ... to X "
                 "for ...\") and should be checked against "
                 "`awarded_summary` before quoting — a few source "
                 "summaries truncate or garble the vendor name.")
    lines.append("- Bid number is the human-stable ID; `tender_id` is the "
                 "list GUID, which worked directly for public detail "
                 "pages in this crawl.")
    lines.append("- The 2026-12-16 browser-notes examples do not match the "
                 "public detail pages: RFQ 26-0472 shows Rollins Machinery "
                 "Limited, $489,784.00 (notes: Fer-Marc, $1,075,300; "
                 "Fer-Marc is a submitted bidder there) and RFQ 26-0500 "
                 "shows Fer-Marc Equipment Ltd., $263,230.08 (notes: "
                 "Cubex, $1,074,060). This crawl records the public "
                 "detail pages as published.")
    lines.append("- Categories are as published and are sometimes very "
                 "broad (whole taxonomy branches selected).")
    lines.append("- Rows with a vendor but no amount are mostly qualified-"
                 "supplier rosters / standing offers / call-out rankings "
                 "whose published Value is empty, \"--\", \"sealed\" or a "
                 "call-out rank; no amount is published for them.")
    lines.append("- Four bid numbers appear twice in the list (an Awarded "
                 "original plus a Closed/Open ongoing-intake or reissue "
                 "with the same number, e.g. RFSQ 25-0315); `tender_id` "
                 "is unique per row.")
    lines.append("")
    lines.append("## Files")
    lines.append("")
    lines.append("- `corpus/bids-tenders.jsonl` — one row per tender.")
    lines.append("- `corpus/bids-tenders.md` — this summary.")
    lines.append("- `corpus/crawl_bids.py` — crawler (resumable).")
    lines.append("- `corpus/bids-cache/` — raw HTML/JSON cache "
                 "(gitignored, not committed).")
    lines.append("")
    (OUT / "bids-tenders.md").write_text("\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
