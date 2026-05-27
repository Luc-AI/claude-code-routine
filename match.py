"""
PM/PO title matcher.

Matching logic:
  1. Run DENYLIST first -- any match here immediately excludes the posting.
  2. Run ALLOWLIST -- any match here includes the posting.
  3. No match in either list -> excluded.

Tune the patterns in the two blocks below; the MATCHING.md file documents
the current effective rules in human-readable form.
"""

import re

# ============================================================
# DENYLIST -- checked FIRST; a match here EXCLUDES the title.
# Order matters only for readability (all patterns are checked).
# ============================================================
DENYLIST_PATTERNS: list[tuple[str, str]] = [
    # False positives on "Product Marketing"
    (r"\bproduct\s+marketing\b",         "Product Marketing (not a PM role)"),
    (r"\bmarketing\s+manager\b",          "Marketing Manager (not a PM role)"),

    # Designer roles that contain "Product"
    (r"\bproduct\s+design(?:er)?\b",      "Product Designer (excluded)"),

    # Operations / manufacturing
    (r"\bproduction\s+manager\b",         "Production Manager (manufacturing, excluded)"),
    (r"\bproduction\s+lead\b",            "Production Lead (manufacturing, excluded)"),

    # Classic German/English mix-up: Project != Product
    (r"\bproject\s+manager\b",            "Project Manager (not Product, excluded)"),
    (r"\bprojekt\s*manager\b",            "Projektmanager (not Produktmanager, excluded)"),
    (r"\bprojektleiter\b",                "Projektleiter (not Produktmanager, excluded)"),

    # Engineering roles with "Product" in them
    (r"\bproduct\s+engineer\b",           "Product Engineer (engineering, excluded)"),
    (r"\bproduction\s+engineer\b",        "Production Engineer (engineering, excluded)"),

    # Analytics roles (borderline -- excluded by default, tune as needed)
    (r"\bproduct\s+analyst\b",            "Product Analyst (excluded by default)"),

    # Support / assistant roles
    (r"\bproduct\s+owner\s*assistant\b",  "Product Owner Assistant (support, excluded)"),
    (r"\bassistant\b.*\bproduct\s+owner\b", "Assistant Product Owner (support, excluded)"),

    # Student / thesis / internship positions
    (r"\bintern(?:ship)?\b",              "Internship (excluded)"),
    (r"\bpraktikum\b",                    "Praktikum/internship (excluded)"),
    (r"\bwerkstudent\w*\b",              "Werkstudent (excluded)"),
    (r"\bthesis\b|\bmaster\s*thesis\b|\bbachelor\s*thesis\b", "Thesis position (excluded)"),
    (r"\babschlussarbeit\b",              "Abschlussarbeit/thesis (excluded)"),

    # Specific Product-adjacent roles that are not PM/PO
    (r"\bproduct\s+specialist\b",         "Product Specialist (sales-adjacent, excluded)"),
    (r"\bproduct\s+trainer\b",            "Product Trainer (excluded)"),
    (r"\bproduct\s+educator\b",           "Product Educator (excluded)"),
    (r"\bproduct\s+support\b",            "Product Support (excluded)"),
    (r"\bproduct\s+sales\b",              "Product Sales (excluded)"),
]

