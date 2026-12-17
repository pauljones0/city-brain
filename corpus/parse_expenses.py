#!/usr/bin/env python3
"""Parse Saskatoon CCRA 2025 council expenses into corpus/expenses.json.

Source: corpus/ccra_expenses_2025.pdf + corpus/ccra_expenses_2025.txt
(2025 Communications Allowance final report, submitted to Governance and
Priorities Committee 2026-02-11; Appendix 1 = Mayor, Appendix 2 = Councillors).

Why the PDF: the .txt is plain `pdftotext` output, which groups each page by
column -- payment dates, descriptions and amounts land in separate blocks and
interleave across members on shared pages, so row alignment is lost. The
parser therefore runs `pdftotext -layout` on the same PDF to recover rows,
then cross-checks every parsed description and amount against the .txt, and
asserts that line items sum to each member's reported total, that councillor
totals sum to the reported Appendix 2 total, and that by-month / by-category
breakdowns reconcile. Any mismatch aborts instead of writing bad data.

Categories are NOT in the source. `category_derived` is a keyword heuristic
(see CATEGORY_RULES) for rough grouping only; descriptions are preserved
verbatim so anyone can re-categorise. Months are payment-date months, not
service periods (many items are posted 31-Dec as year-end catch-ups).
Amounts are as printed ($, presumed CAD; the report does not state currency).
"""
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

CORPUS = Path(__file__).resolve().parent
PDF = CORPUS / "ccra_expenses_2025.pdf"
TXT = CORPUS / "ccra_expenses_2025.txt"
OUT = CORPUS / "expenses.json"
YEAR = 2025
MONTHS = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}

# Ordered keyword rules on the lowercased description; first match wins.
CATEGORY_RULES = [
    ("payroll_and_staff_support",
     ["payroll", "administrative support", "social media & communication management"]),
    ("advertising_and_promotion",
     ["advertising", "advertisement", "facebook advertising", "rink board",
      "banner stand", "pull up banner"]),
    ("publications",
     ["globe & mail"]),
    ("gifts_and_community_support",
     ["gift cards", "chocolates", "flower arrangements", "christmas hampers"]),
    ("hospitality_meetings_and_venue",
     ["venue rental", "hall rental", "room rental", "catering", "refreshments",
      "restaurant", "tim hortons", "coffee with your councillor", "town hall",
      "meet your councillor", "santa claus parade"]),
    ("website_software_and_subscriptions",
     ["website", "domain", "hosting", "subscription", "software", "canva",
      "mail chimp", "mailchimp", "email marketing", "ez texting", "gmass",
      "calendarbridge", "dropbox", "zoom", "adobe", "google workspace",
      "nationbuilder", "siteground", "squarespace", "insight hosting",
      "red block media", "contrast software", "content360", "videoexpress",
      "cyberimpact", "survey monkey", "capcut", "social media management",
      "gsuite", "web design", "blog"]),
    ("events_tickets_and_sponsorships",
     ["gala", "dinner", "luncheon", "banquet", "feast", "breakfast", "forum",
      "harvest fest", "cabaret", "music show", "may day show", "vendor registration",
      "sponsorship", "golf", "hockey", "champions for change", "women of distinction",
      "empowher", "budget debrief", "state of the city with mayor", "membership fee",
      "annual membership", "lightly grilled", "greek gourmet", "trans day of visibility",
      "communities that thrive", "bank of canada", "fireside chat"]),
    ("printing_mailouts_and_delivery",
     ["newsletter", "calendar card", "mail out", "post cards", "canada post",
      "cosmo industries", "globe printers", "stamps"]),
    ("professional_and_contract_services",
     ["consulting", "video production", "direction and production", "photography",
      "banner design", "state of the city video"]),
]

ITEM_RE = re.compile(
    r"^\s*(\d{1,2})-([A-Z][a-z]{2})\s{2,}(.+?)\s+\$\s+([\d,]+\.\d{2})\s*$")
MAYOR_RE = re.compile(r"^\s+Mayor\s+(.+?)\s*$")
COUNCILLOR_RE = re.compile(r"^([A-Z][A-Z' -]+),\s+([A-Z][a-z]+)\s*$")
INDIV_TOTAL_RE = re.compile(
    r"Individual Total\s+\$\s+([\d,]+\.\d{2})\s+\$\s+([\d,]+\.\d{2})\s*$")
MAYOR_BUDGET_RE = re.compile(r"Budget 2025:\s+\$\s+([\d,]+\.\d{2})")
MAYOR_SPENT_RE = re.compile(r"Total Spent:\s+\$\s+([\d,]+\.\d{2})")
APP2_BUDGET_RE = re.compile(r"2025 Budget\s+\$\s+([\d,]+\.\d{2})\s*$")
APP2_ACTUAL_RE = re.compile(r"2025 Actual\s+\$\s+([\d,]+\.\d{2})\s*$")


def money(s):
    return Decimal(s.replace(",", ""))


def categorise(description):
    d = description.lower()
    for category, keywords in CATEGORY_RULES:
        if any(k in d for k in keywords):
            return category
    return "other_unclassified"


