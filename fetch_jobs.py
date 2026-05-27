"""
Fetch job listings from each resolved career source.
Normalises results to: {company, title, location, url, job_id, first_seen}.

Each ATS section maps the platform's native schema to this common shape.
Per-company errors are caught and re-raised with context; callers should
wrap individual company fetches in try/except.
"""

import hashlib
import json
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
_today = date.today().isoformat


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
    jobs: list[dict] = []
    offset = 0
    page_size = 100
    while True:
        data = _get(
            f"https://api.smartrecruiters.com/v1/companies/{token}/postings"
            f"?limit={page_size}&offset={offset}"
        ).json()
        content = data.get("content", [])
        for j in content:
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
        total_found = data.get("totalFound", len(jobs))
        offset += len(content)
        if not content or offset >= total_found:
            break
    return jobs


def _fetch_workday(token: dict) -> list[dict]:
    tenant = token.get("tenant", "")
    dc = token.get("dc", "wd3")
    site = token.get("site", "")

    # The Workday CXS API endpoint -- paginate in batches of 20 (WD default).
    api_url = f"https://{tenant}.{dc}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    base_url = f"https://{tenant}.{dc}.myworkdayjobs.com"

    all_jobs: list[dict] = []
    offset = 0
    page_size = 20  # Workday's stable page size

    while True:
        payload = {"limit": page_size, "offset": offset, "searchText": ""}
        resp = requests.post(
            api_url,
            json=payload,
            headers={**HEADERS, "Content-Type": "application/json"},
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        postings = data.get("jobPostings", [])
        total = data.get("total", 0)

        for j in postings:
            path = j.get("externalPath", "")
            bullet = j.get("bulletFields", [])
            ats_id = bullet[0] if bullet else (path.split("/")[-1] or path)
            all_jobs.append(
                {
                    "title": j.get("title", ""),
                    "location": j.get("locationsText", ""),
                    "url": base_url + path if path else base_url,
                    "ats_id": ats_id,
                }
            )

        offset += len(postings)
        if not postings or offset >= total:
            break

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
    Teamtailor career pages.  Strategy (in order):
      1. JSON-LD <script type="application/ld+json"> blocks on /jobs page.
      2. HTML scraping of job links from the /jobs page.
    Teamtailor does not expose a public JSON API without a private key.
    """
    base = f"https://{token}.teamtailor.com" if not token.startswith("http") else token
    jobs_url = base.rstrip("/") + "/jobs"

    try:
        resp = requests.get(jobs_url, headers=HEADERS, timeout=TIMEOUT)
        if resp.status_code != 200:
            return []
    except requests.RequestException:
        return []

    soup = BeautifulSoup(resp.text, "lxml")
    jobs: list[dict] = []

    # --- Strategy 1: JSON-LD structured data ---
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            payload = json.loads(script.string or "")
            # May be a single object or a list
            items = payload if isinstance(payload, list) else [payload]
            for item in items:
                if item.get("@type") == "JobPosting":
                    loc_block = item.get("jobLocation") or {}
                    if isinstance(loc_block, list):
                        loc_block = loc_block[0] if loc_block else {}
                    addr = loc_block.get("address") or {}
                    city = addr.get("addressLocality", "")
                    country = addr.get("addressCountry", "")
                    location = ", ".join(filter(None, [city, country]))
                    jobs.append(
                        {
                            "title": item.get("title", ""),
                            "location": location,
                            "url": item.get("url", ""),
                            "ats_id": None,
                        }
                    )
        except Exception:
            pass

    if jobs:
        return jobs

    # --- Strategy 2: HTML link scraping ---
    for el in soup.find_all(
        ["li", "div", "article"],
        class_=re.compile(r"job|position|posting|opening|vacancy|role", re.I),
    ):
        link = el.find("a", href=True)
        title_el = el.find(
            re.compile(r"h[1-6]|span|strong"),
            class_=re.compile(r"title|name|role|position", re.I),
        )
        if not title_el and link:
            title_el = link
        if not title_el:
            continue
        title = title_el.get_text(strip=True)
        if not title:
            continue
        href = urljoin(jobs_url, link["href"]) if link else jobs_url
        jobs.append({"title": title, "location": "", "url": href, "ats_id": None})

    return jobs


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
    "greenhouse": lambda t: _fetch_greenhouse(t),
    "lever": lambda t: _fetch_lever(t),
    "personio": lambda t: _fetch_personio(t),
    "smartrecruiters": lambda t: _fetch_smartrecruiters(t),
    "workday": lambda t: _fetch_workday(t),
    "ashby": lambda t: _fetch_ashby(t),
    "teamtailor": lambda t: _fetch_teamtailor(t),
    "recruitee": lambda t: _fetch_recruitee(t),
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
