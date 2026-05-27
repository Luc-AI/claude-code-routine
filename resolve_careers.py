"""
Resolve career-page URLs and ATS type for each company.
Results are cached in cache/careers_map.json for 30 days.

Resolution order per company:
  1. Cache (if fresh and previously succeeded)
  2. Direct URL probing on guessed domains (fast, no search quota used)
  3. DuckDuckGo web search as fallback
  4. ATS detection from URL pattern
  5. ATS detection by sniffing page source links / iframes / embedded JS
  6. Flag as 'js_rendered' if page body is nearly empty
  7. Fall back to generic HTML scraping if no ATS detected
"""

import json
import logging
import os
import re
import time
from datetime import datetime, timedelta
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

CACHE_PATH = "cache/careers_map.json"
CACHE_TTL_DAYS = 30
REQUEST_TIMEOUT = 15

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "JobWatcher/1.0 (+https://github.com/job-watcher)"
    ),
    "Accept-Language": "en-US,en;q=0.9,de;q=0.8",
}

# -----------------------------------------------------------------------
# Known ATS URL patterns.
# Each tuple: (regex, ats_name, capture_group_for_token)
# Workday is handled separately due to multi-group token.
# -----------------------------------------------------------------------
ATS_URL_PATTERNS = [
    (r"boards\.greenhouse\.io/([^/?#\s]+)",           "greenhouse",      1),
    (r"job-boards\.greenhouse\.io/([^/?#\s]+)",        "greenhouse",      1),
    (r"jobs\.lever\.co/([^/?#\s]+)",                   "lever",           1),
    (r"([\w-]+)\.jobs\.personio\.(?:de|com)",          "personio",        1),
    (r"careers\.smartrecruiters\.com/([^/?#\s]+)",     "smartrecruiters", 1),
    (r"jobs\.ashbyhq\.com/([^/?#\s]+)",                "ashby",           1),
    (r"([\w-]+)\.teamtailor\.com",                     "teamtailor",      1),
    (r"app\.recruitee\.com/o/([^/?#\s]+)",             "recruitee",       1),
    (r"([\w-]+)\.recruitee\.com",                      "recruitee",       1),
    (r"([\w-]+)\.join\.com",                           "join",            1),
    # SuccessFactors: <tenant>.jobs2web.com or <tenant>.successfactors.com
    (r"([\w-]+)\.jobs2web\.com",                       "successfactors",  1),
    (r"careers(?:ns)?\.successfactors(?:eu)?\.com/career\?company=([\w]+)", "successfactors", 1),
    # Softgarden
    (r"([\w-]+)\.softgarden\.io",                      "softgarden",      1),
    # Jobvite
    (r"jobs\.jobvite\.com/([\w-]+)",                   "jobvite",         1),
]

CAREER_PAGE_PATHS = [
    "/careers",
    "/jobs",
    "/en/careers",
    "/en/jobs",
    "/de/karriere",
    "/karriere",
    "/career",
    "/work-with-us",
    "/stellenangebote",
    "/offene-stellen",
    "/open-positions",
    "/about/careers",
    "/company/careers",
    "/join-us",
    "/join",
]

AGGREGATOR_DOMAINS = {
    "linkedin.com", "indeed.com", "xing.com", "glassdoor.com",
    "monster.com", "jobup.ch", "jobs.ch", "jobscout24.ch",
    "simplyhired.com", "totaljobs.com", "stepstone.de", "stepstone.ch",
    "google.com", "bing.com",
}


# -----------------------------------------------------------------------
# Cache helpers
# -----------------------------------------------------------------------

def _load_cache() -> dict:
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH) as f:
            return json.load(f)
    return {}


def _save_cache(cache: dict) -> None:
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    with open(CACHE_PATH, "w") as f:
        json.dump(cache, f, indent=2, default=str)


def _is_stale(entry: dict) -> bool:
    ts = entry.get("resolved_at")
    if not ts:
        return True
    try:
        resolved_at = datetime.fromisoformat(ts)
        return datetime.utcnow() - resolved_at > timedelta(days=CACHE_TTL_DAYS)
    except ValueError:
        return True


# -----------------------------------------------------------------------
# ATS detection
# -----------------------------------------------------------------------

def detect_ats_from_url(url: str) -> tuple[str | None, object]:
    """
    Returns (ats_name, token).
    token is a string for most ATS, a dict for Workday.
    """
    if not url:
        return None, None

    # Workday: <tenant>.<wd|wd1|wd2|wd3|wd5>.myworkdayjobs.com/<site>
    m = re.search(
        r"([\w-]+)\.(wd\d*|myworkday)\.myworkdayjobs\.com/([^/?#\s]+)", url, re.I
    )
    if m:
        return "workday", {
            "tenant": m.group(1),
            "dc": m.group(2),
            "site": m.group(3).rstrip("/"),
        }

    for pattern, ats, group in ATS_URL_PATTERNS:
        m = re.search(pattern, url, re.I)
        if m:
            return ats, m.group(group)

    return None, None