# ============================================================
# ALLOWLIST -- checked AFTER denylist; a match here INCLUDES.
# Covers English and German variants. Add more as needed.
# ============================================================
ALLOWLIST_PATTERNS: list[tuple[str, str]] = [
    # Core English titles
    (r"\bproduct\s+manager\b",             "Product Manager"),
    (r"\bproduct\s+owner\b",               "Product Owner"),

    # Seniority-prefixed variants (PM)
    (r"\bsenior\s+product\s+manager\b",    "Senior Product Manager"),
    (r"\blead\s+product\s+manager\b",      "Lead Product Manager"),
    (r"\bprincipal\s+product\s+manager\b", "Principal Product Manager"),
    (r"\bstaff\s+product\s+manager\b",     "Staff Product Manager"),
    (r"\bgroup\s+product\s+manager\b",     "Group Product Manager"),

    # Leadership titles
    (r"\bhead\s+of\s+product\b",           "Head of Product"),
    (r"\bdirector\s+of\s+product\b",       "Director of Product"),
    (r"\bvp\s+(?:of\s+)?product\b",        "VP of Product"),
    (r"\bvice\s+president\s+(?:of\s+)?product\b", "Vice President of Product"),
    (r"\bchief\s+product\s+officer\b",     "Chief Product Officer"),
    (r"\bcpo\b",                           "CPO"),

    # Domain-specific PM titles
    (r"\bdigital\s+product\s+manager\b",   "Digital Product Manager"),
    (r"\btechnical\s+product\s+manager\b", "Technical Product Manager"),
    (r"\bplatform\s+product\s+manager\b",  "Platform Product Manager"),

    # Related strategic titles
    (r"\bproduct\s+lead\b",                "Product Lead"),
    (r"\bplatform\s+owner\b",              "Platform Owner"),
    (r"\bproduct\s+strategist\b",          "Product Strategist"),

    # German / inclusive language variants
    (r"\bproduktmanager(?:in)?\b",         "Produktmanager(in)"),
    (r"\bprodukt\s*manager\b",             "Produktmanager (spaced)"),
    (r"\bproduct\s+manager\s*[:/]?in\b",   "Product Manager:in"),
    (r"\bproduct\s+owner\s*[:/]?in\b",     "Product Owner:in"),
    (r"\bproduktverantwortlich\w*\b",      "Produktverantwortliche(r)"),

    # "Product" as the last word in a title (e.g. "Manager Product")
    (r"\bmanager\s+product\b",             "Manager Product (reversed)"),
    (r"\bowner,?\s+product\b",             "Owner, Product (reversed)"),

    # Agile chapter/tribe titles common in DACH scale-ups
    (r"\bproduct\s+chapter\s+lead\b",      "Product Chapter Lead"),
    (r"\bproduct\s+tribe\s+lead\b",        "Product Tribe Lead"),

    # Associate / junior titles still worth tracking
    (r"\bassociate\s+product\s+manager\b", "Associate Product Manager"),

    # "Head of Product Management" -- "head of product" already matches this
    # but add explicit "head of product management" for clarity
    (r"\bhead\s+of\s+product\s+management\b", "Head of Product Management"),

    # Swiss-German spelling variants
    (r"\bproduktverantwortung\b",          "Produktverantwortung"),
    (r"\bprodukt\s*owner\b",               "Produkt Owner (German spaced)"),
]


def matches_pm_po(title: str) -> tuple[bool, str | None]:
    """
    Returns (is_match, reason_string).

    reason_string explains the first denylist or allowlist rule that fired.
    If no rule fires, returns (False, None).
    """
    lower = title.lower()

    for pattern, label in DENYLIST_PATTERNS:
        if re.search(pattern, lower):
            return False, f"Denied: {label}"

    for pattern, label in ALLOWLIST_PATTERNS:
        if re.search(pattern, lower):
            return True, f"Matched: {label}"

    return False, None


def filter_jobs(jobs: list[dict]) -> list[dict]:
    """Return only PM/PO-matching postings, each annotated with match_reason."""
    matched = []
    for job in jobs:
        is_match, reason = matches_pm_po(job.get("title", ""))
        if is_match:
            matched.append({**job, "match_reason": reason})
    return matched


# -----------------------------------------------------------------------
# CLI: print matching/exclusion report for a list of titles
# -----------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    test_titles = [
        "Product Manager",
        "Senior Product Manager",
        "Product Owner",
        "Head of Product",
        "VP Product",
        "Chief Product Officer",
        "Product Marketing Manager",
        "Product Designer",
        "Project Manager",
        "Production Manager",
        "Product Engineer",
        "Product Analyst",
        "Produktmanager",
        "Product Manager:in",
        "Digital Product Manager",
        "Technical Product Manager",
        "Product Strategist",
        "Platform Owner",
        "Product Owner Assistant",
        "Product Manager Intern",
        "Product Specialist",
    ]

    titles = sys.argv[1:] if len(sys.argv) > 1 else test_titles
    print(f"{'Title':<45} {'Match':<6} Reason")
    print("-" * 90)
    for t in titles:
        m, reason = matches_pm_po(t)
        mark = "YES" if m else "NO"
        print(f"{t:<45} {mark:<6} {reason or '-'}")