def vendor_of(description):
    if ":" in description:
        head = description.split(":", 1)[0].strip()
        if 0 < len(head) <= 80:
            return head
    return None


def parse_layout(text):
    members, current = [], None
    appendix2 = {}
    for line in text.splitlines():
        m = MAYOR_RE.match(line)
        if m and current is None:
            current = {"name": m.group(1), "role": "mayor", "budget": None,
                       "total_reported": None, "line_items": []}
            members.append(current)
            continue
        m = COUNCILLOR_RE.match(line)
        if m:
            name = f"{m.group(2)} {m.group(1).title()}"
            # MacDonald is printed MACDONALD; title() gives Macdonald -- fix known case
            name = name.replace("Macdonald", "MacDonald")
            current = {"name": name, "role": "councillor", "budget": None,
                       "total_reported": None, "line_items": []}
            members.append(current)
            continue
        m = ITEM_RE.match(line)
        if m and current is not None:
            day, mon, desc, amt = m.groups()
            desc = " ".join(desc.split())
            current["line_items"].append({
                "payment_date": f"{YEAR}-{MONTHS[mon]:02d}-{int(day):02d}",
                "payment_date_raw": f"{day}-{mon}",
                "description": desc,
                "vendor": vendor_of(desc),
                "category_derived": categorise(desc),
                "amount": money(amt),
            })
            continue
        m = INDIV_TOTAL_RE.search(line)
        if m and current is not None:
            current["budget"] = money(m.group(1))
            current["total_reported"] = money(m.group(2))
            continue
        m = MAYOR_BUDGET_RE.search(line)
        if m:
            members[0]["budget"] = money(m.group(1))
            continue
        m = MAYOR_SPENT_RE.search(line)
        if m:
            members[0]["total_reported"] = money(m.group(1))
            continue
        m = APP2_BUDGET_RE.search(line)
        if m:
            appendix2["budget"] = money(m.group(1))
            continue
        m = APP2_ACTUAL_RE.search(line)
        if m:
            appendix2["actual"] = money(m.group(1))
    return members, appendix2


