"""
Fetch job listings from each resolved career source.
Normalises results to: {company, title, location, url, job_id, first_seen}.

Each ATS section maps the platform's native schema to this common shape.
Per-company errors are caught and re-raised with context; callers should
wrap individual company fetches in try/except.
"""

import hashlib
import logging
import re
import time
from datetime import datetime, date
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "JobWatcher/1.0 (+https://github.com/job-watcher)"
    ),
}
TIMEOUT = 20
WORKDAY_PAGE_SIZE = 100  # max per page for Workday CXS API


# -----------------------------------------------------------------------
# Stable job ID
# -----------------------------------------------------------------------

def _make_job_id(company: str, title: str, location: str, ats_id: str | None = None) -> str:
    if ats_id:
        slug = re.sub(r"[^a-z0-9]", "", company.lower())
        return f"{slug}::{ats_id}"
    # Fingerprint fallback: hash of normalised compound key
    norm_title = re.sub(r"\s+", " ", title.strip().lower())
    key = f"{company}|{norm_title}|{location.strip().lower()}"
    return "fp::" + hashlib.sha256(key.encode()).hexdigest()[:20]


def _normalise(company: str, raw_jobs: list[dict]) -> list[dict]:
    today = date.today().isoformat()
    out = []
    for r in raw_jobs:
        out.append(
            {
                "company": company,
                "title": (r.get("title") or "").strip(),
                "location": (r.get("location") or "").strip(),
                "url": (r.get("url") or "").strip(),
                "job_id": _make_job_id(
                    company,
                    r.get("title", ""),
                    r.get("location", ""),
                    r.get("ats_id"),
                ),
                "first_seen": today,
            }
        )
    return out


# -----------------------------------------------------------------------
# ATS-specific fetchers
# -----------------------------------------------------------------------

def _get(url: str, **kwargs) -> requests.Response:
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT, **kwargs)
    resp.raise_for_status()
    return resp


def _fetch_greenhouse(token: str) -> list[dict]:
    data = _get(
        f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
    ).json()
    jobs = []
    for j in data.get("jobs", []):
        jobs.append(
            {
                "title": j.get("title", ""),
                "location": (j.get("location") or {}).get("name", ""),
                "url": j.get("absolute_url", ""),
                "ats_id": str(j.get("id", "")),
            }
        )
    return jobs


def _fetch_lever(token: str) -> list[dict]:
    data = _get(
        f"https://api.lever.co/v0/postings/{token}?mode=json"
    ).json()
    jobs = []
    for j in data:
        cats = j.get("categories") or {}
        jobs.append(
            {
                "title": j.get("text", ""),
                "location": cats.get("location", cats.get("team", "")),
                "url": j.get("hostedUrl", ""),
                "ats_id": j.get("id", ""),
            }
        )
    return jobs


def _fetch_personio(token: str) -> list[dict]:
    """Try JSON endpoint first, then XML, then .com variant."""
    bases = [
        f"https://{token}.jobs.personio.de",
        f"https://{token}.jobs.personio.com",
    ]
    for base in bases:
        # Try JSON
        for path in ["/search.json?language=en", "/search.json"]:
            try:
                resp = requests.get(base + path, headers=HEADERS, timeout=TIMEOUT)
                if resp.status_code == 200:
                    payload = resp.json()
                    items = payload if isinstance(payload, list) else payload.get("positions", payload.get("jobs", []))
                    jobs = []
                    for j in items:
                        office = j.get("office", {})
                        if isinstance(office, dict):
                            loc = office.get("name", "")
                        else:
                            loc = str(office)
                        jobs.append(
                            {
                                "title": j.get("name", j.get("title", "")),
                                "location": loc,
                                "url": f"{base}/job/{j.get('id', '')}",
                                "ats_id": str(j.get("id", "")),
                            }
                        )
                    if jobs:
                        return jobs
            except Exception:
                pass

        # Try XML feed
        try:
            resp = requests.get(base + "/xml", headers=HEADERS, timeout=TIMEOUT)
            if resp.status_code == 200:
                from lxml import etree  # noqa: PLC0415
                root = etree.fromstring(resp.content)
                jobs = []
                for pos in root.findall(".//position"):
                    jid = pos.get("id", "")
                    name_el = pos.find("name")
                    office_el = pos.find("office")
                    jobs.append(
                        {
                            "title": name_el.text.strip() if name_el is not None and name_el.text else "",
                            "location": office_el.text.strip() if office_el is not None and office_el.text else "",
                            "url": f"{base}/job/{jid}",
                            "ats_id": jid,
                        }
                    )
                if jobs:
                    return jobs
        except Exception:
            pass

    return []


def _fetch_smartrecruiters(token: str) -> list[dict]:
    data = _get(
        f"https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100"
    ).json()
    jobs = []
    for j in data.get("content", []):
        loc = j.get("location") or {}
        city = loc.get("city", "")
        country = loc.get("country", "")
        location = ", ".join(filter(None, [city, country]))
        jobs.append(
            {
                "title": j.get("name", ""),
                "location": location,
                "url": j.get("ref", ""),
                "ats_id": str(j.get("id", "")),
            }
        )
    return jobs


