#!/usr/bin/env python3
"""Parse the 2024 Saskatoon campaign disclosure summary text into JSON.

Input : corpus/campaign_finance_2024.txt  (plain pdftotext output, 2 pages)
Output: corpus/campaign-finance.json

The source is a per-candidate SUMMARY only: contributions total, expenses
total (excluding fundraising), filing status, exceeded-limit flag. It
contains no donor-level (Schedule C) rows; this parser asserts that and
emits an empty donor_rows list rather than inventing any.

Plain pdftotext drops "-" cells, so three candidates appear with a single
money amount and one with none. Those were verified against
`pdftotext -layout corpus/campaign_finance_2024.pdf` on 2026-12-16:
Franklin Arthurs, Jean Beliveau and Devyn Gregoire show "-" under
CONTRIBUTIONS (the single amount is EXPENSES); Mike Harder shows "- / -"
with status "Did not file" and "-" for exceeded-limit. The set below
encodes that verified disambiguation; any other single-amount row is a
hard error so a changed source cannot be silently misread.
"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "campaign_finance_2024.txt"
OUT = HERE / "campaign-finance.json"
SOURCE_URL = (
    "https://www.saskatoon.ca/sites/default/files/documents/city-clerk/"
    "2024_Campaign_Disclosure_Summary.pdf"
)

# Verified against pdftotext -layout of the sibling PDF (see docstring).
DASH_CONTRIBUTIONS = {"Franklin Arthurs", "Jean Beliveau", "Devyn Gregoire"}

HEADER_RE = re.compile(
    r"^(Mayor|Councillor)\s*(?:–\s*Ward\s+(\d+)\s*)?"
    r"\(Maximum Expenses Limit\s*–\s*\$([\d,]+\.\d{2})\)$"
)
MONEY_RE = re.compile(r"^\$\s*[\d,]+(?:\.\s*\d{2})?$")
STATUS_RE = re.compile(r"^(Submitted|Did not file|Late \((.+)\))$")
SKIP = {
    "Appendix 1", "CANDIDATE NAME", "CONTRIBUTIONS", "EXPENSES", "STATUS",
    "EXCEEDED LIMIT", "(excluding Fundraising)",
}


def cents(amount: str) -> int:
    """'$ 4,524. 78' -> 452478 ; '$500' -> 50000."""
    s = amount.replace("$", "").replace(",", "").replace(" ", "")
    if "." in s:
        dollars, frac = s.split(".")
        return int(dollars) * 100 + int(frac.ljust(2, "0"))
    return int(s) * 100


def parse(text: str):
    office = ward = limit = None
    candidates, exceeded_tokens, current = [], [], None
    for raw in text.splitlines():
        line = raw.strip().strip("\f").strip()
        if not line or line in SKIP:
            continue
        m = HEADER_RE.match(line)
        if m:
            office = m.group(1)
            ward = int(m.group(2)) if m.group(2) else None
            limit = cents("$" + m.group(3))
            current = None
            continue
        if line == "No":
            # Exceeded-limit column is extracted as a trailing block of
            # "No" tokens per page, in candidate order (filed rows only).
            exceeded_tokens.append(False)
            continue
        if MONEY_RE.match(line):
            assert current is not None, f"money with no candidate: {line}"
            current["_amounts"].append(cents(line))
            continue
        m = STATUS_RE.match(line)
        if m:
            assert current is not None, f"status with no candidate: {line}"
            current["status_raw"] = line
            current["status"] = (
                "late" if line.startswith("Late")
                else "did_not_file" if line == "Did not file"
                else "submitted"
            )
            current["late_filed_date"] = m.group(2)
            continue
        # Anything else is a candidate name.
        assert office is not None, f"candidate before office header: {line}"
        current = {
            "name": line, "office": office, "ward": ward,
            "expense_limit_cents": limit, "_amounts": [],
            "status": None, "status_raw": None, "late_filed_date": None,
        }
        candidates.append(current)

    for c in candidates:
        amounts = c.pop("_amounts")
        if len(amounts) == 2:
            c["contributions_cents"], c["expenses_cents"] = amounts
            c["contributions_dash_in_source"] = False
        elif len(amounts) == 1:
            assert c["name"] in DASH_CONTRIBUTIONS, (
                f"unverified single-amount row: {c['name']} {amounts}")
            c["contributions_cents"] = None
            c["expenses_cents"] = amounts[0]
            c["contributions_dash_in_source"] = True
        elif len(amounts) == 0:
            assert c["status"] == "did_not_file", c
            c["contributions_cents"] = c["expenses_cents"] = None
            c["contributions_dash_in_source"] = True
        else:
            raise AssertionError(f"too many amounts: {c} {amounts}")
        assert c["status"] is not None, f"no status: {c}"

    filed = [c for c in candidates if c["status"] != "did_not_file"]
    assert len(exceeded_tokens) == len(filed), (
        f"exceeded tokens {len(exceeded_tokens)} != filed {len(filed)}")
    for c, flag in zip(filed, exceeded_tokens):
        c["exceeded_limit"] = flag
    for c in candidates:
        c.setdefault("exceeded_limit", None)
        for key in ("contributions", "expenses", "expense_limit"):
            v = c[key + "_cents"]
            c[key + "_cad"] = None if v is None else v / 100
    return candidates


def main() -> int:
    text = SRC.read_text(encoding="utf-8", errors="replace")
    # Donor-level rows are absent from the summary text: no Schedule C,
    # no contributor/donor listing. Fail loudly if that ever changes.
    assert not re.search(r"schedule\s*c|contributor|donor", text, re.I), \
        "donor-level content found in source text; parser must be extended"

    candidates = parse(text)

    # Spot-checks transcribed from the source PDF layout.
    by_name = {c["name"]: c for c in candidates}
    assert (by_name["Cynthia Block"]["contributions_cents"],
            by_name["Cynthia Block"]["expenses_cents"]) == (21261526, 20560935)
    assert (by_name["Gordon Wyant"]["contributions_cents"],
            by_name["Gordon Wyant"]["expenses_cents"]) == (29195300, 27446480)
    assert (by_name["Edward Agbai"]["contributions_cents"],
            by_name["Edward Agbai"]["expenses_cents"]) == (452478, 452042)
    assert by_name["Franklin Arthurs"]["contributions_cents"] is None
    assert by_name["Franklin Arthurs"]["expenses_cents"] == 881945
    assert by_name["Mike Harder"]["status"] == "did_not_file"

    def total(key, rows=candidates):
        return sum(c[key] for c in rows if c[key] is not None)

    totals = {
        "candidate_count": len(candidates),
        "mayor_count": sum(c["office"] == "Mayor" for c in candidates),
        "councillor_count": sum(c["office"] == "Councillor" for c in candidates),
        "submitted_count": sum(c["status"] == "submitted" for c in candidates),
        "late_count": sum(c["status"] == "late" for c in candidates),
        "did_not_file_count": sum(c["status"] == "did_not_file" for c in candidates),
        "exceeded_limit_count": sum(c["exceeded_limit"] is True for c in candidates),
        "contributions_cents_reported": total("contributions_cents"),
        "expenses_cents_reported": total("expenses_cents"),
    }
    totals["contributions_cad_reported"] = totals["contributions_cents_reported"] / 100
    totals["expenses_cad_reported"] = totals["expenses_cents_reported"] / 100

    doc = {
        "schema_version": 1,
        "dataset": "Saskatoon 2024 civic election campaign finance summary",
        "election_year": 2024,
        "jurisdiction": "City of Saskatoon",
        "currency": "CAD",
        "source": {
            "text_file": "corpus/campaign_finance_2024.txt",
            "pdf_file": "corpus/campaign_finance_2024.pdf",
            "url": SOURCE_URL,
            "title": "Campaign Disclosure Summary (Appendix 1)",
            "expenses_note": "Expenses excluding fundraising, per source header.",
            "dash_note": (
                "contributions_cents is null where the PDF shows '-' "
                "(Franklin Arthurs, Jean Beliveau, Devyn Gregoire; both "
                "amounts null for Mike Harder, Did not file). Null is "
                "not asserted to mean $0."
            ),
        },
        "donor_level_in_source_text": False,
        "donor_row_count": 0,
        "donor_rows": [],
        "totals": totals,
        "candidates": candidates,
    }
    OUT.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"wrote {OUT}: {len(candidates)} candidates, "
          f"contributions ${totals['contributions_cad_reported']:,.2f}, "
          f"expenses ${totals['expenses_cad_reported']:,.2f}, donor rows 0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
