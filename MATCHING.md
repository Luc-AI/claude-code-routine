# PM/PO Title Matching Rules

This file documents the exact patterns used by `match.py` to decide whether
a job title qualifies as a Product Manager / Product Owner role.

Matching is case-insensitive. The denylist runs first; if any denylist rule
fires, the title is excluded regardless of the allowlist.

Source of truth: the `DENYLIST_PATTERNS` and `ALLOWLIST_PATTERNS` lists
in `match.py`. Update that file to tune rules; keep this document in sync.

---

## Denylist (exclusions, checked first)

A title matching any of these patterns is EXCLUDED even if an allowlist
pattern would also match.

| Pattern trigger | Reason |
|---|---|
| "product marketing" | Product Marketing Manager is not a PM role |
| "marketing manager" | Marketing Manager (catch-all) |
| "product design" / "product designer" | Design role, not PM |
| "production manager" | Manufacturing/operations, not product |
| "production lead" | Manufacturing/operations |
| "project manager" | Classic English false positive |
| "projektmanager" | Classic German false positive |
| "projektleiter" | German project lead, not product |
| "product engineer" | Engineering role |
| "production engineer" | Engineering/manufacturing role |
| "product analyst" | Analytics role (excluded by default; easy to re-enable) |
| "product owner assistant" / "assistant product owner" | Support/coordination role |
| "intern" / "internship" | Junior positions excluded |
| "praktikum" | German internship |
| "werkstudent" | German working-student position |
| "thesis" / "master thesis" / "bachelor thesis" | Academic positions |
| "abschlussarbeit" | German thesis position |
| "product specialist" | Sales-adjacent, not PM |
| "product trainer" | Training role |
| "product educator" | Education role |
| "product support" | Support role |
| "product sales" | Sales role |

---

## Allowlist (inclusions, checked after denylist)

A title that passes the denylist and matches any of these is INCLUDED.

### Core English titles

| Pattern trigger | Label |
|---|---|
| "product manager" | Product Manager |
| "product owner" | Product Owner |

### Seniority-prefixed PM variants

| Pattern trigger | Label |
|---|---|
| "senior product manager" | Senior Product Manager |
| "lead product manager" | Lead Product Manager |
| "principal product manager" | Principal Product Manager |
| "staff product manager" | Staff Product Manager |
| "group product manager" | Group Product Manager |

### Leadership titles

| Pattern trigger | Label |
|---|---|
| "head of product" | Head of Product |
| "director of product" | Director of Product |
| "vp product" / "vp of product" | VP of Product |
| "vice president of product" | Vice President of Product |
| "chief product officer" | Chief Product Officer |
| "cpo" (standalone word) | CPO |

### Domain-specific PM titles

| Pattern trigger | Label |
|---|---|
| "digital product manager" | Digital Product Manager |
| "technical product manager" | Technical Product Manager |
| "platform product manager" | Platform Product Manager |

### Related strategic titles

| Pattern trigger | Label |
|---|---|
| "product lead" | Product Lead |
| "platform owner" | Platform Owner |
| "product strategist" | Product Strategist |

### German and inclusive language variants

| Pattern trigger | Label |
|---|---|
| "produktmanager" / "produktmanagerin" | Produktmanager(in) |
| "produkt manager" (spaced) | Produktmanager (spaced) |
| "product manager:in" / "product manager/in" | Product Manager:in |
| "product owner:in" / "product owner/in" | Product Owner:in |
| "produktverantwortliche(r)" | Produktverantwortliche(r) |

### Reversed word order

| Pattern trigger | Label |
|---|---|
| "manager product" / "manager, product" | Manager Product (reversed) |
| "owner product" / "owner, product" | Owner, Product (reversed) |

### Notes

- **Junior Product Manager** is currently INCLUDED (junior is not the same as intern).
  Add `r"\bjunior\b"` to the denylist to exclude it.
- **Product Operations Manager** is correctly EXCLUDED -- it does not match
  "product manager" (word boundary prevents "operations manager" from matching).
- **CPO** matches as a standalone word. Be aware of false positives like
  "Chief People Officer" abbreviated the same way -- rare in job titles but possible.

---

## Tuning

- To **add** a new role type: add a tuple to `ALLOWLIST_PATTERNS` in `match.py`.
- To **exclude** something currently matching: add a tuple to `DENYLIST_PATTERNS`.
- To **include Product Analyst** roles: remove or comment out the analyst denylist entry.
- To **include internships**: remove the intern/praktikum/werkstudent denylist entries.
- Test changes: `python match.py` prints a match/exclude table for built-in test titles.
  Pass custom titles as arguments: `python match.py "Head of Product DACH" "Product Intern"`.
