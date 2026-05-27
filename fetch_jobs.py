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
from datetime import date
from urllib.parse import urljoin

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
    """Try the Personio public job board API in multiple formats."""
    bases = [
        f"https://{token}.jobs.personio.de",
        f"https://{token}.jobs.personio.com",
    ]
    for base in bases:
        # Try the v1 positions endpoint (modern Personio)
        for path in [
            "/en/api/v1/positions",
            "/de/api/v1/positions",
            "/api/v1/positions",
        ]:
            try:
                resp = requests.get(base + path, headers=HEADERS, timeout=TIMEOUT)
                if resp.status_code == 200:
                    payload = resp.json()
                    items = payload if isinstance(payload, list) else payload.get("positions", [])
                    jobs = []
                    for j in items:
                        office = j.get("office") or {}
                        if isinstance(office, dict):
                            loc = office.get("name", "")
                        else:
                            loc = str(office)
                        jid = str(j.get("id", ""))
                        jobs.append(
                            {
                                "title": j.get("name", j.get("title", "")),
                                "location": loc,
                                "url": f"{base}/job/{jid}",
                                "ats_id": jid,
                            }
                        )
                    if jobs:
                        return jobs
            except Exception:
                pass

        # Try the older search.json endpoint
        for path in ["/search.json?language=en", "/search.json"]:
            try:
                resp = requests.get(base + path, headers=HEADERS, timeout=TIMEOUT)
                if resp.status_code == 200:
                    payload = resp.json()
                    items = payload if isinstance(payload, list) else payload.get("positions", payload.get("jobs", []))
                    jobs = []
                    for j in items:
                        office = j.get("office") or {}
                        if isinstance(office, dict):
                            loc = office.get("name", "")
                        else:
                            loc = str(office)
                        jid = str(j.get("id", ""))
                        jobs.append(
                            {
                                "title": j.get("name", j.get("title", "")),
                                "location": loc,
                                "url": f"{base}/job/{jid}",
                                "ats_id": jid,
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
    """Fetch all pages from SmartRecruiters (100 per page)."""
    all_jobs: list[dict] = []
    offset = 0
    limit = 100
    while True:
        data = _get(
            f"https://api.smartrecruiters.com/v1/companies/{token}/postings"
            f"?limit={limit}&offset={offset}"
        ).json()
        content = data.get("content", [])
        for j in content:
            loc = j.get("location") or {}
            city = loc.get("city", "")
            country = loc.get("country", "")
            location = ", ".join(filter(None, [city, country]))
            all_jobs.append(
                {
                    "title": j.get("name", ""),
                    "location": location,
                    "url": j.get("ref", ""),
                    "ats_id": str(j.get("id", "")),
                }
            )
        total = data.get("totalFound", len(content))
        offset += limit
        if offset >= total or not content:
            break
        time.sleep(0.5)
    return all_jobs


def _fetch_workday(token: dict) -> list[dict]:
    """Fetch all pages from Workday CXS API (100 per request)."""
    tenant = token.get("tenant", "")
    dc = token.get("dc", "wd3")
    site = token.get("site", "")

    api_url = f"https://{tenant}.{dc}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    base_url = f"https://{tenant}.{dc}.myworkdayjobs.com"

    all_jobs: list[dict] = []
    offset = 0
    limit = 100

    while True:
        payload = {"limit": limit, "offset": offset, "searchText": ""}
        resp = requests.post(
            api_url,
            json=payload,
            headers={**HEADERS, "Content-Type": "application/json"},
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()

        postings = data.get("jobPostings", [])
        for j in postings:
            path = j.get("externalPath", "")
            # Workday's bulletFields[0] is typically the requisition ID
            bullet = j.get("bulletFields", [])
            ats_id = bullet[0] if bullet else path.split("/")[-1]
            all_jobs.append(
                {
                    "title": j.get("title", ""),
                    "location": j.get("locationsText", ""),
                    "url": base_url + path if path else base_url,
                    "ats_id": ats_id,
                }
            )

        total = data.get("total", len(postings))
        offset += limit
        if offset >= total or not postings:
            break
        time.sleep(0.5)

    return all_jobs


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
    Teamtailor public job feed. Works on <company>.teamtailor.com subdomains.
    Some companies use custom domains; those fall through to generic HTML.
    """
    base = f"https://{token}.teamtailor.com" if not token.startswith("http") else token
    try:
        resp = requests.get(
            f"{base}/jobs.json",
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        if resp.status_code == 200:
            data = resp.json()
            jobs = []
            for j in data.get("jobs", data if isinstance(data, list) else []):
                attrs = j.get("attributes", j)
                jobs.append(
                    {
                        "title": attrs.get("title", ""),
                        "location": attrs.get("location", ""),
                        "url": attrs.get("career-site-url", attrs.get("url", "")),
                        "ats_id": str(j.get("id", "")),
                    }
                )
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


def _fetch_join(token: str) -> list[dict]:
    """
    Join.com public API. The token is the subdomain (company slug).
    Endpoint: https://api.join.com/v1/companies/<slug>/jobs
    Falls back to scraping if API returns nothing.
    """
    try:
        # Join.com does not have a fully public JSON API; try the jobs page as JSON
        base = f"https://{token}.join.com"
        resp = requests.get(
            f"{base}/jobs",
            headers={**HEADERS, "Accept": "application/json"},
            timeout=TIMEOUT,
        )
        if resp.status_code == 200:
            try:
                data = resp.json()
                jobs = []
                items = data if isinstance(data, list) else data.get("jobs", data.get("data", []))
                for j in items:
                    jobs.append(
                        {
                            "title": j.get("title", j.get("name", "")),
                            "location": j.get("location", j.get("city", "")),
                            "url": j.get("url", j.get("link", f"{base}/jobs")),
                            "ats_id": str(j.get("id", "")),
                        }
                    )
                if jobs:
                    return jobs
            except Exception:
                pass
            # Fall back to HTML scraping if JSON didn't work
            return _fetch_generic_html(f"{base}/jobs")
    except Exception:
        pass
    return []


def _fetch_successfactors(token: str) -> list[dict]:
    """
    SAP SuccessFactors: try the public OData jobs endpoint.
    Token is typically the company code (companyID).
    """
    try:
        url = (
            f"https://careersns.successfactors.com/career?company={token}"
            f"&career_ns=job_listing&navBarLevel=JOB_SEARCH"
        )
        # SuccessFactors does not have a public JSON API; fall back to HTML
        return _fetch_generic_html(url)
    except Exception:
        return []


def _fetch_generic_html(url: str) -> list[dict]:
    """
    Last-resort HTML scraper for plain career pages.
    Raises ValueError if the page looks JS-rendered (nearly empty body).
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
        title_el = el.find(
            re.compile(r"h[1-6]|strong"),
            class_=re.compile(r"title|name|role|position", re.I)
        )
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
    "join":            lambda t: _fetch_join(t),
    "successfactors":  lambda t: _fetch_successfactors(t),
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
        elif ats == "generic_html" and url:
            raw = _fetch_generic_html(url)
        else:
            log.warning(f"{company}: unhandled ATS type '{ats}'")
            return []
    except Exception as e:
        raise RuntimeError(f"{company} ({ats}): {e}") from e

    return _normalise(company, raw)