def _sniff_ats_from_page(url: str) -> tuple[str | None, object, bool]:
    """
    Fetch the page and scan links/iframes/scripts for known ATS patterns.
    Returns (ats_name, token, is_js_rendered).

    Bug note: we deliberately search href and src attributes separately to
    avoid requiring both on the same element (a common mistake with BeautifulSoup
    keyword filters).
    """
    try:
        resp = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        if resp.status_code != 200:
            return None, None, False
    except requests.RequestException:
        return None, None, False

    soup = BeautifulSoup(resp.text, "lxml")

    # --- Scan href-bearing tags (a, link) ---
    for tag in soup.find_all(["a", "link"], href=True):
        href = tag.get("href", "")
        ats, token = detect_ats_from_url(href)
        if ats:
            return ats, token, False

    # --- Scan src-bearing tags (iframe, script) ---
    for tag in soup.find_all(["iframe", "script"], src=True):
        src = tag.get("src", "")
        ats, token = detect_ats_from_url(src)
        if ats:
            return ats, token, False

    # --- Scan raw page source text for ATS URL patterns ---
    # Build a composite URL for detect_ats_from_url so the full pattern match works.
    for pattern, ats, _group in ATS_URL_PATTERNS:
        m = re.search(pattern, resp.text, re.I)
        if m:
            # reconstruct a minimal URL containing the matched segment so the
            # URL-level detector can re-parse it cleanly
            ats2, token2 = detect_ats_from_url("https://" + m.group(0).lstrip("/"))
            if ats2:
                return ats2, token2, False

    # Workday in page text (more permissive pattern)
    m = re.search(
        r"([\w-]+)\.(wd\d*|myworkday)\.myworkdayjobs\.com/([^/?#\s\"']+)",
        resp.text, re.I
    )
    if m:
        return "workday", {
            "tenant": m.group(1),
            "dc": m.group(2),
            "site": m.group(3).rstrip("/"),
        }, False

    # Detect JS-rendered shell (very little visible text)
    visible_text = soup.get_text(separator=" ", strip=True)
    is_js_rendered = len(visible_text) < 250

    return None, None, is_js_rendered


# -----------------------------------------------------------------------
# URL discovery
# -----------------------------------------------------------------------

def _slug(company: str) -> str:
    return re.sub(r"[^a-z0-9]", "", company.lower())


def _candidate_domains(company: str) -> list[str]:
    """Generate plausible domain guesses for a company name."""
    slug = _slug(company)
    tld_variants = [
        f"https://www.{slug}.com",
        f"https://{slug}.com",
        f"https://www.{slug}.ch",
        f"https://{slug}.ch",
        f"https://www.{slug}.io",
        f"https://{slug}.io",
    ]
    # Multi-word names: "Neon Bank" -> try "neon", "neonbank"
    words = company.split()
    if len(words) > 1:
        first_word = _slug(words[0])
        for tld in [".com", ".ch", ".io"]:
            candidate = f"https://{first_word}{tld}"
            if candidate not in tld_variants:
                tld_variants.append(candidate)
        # All words concatenated without separator
        all_words_slug = _slug(" ".join(words[:2]))
        for tld in [".com", ".ch", ".io"]:
            candidate = f"https://{all_words_slug}{tld}"
            if candidate not in tld_variants:
                tld_variants.append(candidate)
    return tld_variants


def _probe_domain_for_careers(company: str) -> str | None:
    """Try probing well-known career URL patterns on guessed domains."""
    for domain in _candidate_domains(company):
        for path in CAREER_PAGE_PATHS:
            url = domain + path
            try:
                resp = requests.head(
                    url, headers=HEADERS, timeout=8, allow_redirects=True
                )
                if resp.status_code == 200:
                    # Verify we got a real page and not a catch-all redirect
                    final_url = resp.url
                    if any(kw in final_url.lower() for kw in [
                        "career", "job", "stell", "lever", "greenhouse",
                        "workday", "personio", "ashby", "teamtailor", "recruitee",
                        "smartrecruit",
                    ]):
                        return final_url
                    # Accept plain /careers or /jobs without keyword in final URL
                    if path.strip("/") in final_url.lower():
                        return final_url
            except requests.RequestException:
                continue
    return None


