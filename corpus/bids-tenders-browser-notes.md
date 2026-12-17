# Bids&tenders browser exploration (logged-in vendor account, 2026-12-16)
- Total 941 tenders: Open 18, Closed 114, Awarded 783, Cancelled 2, Terminated 24, Planned/Unofficial/Archived 0.
- List URL: https://saskatoon.bidsandtenders.ca/Module/Tenders/en/Home/BidsHomepage (filter state not in URL; status dropdown: all/Planned/Open/Closed/Unofficial Results/Awarded/Cancelled/Terminated/Archived; max 100/page; keyword + date range only)
- No export/CSV/API in UI. Per-tender document downloads only.
- Detail URL: /Module/Tenders/en/Tender/Detail/{guid}/ with anchors #Awarded #Submitted #Document #Addenda. WARNING: list-rendered href guid != canonical landed guid; direct nav to list href redirects to dashboard; canonical with trailing slash works. Bid number (e.g. RFQ 26-0472) is human-stable ID.
- Awarded Vendors table: Company | Contact (named person + full address) | Award Amount. Bid Summary prose repeats winner+amount+tax treatment. Bids Submitted: companies, no amounts. Planholders listed. Q&A public table.
- NS awards: may show "No Awarded Vendors", amount only in prose, vendor unnamed (e.g. NS 26-0510 PASS software $84,782).
- Examples: RFQ 26-0472 Four Wheel Sweeper awarded Fer-Marc $1,075,300; RFQ 26-0500 Side Loading Garbage Truck awarded Cubex $1,074,060.
- Contact columns contain named individuals + postal addresses: redact before publishing.
