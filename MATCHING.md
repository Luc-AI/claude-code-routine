# PM/PO Title Matching Rules

This file documents the exact patterns used by `match.py` to decide whether
a job title qualifies as a Product Manager / Product Owner role.

Matching is case-insensitive. The denylist runs first; if any denylist rule
fires, the title is excluded regardless of the allowlist. Within the allowlist,
more specific patterns are checked before generic ones so the logged reason
is as precise as possible.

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
| "product analyst" | Analytics role (excluded by default; remove entry to re-enable) |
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

Patterns are ordered specific-to-generic so the logged match reason is
as precise as possible.

### Leadership titles

| Pattern trigger | Label |
|---|---|
| "chief product officer" | Chief Product Officer |
| "vice president of product" / "vice president product" | Vice President of Product |
| "vp of product" / "vp product" | VP of Product |
| "director of product" | Director of Product |
| "head of product" | Head of Product |
| "cpo" (standalone word) | CPO (standalone) |

### Seniority-prefixed PM variants

| Pattern trigger | Label |
|---|---|
| "principal product manager" | Principal Product Manager |
| "staff product manager" | Staff Product Manager |
| "group product manager" | Group Product Manager |
| "lead product manager" | Lead Product Manager |
| "senior product manager" | Senior Product Manager |

### Domain-specific PM titles

| Pattern trigger | Label |
|---|---|
| "digital product manager" | Digital Product Manager |
| "technical product manager" | Technical Product Manager |
| "platform product manager" | Platform Product Manager |

### German and inclusive language variants

| Pattern trigger | Label |
|---|---|
| "produktmanager" / "produktmanagerin" | Produktmanager(in) |
| "produkt manager" (spaced) | Produktmanager (spaced) |
| "produktverantwortliche(r)" | Produktverantwortliche(r) |
| "product manager:in" / "product manager/in" | Product Manager:in |
| "product owner:in" / "product owner/in" | Product Owner:in |

### Core English titles (generic, checked after specific variants)

| Pattern trigger | Label |
|---|---|
| "product manager" | Product Manager |
| "product owner" | Product Owner |

### Related strategic titles

| Pattern trigger | Label |
|---|---|
| "product lead" | Product Lead |
| "platform owner" | Platform Owner |
| "product strategist" | Product Strategist |

### Reversed word order

| Pattern trigger | Label |
|---|---|
| "manager product" | Manager Product (reversed) |
| "owner, product" | Owner, Product (reversed) |

---

## Tuning

- To **add** a new role type: add a tuple to `ALLOWLIST_PATTERNS` in `match.py`.
  Put specific patterns before the generic "product manager" entry.
- To **exclude** something currently matching: add a tuple to `DENYLIST_PATTERNS`.
- To **include Product Analyst** roles: remove or comment out the analyst denylist entry.
- To **include internships**: remove the intern/praktikum/werkstudent denylist entries.
- Test changes: `python match.py` prints a match/exclude table for built-in test titles.
  Pass custom titles as arguments: `python match.py "Head of Product DACH" "Product Intern"`.