def main():
    if not PDF.exists() or not TXT.exists():
        sys.exit(f"missing source: {PDF} / {TXT}")
    layout = subprocess.run(["pdftotext", "-layout", str(PDF), "-"],
                            capture_output=True, text=True, check=True).stdout
    plain_txt = TXT.read_text(encoding="utf-8", errors="ignore")
    # The .txt must be exactly the plain pdftotext rendering of the PDF we parse.
    plain_pdf = subprocess.run(["pdftotext", str(PDF), "-"],
                               capture_output=True, text=True, check=True).stdout
    txt_matches_pdf = plain_pdf == plain_txt

    members, appendix2 = parse_layout(layout)
    if len(members) != 11:
        sys.exit(f"expected 11 members (mayor + 10 councillors), got {len(members)}")

    # Cross-check against the .txt: every description and amount must appear there.
    norm_txt = " ".join(plain_txt.split())
    missing = []
    for mem in members:
        for item in mem["line_items"]:
            if item["description"] not in norm_txt:
                missing.append(("description", mem["name"], item["description"]))
            if f"{item['amount']:,.2f}" not in plain_txt:
                missing.append(("amount", mem["name"], str(item["amount"])))
    if missing:
        sys.exit(f"cross-check vs .txt failed: {missing[:10]}")

    def d2f(x):
        return float(x.quantize(Decimal("0.01")))

    out_members, checks = [], []
    all_by_month, all_by_category = Counter(), Counter()
    vendor_totals = defaultdict(lambda: {"total": Decimal(0), "items": 0, "members": set()})
    for mem in members:
        items = mem["line_items"]
        computed = sum((i["amount"] for i in items), Decimal(0))
        by_month = {f"{YEAR}-{m:02d}": Decimal(0) for m in range(1, 13)}
        by_category = Counter()
        for i in items:
            by_month[i["payment_date"][:7]] += i["amount"]
            by_category[i["category_derived"]] += i["amount"]
            all_by_month[i["payment_date"][:7]] += i["amount"]
            all_by_category[i["category_derived"]] += i["amount"]
            if i["vendor"]:
                v = vendor_totals[i["vendor"]]
                v["total"] += i["amount"]; v["items"] += 1; v["members"].add(mem["name"])
        diff = computed - mem["total_reported"]
        checks.append({"member": mem["name"], "line_items": len(items),
                       "total_reported": d2f(mem["total_reported"]),
                       "total_computed": d2f(computed), "difference": d2f(diff),
                       "by_month_sums_to_total": sum(by_month.values()) == computed,
                       "by_category_sums_to_total": sum(by_category.values()) == computed})
        if diff != 0:
            sys.exit(f"RECONCILIATION FAIL {mem['name']}: items {computed} != reported {mem['total_reported']}")
        out_members.append({
            "name": mem["name"], "role": mem["role"],
            "budget": d2f(mem["budget"]),
            "total_reported": d2f(mem["total_reported"]),
            "total_computed": d2f(computed),
            "budget_used_pct": round(float(computed / mem["budget"] * 100), 2),
            "line_item_count": len(items),
            "by_month": {k: d2f(v) for k, v in by_month.items()},
            "by_category_derived": {k: d2f(v) for k, v in sorted(by_category.items())},
            "line_items": [{**i, "amount": d2f(i["amount"])} for i in items],
        })

    councillors = [m for m in members if m["role"] == "councillor"]
    mayor = members[0]
    councillor_total = sum((m["total_reported"] for m in councillors), Decimal(0))
    councillor_budget = sum((m["budget"] for m in councillors), Decimal(0))
    if appendix2.get("actual") != councillor_total:
        sys.exit(f"Appendix 2 actual {appendix2.get('actual')} != sum of councillors {councillor_total}")
    if appendix2.get("budget") != councillor_budget:
        sys.exit(f"Appendix 2 budget {appendix2.get('budget')} != sum of councillor budgets {councillor_budget}")

    dataset = {
        "dataset": "Saskatoon Council Communications and Constituency Relations Allowance (CCRA) expenses",
        "year": YEAR,
        "currency": "CAD presumed; source prints $ without stating currency",
        "policy": "C01-027",
        "source": {
            "report": "Council Communications and Constituency Relations Allowance - 2025",
            "submitted_to": "Governance and Priorities Committee",
            "submitted_date": "2026-02-11",
            "coverage": "expenses to end of December 2025; Appendix 1 Mayor, Appendix 2 Councillors",
            "index_page": "https://www.saskatoon.ca/city-hall/mayor-city-councillors/council-member-expenses",
            "pdf_url": "https://www.saskatoon.ca/sites/default/files/documents/city-clerk/2025%20Communications%20Allowance.pdf",
            "local_pdf": "corpus/ccra_expenses_2025.pdf",
            "local_txt": "corpus/ccra_expenses_2025.txt",
            "pdf_sha256": hashlib.sha256(PDF.read_bytes()).hexdigest(),
            "txt_sha256": hashlib.sha256(TXT.read_bytes()).hexdigest(),
            "txt_is_plain_pdftotext_of_pdf": txt_matches_pdf,
            "parser": "corpus/parse_expenses.py (pdftotext -layout on the PDF; plain .txt column order loses row alignment)",
        },
        "notes": [
            "by_month uses payment date, not service period; many items post 31-Dec as year-end catch-ups.",
            "category_derived is a keyword heuristic, not a source field; see parse_expenses.py CATEGORY_RULES.",
            "vendor is the text before the first colon in the description, else null.",
            "This is CCRA only; travel/training allowances are separate reports (see expenses-sources.md).",
        ],
        "totals": {
            "mayor_budget": d2f(mayor["budget"]),
            "mayor_total": d2f(mayor["total_reported"]),
            "councillors_budget": d2f(councillor_budget),
            "councillors_total": d2f(councillor_total),
            "councillors_budget_reported_appendix2": d2f(appendix2["budget"]),
            "councillors_total_reported_appendix2": d2f(appendix2["actual"]),
            "all_members_budget": d2f(mayor["budget"] + councillor_budget),
            "all_members_total": d2f(mayor["total_reported"] + councillor_total),
            "line_item_count": sum(len(m["line_items"]) for m in members),
        },
        "by_month_all_members": {f"{YEAR}-{m:02d}": d2f(all_by_month[f"{YEAR}-{m:02d}"])
                                 for m in range(1, 13)},
        "by_category_derived_all_members": {k: d2f(v) for k, v in sorted(all_by_category.items())},
        "vendor_totals": [
            {"vendor": k, "total": d2f(v["total"]), "line_items": v["items"],
             "members": sorted(v["members"])}
            for k, v in sorted(vendor_totals.items(), key=lambda kv: -kv[1]["total"])],
        "reconciliation": {
            "all_member_line_items_sum_to_reported_totals": all(c["difference"] == 0 for c in checks),
            "councillor_totals_sum_to_appendix2_actual": appendix2["actual"] == councillor_total,
            "councillor_budgets_sum_to_appendix2_budget": appendix2["budget"] == councillor_budget,
            "every_description_and_amount_found_in_txt": not missing,
            "per_member": checks,
        },
        "members": out_members,
    }
    OUT.write_text(json.dumps(dataset, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT} members={len(out_members)} items={dataset['totals']['line_item_count']}")
    for m in out_members:
        print(f"{m['name']:20s} {m['role']:10s} budget={m['budget']:>10,.2f} "
              f"total={m['total_reported']:>10,.2f} ({m['budget_used_pct']}%) items={m['line_item_count']}")
    print(f"councillors total {councillor_total:,.2f} / budget {councillor_budget:,.2f} "
          f"(Appendix 2 reported {appendix2['actual']:,.2f} / {appendix2['budget']:,.2f})")
    print(f"all members total {dataset['totals']['all_members_total']:,.2f}")
    print("by_category_derived:", dataset["by_category_derived_all_members"])
    print("by_month:", dataset["by_month_all_members"])


if __name__ == "__main__":
    main()
