#!/usr/bin/env python3
"""Scrape public council / city contact details from saskatoon.ca.

Reads the member list from ../people.json (repo root), then fetches each
member's source_url plus a small set of city contact pages, extracting
only what is published in the page's main content (footer phone numbers
are collected separately as general contacts, so they are never
misattributed to a member).

Output: corpus/contacts.json (next to this script).

Politeness: identifiable User-Agent, sequential requests, >=0.55s
between requests (~1.8 req/s max). Public HTML only; no form is
submitted and no login is used. Standard library only.
"""

import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

USER_AGENT = (
    "CityBrain-Contacts-Scraper/1.0 "
    "(City Brain research corpus; public saskatoon.ca pages; ~2 req/s max)"
)
REQUEST_DELAY_S = 0.55  # sequential => under 2 requests/second
BASE = "https://www.saskatoon.ca"

CONTACT_US_URL = f"{BASE}/city-hall/send-comments-concerns-city/contact-us"
SUBMIT_LETTER_URL = f"{BASE}/submit-letterrequest-speak-council-and-committees"
CONTACT_BY_PHONE_URL = (
    f"{BASE}/services-residents/connect-your-city/contact-us-phone"
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_TEXT_RE = re.compile(
    r"(?:1[- \u2011])?\d{3}[- \u2011]\d{3}[- \u2011]\d{4}|\d{10}"
)

_last_request_at = 0.0


def fetch(url):
    """GET url politely; return (final_url, html_text)."""
    global _last_request_at
    wait = REQUEST_DELAY_S - (time.monotonic() - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = resp.read().decode("utf-8", "ignore")
        final_url = resp.geturl()
    _last_request_at = time.monotonic()
    print(f"  fetched {final_url} ({len(body)} bytes)", file=sys.stderr)
    return final_url, body


def main_region(page_html):
    """Slice out the <main id=\"main-content\"> region, excluding nav/footer."""
    start = page_html.find('id="main-content"')
    if start == -1:
        return page_html
    region = page_html[start:]
    for marker in ("</main>", "<footer"):
        end = region.find(marker)
        if end != -1:
            region = region[:end]
            break
    return region


def footer_region(page_html):
    m = re.search(r"<footer.*?</footer>", page_html, re.S | re.I)
    return m.group(0) if m else ""


def to_text(fragment):
    fragment = re.sub(
        r"<script.*?</script>|<style.*?</style>", " ", fragment,
        flags=re.S | re.I,
    )
    text = html.unescape(re.sub(r"<[^>]+>", " ", fragment))
    return re.sub(r"\s+", " ", text).strip()


def links(fragment):
    """Return [(href, link_text)] for anchors in fragment."""
    out = []
    for href, inner in re.findall(
        r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', fragment, re.S | re.I
    ):
        out.append((html.unescape(href).strip(), to_text(inner)))
    return out


def format_phone(raw):
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits.startswith("1"):
        return f"1-{digits[1:4]}-{digits[4:7]}-{digits[7:]}"
    if len(digits) == 10:
        return f"{digits[0:3]}-{digits[3:6]}-{digits[6:]}"
    return raw.strip()


def extract_emails(fragment):
    emails = []
    for href, _ in links(fragment):
        if href.lower().startswith("mailto:"):
            addr = href[7:].split("?")[0].strip().lower()
            if addr and addr not in emails:
                emails.append(addr)
    for addr in EMAIL_RE.findall(to_text(fragment)):
        addr = addr.lower()
        if addr not in emails:
            emails.append(addr)
    return emails


def extract_phones(fragment):
    """Phones from tel: links in fragment: [(formatted, as_published)]."""
    phones = []
    for href, text in links(fragment):
        if href.lower().startswith("tel:"):
            raw = href[4:].strip()
            formatted = format_phone(raw)
            published = text if text else raw
            if formatted not in [p[0] for p in phones]:
                phones.append((formatted, published))
    return phones


def find_form_link(fragment, page_url, label_keywords):
    """First main-content link whose text matches a keyword and looks
    like a contact form (online-services / form path)."""
    for href, text in links(fragment):
        low_text, low_href = text.lower(), href.lower()
        if any(k in low_text for k in label_keywords) and (
            "online-services" in low_href or "form" in low_href
        ):
            return urljoin(page_url, href), text
    return None, None


def scrape_member(member):
    source_url = member["source_url"]
    final_url, page = fetch(source_url)
    main = main_region(page)
    text = to_text(main)

    emails = extract_emails(main)
    phones = extract_phones(main)
    form_url, form_label = find_form_link(
        main, final_url, ["contact form", "contact the mayor"]
    )

    contact_page_url = None
    if form_url is None:
        # Mayor's office page links to a "Contact the Mayor" page, which
        # in turn links to the actual form. Follow that one hop.
        for href, link_text in links(main):
            if "contact the mayor" in link_text.lower():
                contact_page_url = urljoin(final_url, href)
                break
        if contact_page_url:
            c_final, c_page = fetch(contact_page_url)
            c_main = main_region(c_page)
            form_url, form_label = find_form_link(
                c_main, c_final, ["contact the mayor", "contact form"]
            )
            for addr in extract_emails(c_main):
                if addr not in emails:
                    emails.append(addr)
            for phone in extract_phones(c_main):
                if phone[0] not in [p[0] for p in phones]:
                    phones.append(phone)

    heading = None
    if member.get("ward") is not None:
        expected_heading = f"Ward {member['ward']} Councillor: {member['name']}"
        if expected_heading in text:
            heading = expected_heading

    address_match = re.search(
        r"(Office of the Mayor\s+222 Third Avenue North\s+Saskatoon,\s*SK\s*S7K 0J5)",
        text,
    )

    form_only = not emails and form_url is not None
    notes = []
    if form_only:
        notes.append(
            "No public email address published on the source page; "
            "written contact is via the contact form (phone also published)."
        )
    if member.get("role") == "Councillor" and form_url:
        notes.append("Contact form URL is shared by all ward councillor pages.")
    if contact_page_url:
        notes.append("Form link found on the linked Contact the Mayor page.")

    return {
        "name": member["name"],
        "role": member.get("role"),
        "ward": member.get("ward"),
        "email": emails[0] if emails else None,
        "emails": emails,
        "phone": phones[0][0] if phones else None,
        "phones": [p[0] for p in phones],
        "phone_as_published": phones[0][1] if phones else None,
        "contact_form_url": form_url,
        "contact_form_label": form_label,
        "contact_page_url": contact_page_url,
        "form_only": form_only,
        "no_public_email": not emails,
        "mailing_address": address_match.group(1) if address_match else None,
        "source_url": source_url,
        "source_heading": heading,
        "name_found_on_source_page": member["name"] in text,
        "notes": notes,
    }


def scrape_general_contacts():
    general = []

    # 1. General Contact Us page: embedded online form + City Hall address.
    final_url, page = fetch(CONTACT_US_URL)
    main = main_region(page)
    text = to_text(main)
    address_match = re.search(
        r"(City Hall\s+222\s*-\s*3rd Avenue North\s+Saskatoon\s+SK\s+S7K 0J5)",
        text,
    )
    general.append({
        "name": "City of Saskatoon — Contact Us (general)",
        "role": "General city contact / service requests",
        "email": (extract_emails(main) or [None])[0],
        "phone": None,
        "contact_form_url": final_url,
        "contact_form_label": "Contact Us Online form (embedded on this page)",
        "form_only": not extract_emails(main),
        "no_public_email": not extract_emails(main),
        "mailing_address": address_match.group(1) if address_match else None,
        "source_url": CONTACT_US_URL,
        "notes": [
            "Page states: use the Contact Us Online form for a service "
            "request, comment, or information on a City service."
        ],
    })

    # 2. Footer phone directory on the same page (general numbers only;
    #    kept out of member records).
    footer_text = to_text(footer_region(page))
    phone_us = footer_text.split("Phone Us", 1)
    if len(phone_us) == 2:
        segment = phone_us[1].split("Can't find the number")[0]
        parts = PHONE_TEXT_RE.split(segment)
        numbers = PHONE_TEXT_RE.findall(segment)
        for label_raw, number in zip(parts, numbers):
            label = label_raw.strip(" .,-")
            if not label:
                continue
            general.append({
                "name": label,
                "role": "General city phone (site footer directory)",
                "email": None,
                "phone": format_phone(number),
                "contact_form_url": None,
                "contact_form_label": None,
                "form_only": False,
                "no_public_email": True,
                "mailing_address": None,
                "source_url": CONTACT_US_URL,
                "notes": ["Label and number as published in the saskatoon.ca footer."],
            })

    # 3. City Clerk's Office, from the submit-a-letter page (linked from
    #    Contact Us): the Clerk reviews Council/Committee submissions.
    final_url, page = fetch(SUBMIT_LETTER_URL)
    main = main_region(page)
    text = to_text(main)
    emails = extract_emails(main)
    clerk_phone = None
    m = re.search(
        r"City Clerk[’']s Office:\s*Phone:\s*([0-9]{3}[- \u2011][0-9]{3}[- \u2011][0-9]{4})",
        text,
    )
    if m:
        clerk_phone = format_phone(m.group(1))
    general.append({
        "name": "City Clerk's Office",
        "role": "City Clerk (Council and Committee submissions)",
        "email": emails[0] if emails else None,
        "phone": clerk_phone,
        "contact_form_url": final_url,
        "contact_form_label": (
            "Submit a Letter/Request to Speak to Council and Committees "
            "(embedded form; reviewed by the City Clerk)"
        ),
        "form_only": False,
        "no_public_email": not emails,
        "mailing_address": None,
        "source_url": SUBMIT_LETTER_URL,
        "notes": [
            "Page states the City Clerk reviews submissions and sends "
            "them to the correct Council or Committee."
        ],
    })

    # 4. City Hall Information Line, from the contact-by-phone page.
    final_url, page = fetch(CONTACT_BY_PHONE_URL)
    text = to_text(main_region(page))
    m = re.search(
        r"City Hall Information Line[^0-9]*([0-9]{3}[- \u2011][0-9]{3}[- \u2011][0-9]{4})",
        text,
    )
    if m:
        general.append({
            "name": "City Hall Information Line",
            "role": "General city phone directory help",
            "email": None,
            "phone": format_phone(m.group(1)),
            "contact_form_url": None,
            "contact_form_label": None,
            "form_only": False,
            "no_public_email": True,
            "mailing_address": None,
            "source_url": CONTACT_BY_PHONE_URL,
            "notes": [],
        })

    return general


def main():
    corpus_dir = Path(__file__).resolve().parent
    repo_root = corpus_dir.parent
    people = json.loads((repo_root / "people.json").read_text(encoding="utf-8"))
    members_in = people["members"]
    print(f"people.json members: {len(members_in)}", file=sys.stderr)

    members = [scrape_member(m) for m in members_in]
    general = scrape_general_contacts()

    scraped_names = [m["name"] for m in members]
    expected_names = [m["name"] for m in members_in]
    verification = {
        "people_json_member_count": len(expected_names),
        "scraped_member_count": len(scraped_names),
        "missing_members": [n for n in expected_names if n not in scraped_names],
        "unexpected_members": [n for n in scraped_names if n not in expected_names],
        "members_name_not_found_on_source_page": [
            m["name"] for m in members if not m["name_found_on_source_page"]
        ],
        "members_without_phone": [m["name"] for m in members if not m["phone"]],
        "members_without_contact_form": [
            m["name"] for m in members if not m["contact_form_url"]
        ],
        "form_only_members_no_public_email": [
            m["name"] for m in members if m["form_only"]
        ],
    }

    dataset = {
        "scraped_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": "Public HTML pages on https://www.saskatoon.ca",
        "member_list_source": "people.json (repo root)",
        "user_agent": USER_AGENT,
        "rate_limit": "Sequential requests, >=0.55s apart (~1.8 req/s max)",
        "notes": [
            "Member email/phone/form extracted from the main content of each "
            "member's source_url only; site-footer general numbers are in "
            "general_contacts, never attributed to a member.",
            "form_only=true means no public email address is published and "
            "written contact is via the contact form; a phone number may "
            "still be published.",
            "phone is normalized to NNN-NNN-NNNN; phone_as_published keeps "
            "the exact link text from the page.",
        ],
        "members": members,
        "general_contacts": general,
        "verification": verification,
    }

    out_path = corpus_dir / "contacts.json"
    out_path.write_text(
        json.dumps(dataset, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {out_path}", file=sys.stderr)
    print(json.dumps(verification, indent=2))


if __name__ == "__main__":
    main()