def _fetch_workday(token: dict) -> list[dict]:
    """
    Workday CXS API with pagination.
    Fetches all pages until total is exhausted.
    """
    tenant = token.get("tenant", "")
    dc = token.get("dc", "wd3")
    site = token.get("site", "")

    api_url = f"https://{tenant}.{dc}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    base_url = f"https://{tenant}.{dc}.myworkdayjobs.com"

    jobs: list[dict] = []
    offset = 0

    while True:
        payload = {
            "limit": WORKDAY_PAGE_SIZE,
            "offset": offset,
            "searchText": "",
            "appliedFacets": {},
        }
        resp = requests.post(
            api_url,
            json=payload,
            headers={**HEADERS, "Content-Type": "application/json"},
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()

        postings = data.get("jobPostings", [])
        if not postings:
            break

        for j in postings:
            path = j.get("externalPath", "")
            # Workday sometimes gives a jobPostingId; fall back to path tail
            ats_id = j.get("jobPostingId") or (path.split("/")[-1] if path else "")
            jobs.append(
                {
                    "title": j.get("title", ""),
                    "location": j.get("locationsText", ""),
                    "url": base_url + path if path else base_url,
                    "ats_id": ats_id,
                }
            )

        total = data.get("total", 0)
        offset += len(postings)
        if offset >= total or len(postings) < WORKDAY_PAGE_SIZE:
            break
        time.sleep(0.5)  # polite pause between Workday pages

    return jobs


def _fetch_ashby(token: str) -> list[dict]:
    data = _get(
        f"https://api.ashbyhq.com/posting-api/job-board/{token}"
    ).json()
    jobs = []
    for j in data.get("jobs", []):
        jobs.append(
            {
                "title": j.get("title", ""),
                "location": j.get("location", ""),
                "url": j.get("jobUrl", ""),
                "ats_id": str(j.get("id", "")),
            }
        )
    return jobs


def _fetch_teamtailor(token: str) -> list[dict]:
    """
    Teamtailor public job feed.
    Tries the JSON API first, then the JSON-LD feed embedded in page HTML.
    Works on <company>.teamtailor.com subdomains; custom domains fall through.
    """
    base = f"https://{token}.teamtailor.com" if not token.startswith("http") else token

    # Attempt 1: Teamtailor CDN JSON endpoint
    try:
        resp = requests.get(
            f"{base}/jobs.json",
            headers={**HEADERS, "Accept": "application/json"},
            timeout=TIMEOUT,
        )
        if resp.status_code == 200:
            data = resp.json()
            jobs = []
            for j in data.get("jobs", data if isinstance(data, list) else []):
                attrs = j.get("attributes", j)
                # Teamtailor JSON-API nests data in "attributes"
                title = attrs.get("title", "")
                loc = attrs.get("location", "")
                if isinstance(loc, dict):
                    loc = loc.get("name", "")
                url = attrs.get("career-site-url", attrs.get("url", ""))
                if not url:
                    jid = j.get("id", "")
                    url = f"{base}/jobs/{jid}" if jid else base
                jobs.append({
                    "title": title,
                    "location": loc,
                    "url": url,
                    "ats_id": str(j.get("id", "")),
                })
            if jobs:
                return jobs
    except Exception:
        pass

    # Attempt 2: Teamtailor JSON-LD embedded in the /jobs page
    try:
        resp = requests.get(f"{base}/jobs", headers=HEADERS, timeout=TIMEOUT)
        if resp.status_code == 200:
            import json as _json
            soup = BeautifulSoup(resp.text, "lxml")
            jobs = []
            for tag in soup.find_all("script", type="application/ld+json"):
                try:
                    ld = _json.loads(tag.string or "")
                    items = ld if isinstance(ld, list) else [ld]
                    for item in items:
                        if item.get("@type") == "JobPosting":
                            jobs.append({
                                "title": item.get("title", ""),
                                "location": (item.get("jobLocation") or {}).get("address", {}).get("addressLocality", ""),
                                "url": item.get("url", base),
                                "ats_id": None,
                            })
                except Exception:
                    pass
            if jobs:
                return jobs
    except Exception:
        pass

    return []


def _fetch_recruitee(token: str) -> list[dict]:
    try:
        base = f"https://{token}.recruitee.com" if not token.startswith("http") else token
        data = _get(f"{base}/api/offers").json()
        jobs = []
        for j in data.get("offers", []):
            jobs.append(
                {
                    "title": j.get("title", ""),
                    "location": j.get("city", ""),
                    "url": j.get("url", ""),
                    "ats_id": str(j.get("id", "")),
                }
            )
        return jobs
    except Exception:
        return []


def _fetch_successfactors(token: str) -> list[dict]:
    """
    SuccessFactors public career site (SAP BizX).
    Uses the OData-based public API exposed via the career site widget.
    Returns an empty list and logs a warning if the endpoint is not accessible
    (SuccessFactors APIs are often tenant-specific and require auth).
    """
    # Try the public career site RSS/Atom feed first (no auth required)
    for base in [
        f"https://{token}.successfactors.com",
        f"https://{token}.sapsf.com",
    ]:
        # Option A: public job search API (not all tenants expose this)
        try:
            resp = requests.get(
                f"{base}/careers/careers?company={token}&lang=en_US",
                headers=HEADERS,
                timeout=TIMEOUT,
            )
            if resp.status_code == 200 and resp.text.strip():
                soup = BeautifulSoup(resp.text, "lxml")
                jobs = []
                seen: set[str] = set()
                for link in soup.find_all("a", href=re.compile(r"jobId=|job/", re.I)):
                    title = link.get_text(strip=True)
                    href = urljoin(base, link.get("href", ""))
                    if title and title not in seen:
                        seen.add(title)
                        jobs.append({"title": title, "location": "", "url": href, "ats_id": None})
                if jobs:
                    return jobs
        except Exception:
            pass

    log.debug(f"SuccessFactors tenant '{token}': no accessible public endpoint found")
    return []


def _fetch_workable(token: str) -> list[dict]:
    """Workable public job board API."""
    try:
        data = _get(
            f"https://apply.workable.com/api/v3/accounts/{token}/jobs",
            params={"limit": 100},
        ).json()
        jobs = []
        for j in data.get("results", []):
            jobs.append({
                "title": j.get("title", ""),
                "location": j.get("location", {}).get("city", ""),
                "url": f"https://apply.workable.com/{token}/j/{j.get('shortcode', '')}",
                "ats_id": j.get("shortcode", ""),
            })
        return jobs
    except Exception:
        return []


def _fetch_generic_html(url: str) -> list[dict]:
    """
    Last-resort HTML scraper for plain career pages.
    Flags a ValueError if the page looks JS-rendered (nearly empty body).
    """
    resp = _get(url)
    soup = BeautifulSoup(resp.text, "lxml")

    visible = soup.get_text(separator=" ", strip=True)
    if len(visible) < 300:
        raise ValueError(
            f"Page body has only {len(visible)} chars -- likely JS-rendered: {url}"
        )

    jobs = []
    seen_titles: set[str] = set()

    # Strategy: find elements with job/vacancy/opening class names
    containers = soup.find_all(
        ["li", "article", "div", "tr"],
        class_=re.compile(r"job|position|posting|opening|vacancy|role|career|listing", re.I),
    )
    for el in containers:
        link = el.find("a", href=True)
        # Try heading then link text as title
        title_el = el.find(re.compile(r"h[1-6]|strong"), class_=re.compile(r"title|name|role|position", re.I))
        if not title_el:
            title_el = el.find(re.compile(r"h[1-6]"))
        if not title_el and link:
            title_el = link

        if not title_el:
            continue

        title = title_el.get_text(strip=True)
        if not title or title in seen_titles or len(title) > 180:
            continue
        seen_titles.add(title)

        href = urljoin(url, link["href"]) if link else url
        jobs.append({"title": title, "location": "", "url": href, "ats_id": None})

    return jobs


# -----------------------------------------------------------------------
# Public interface
# -----------------------------------------------------------------------

_ATS_FETCHERS = {
    "greenhouse":      lambda t: _fetch_greenhouse(t),
    "lever":           lambda t: _fetch_lever(t),
    "personio":        lambda t: _fetch_personio(t),
    "smartrecruiters": lambda t: _fetch_smartrecruiters(t),
    "workday":         lambda t: _fetch_workday(t),
    "ashby":           lambda t: _fetch_ashby(t),
    "teamtailor":      lambda t: _fetch_teamtailor(t),
    "recruitee":       lambda t: _fetch_recruitee(t),
    "successfactors":  lambda t: _fetch_successfactors(t),
    "workable":        lambda t: _fetch_workable(t),
    # pinpoint and jobvite: fall through to generic HTML for now
}


def fetch_jobs_for_company(resolved: dict) -> list[dict]:
    """
    Fetch all jobs for one resolved company entry.
    Raises RuntimeError on failure (caller is expected to catch per-company).
    """
    company = resolved["company"]
    ats = resolved.get("ats")
    token = resolved.get("token")
    url = resolved.get("careers_url", "")

    if not ats or resolved.get("status") != "resolved":
        return []

    try:
        fetcher = _ATS_FETCHERS.get(ats)
        if fetcher:
            raw = fetcher(token)
        elif url:
            # No dedicated fetcher (includes generic_html, jobvite, join, pinpoint, etc.)
            # Fall back to HTML scraping on the careers page.
            if ats != "generic_html":
                log.debug(f"{company}: no dedicated fetcher for ATS '{ats}', using HTML fallback")
            raw = _fetch_generic_html(url)
        else:
            log.warning(f"{company}: unhandled ATS type '{ats}' and no careers URL")
            return []
    except Exception as e:
        raise RuntimeError(f"{company} ({ats}): {e}") from e

    return _normalise(company, raw)