def _search_for_careers(company: str) -> str | None:
    """Use DuckDuckGo to find the careers page."""
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        log.warning("duckduckgo-search not installed; skipping web search step")
        return None

    queries = [
        f'"{company}" careers jobs Switzerland site:greenhouse.io OR site:lever.co OR site:personio.de OR site:ashbyhq.com OR site:workday.com',
        f'"{company}" careers Switzerland',
        f'"{company}" offene Stellen Schweiz',
    ]

    with DDGS() as ddgs:
        for query in queries:
            try:
                results = list(ddgs.text(query, max_results=8))
                for r in results:
                    url = r.get("href", "")
                    if not url:
                        continue
                    parsed = urlparse(url)
                    if any(agg in parsed.netloc for agg in AGGREGATOR_DOMAINS):
                        continue
                    # Strongly prefer ATS domains or paths with career keywords
                    url_lower = url.lower()
                    if any(
                        kw in url_lower
                        for kw in [
                            "career", "job", "stell", "lever.co", "greenhouse.io",
                            "workday", "personio", "smartrecruiters", "ashbyhq",
                            "teamtailor", "recruitee", "join.com",
                        ]
                    ):
                        return url
                # Fall back to first non-aggregator result
                for r in results:
                    url = r.get("href", "")
                    parsed = urlparse(url) if url else None
                    if url and parsed and not any(
                        agg in parsed.netloc for agg in AGGREGATOR_DOMAINS
                    ):
                        return url
                time.sleep(1.0)
            except Exception as e:
                log.warning(f"DuckDuckGo search failed for '{company}': {e}")
                time.sleep(2.0)

    return None


# -----------------------------------------------------------------------
# Per-company resolution
# -----------------------------------------------------------------------

def _resolve_one(company_info: dict) -> dict:
    name = company_info["company"]
    entry = {
        "company": name,
        "resolved_at": datetime.utcnow().isoformat(),
        "status": "unresolved",
        "careers_url": None,
        "ats": None,
        "token": None,
        "notes": [],
    }

    # --- Step 1: direct domain probing ---
    log.debug(f"  [{name}] probing domain guesses")
    url = _probe_domain_for_careers(name)

    if not url:
        # --- Step 2: web search ---
        log.debug(f"  [{name}] falling back to DuckDuckGo search")
        url = _search_for_careers(name)

    if not url:
        entry["notes"].append("Could not find a careers URL via probing or search")
        return entry

    entry["careers_url"] = url

    # --- Step 3: ATS detection from URL ---
    ats, token = detect_ats_from_url(url)

    if not ats:
        # --- Step 4: sniff from page source ---
        log.debug(f"  [{name}] sniffing ATS from page source: {url}")
        ats, token, is_js = _sniff_ats_from_page(url)
        if is_js:
            entry["status"] = "js_rendered"
            entry["notes"].append(
                "Careers page appears JS-rendered; headless browser would be needed"
            )
            return entry

    if ats:
        entry["ats"] = ats
        entry["token"] = token
        entry["status"] = "resolved"
    else:
        # Fallback: treat as generic HTML page
        entry["ats"] = "generic_html"
        entry["token"] = None
        entry["status"] = "resolved"
        entry["notes"].append("No known ATS detected; will attempt HTML scraping")

    return entry


# -----------------------------------------------------------------------
# Public interface
# -----------------------------------------------------------------------

def resolve_all(companies: list[dict], log_ref: logging.Logger | None = None) -> list[dict]:
    """
    Resolve career sources for all companies, serving from cache where fresh.
    Always saves an updated cache before returning.
    """
    _log = log_ref or log
    cache = _load_cache()
    results = []

    for company_info in companies:
        name = company_info["company"]
        cached = cache.get(name)

        if (
            cached
            and not _is_stale(cached)
            and cached.get("status") not in ("unresolved", "error")
        ):
            _log.debug(f"Cache hit: {name} -> {cached.get('ats', '?')}")
            results.append(cached)
            continue

        _log.info(f"Resolving careers for: {name}")
        try:
            entry = _resolve_one(company_info)
        except Exception as e:
            _log.warning(f"Resolution error for '{name}': {e}")
            entry = {
                "company": name,
                "resolved_at": datetime.utcnow().isoformat(),
                "status": "error",
                "careers_url": None,
                "ats": None,
                "token": None,
                "notes": [str(e)],
            }

        _log.info(
            f"  -> status={entry['status']} ats={entry.get('ats')} "
            f"url={str(entry.get('careers_url', ''))[:70]}"
        )
        cache[name] = entry
        results.append(entry)

        time.sleep(1.5)  # polite delay between companies

    _save_cache(cache)
    return results


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    from load_companies import load_companies

    cos = load_companies()
    resolved = resolve_all(cos[:5])  # test with first 5
    for r in resolved:
        print(
            f"{r['company']:30s} | {r['status']:12s} | "
            f"{r.get('ats', '-'):20s} | {str(r.get('careers_url', '-'))[:60]}"
        )
