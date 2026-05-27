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
    tenant = token.get("tenant", "")
    dc = token.get("dc", "wd3")
    site = token.get("site", "")

    # The Workday CXS API endpoint
    api_url = f"https://{tenant}.{dc}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"

    payload = {"limit": 100, "offset": 0, "searchText": ""}
    resp = requests.post(
        api_url,
        json=payload,
        headers={**HEADERS, "Content-Type": "application/json"},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()

    base_url = f"https://{tenant}.{dc}.myworkdayjobs.com"
    jobs = []
    for j in resp.json().get("jobPostings", []):
        path = j.get("externalPath", "")
        bullet = j.get("bulletFields", [])
        ats_id = bullet[0] if bullet else path.split("/")[-1]
        jobs.append(
            {
                "title": j.get("title", ""),
                "location": j.get("locationsText", ""),
                "url": base_url + path if path else base_url,
                "ats_id": ats_id,
            }
        )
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
    Teamtailor's public job feed. Works on <company>.teamtailor.com subdomains.
    Some companies use custom domains; those fall through to generic HTML.
    """
    base = f"https://{token}.teamtailor.com" if not token.startswith("http") else token
    # Teamtailor exposes jobs.json on their CDN-backed pages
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
    Join.com public job board.  The token is the subdomain slug extracted from
    <company>.join.com.  Join exposes a public JSON API at /api/offers.
    Falls back to HTML scraping if the API returns nothing.
    """
    base = f"https://{token}.join.com" if not token.startswith("http") else token
    try:
        resp = requests.get(f"{base}/api/offers", headers=HEADERS, timeout=TIMEOUT)
        if resp.status_code == 200:
            data = resp.json()
            items = data if isinstance(data, list) else data.get("offers", data.get("jobs", []))
            jobs = []
            for j in items:
                jobs.append({
                    "title": j.get("title", ""),
                    "location": j.get("location", {}).get("city", "") if isinstance(j.get("location"), dict) else str(j.get("location", "")),
                    "url": j.get("url", f"{base}/jobs/{j.get('id', '')}"),
                    "ats_id": str(j.get("id", "")),
                })
            if jobs:
                return jobs
    except Exception:
        pass
    # Fallback to HTML scraping
    return _fetch_generic_html(base)


def _fetch_workable(token: str) -> list[dict]:
    """
    Workable public job board API.
    URL pattern: apply.workable.com/<token>
    API: https://apply.workable.com/api/v3/accounts/<token>/jobs
    """
    try:
        resp = requests.get(
            f"https://apply.workable.com/api/v3/accounts/{token}/jobs",
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        if resp.status_code == 200:
            data = resp.json()
            jobs = []
            for j in data.get("results", []):
                location_parts = filter(None, [j.get("city"), j.get("country")])
                jobs.append({
                    "title": j.get("title", ""),
                    "location": ", ".join(location_parts),
                    "url": f"https://apply.workable.com/{token}/j/{j.get('shortcode', '')}",
                    "ats_id": j.get("shortcode", str(j.get("id", ""))),
                })
            return jobs
    except Exception as e:
        log.debug(f"Workable API failed for {token}: {e}")
    return []


def _fetch_bamboohr(token: str) -> list[dict]:
    """
    BambooHR public job board.
    URL: <company>.bamboohr.com/jobs
    API: https://<company>.bamboohr.com/jobs/embed2.php
    """
    try:
        resp = requests.get(
            f"https://{token}.bamboohr.com/jobs/embed2.php",
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        if resp.status_code == 200:
            soup = BeautifulSoup(resp.text, "lxml")
            jobs = []
            for li in soup.find_all("li", class_=re.compile(r"BambooHR-ATS-Jobs-Item|job", re.I)):
                link = li.find("a", href=True)
                if not link:
                    continue
                title = link.get_text(strip=True)
                location_el = li.find(class_=re.compile(r"location|city", re.I))
                location = location_el.get_text(strip=True) if location_el else ""
                href = link["href"]
                if not href.startswith("http"):
                    href = f"https://{token}.bamboohr.com{href}"
                jobs.append({"title": title, "location": location, "url": href, "ats_id": None})
            return jobs
    except Exception as e:
        log.debug(f"BambooHR embed failed for {token}: {e}")
    return []


def _fetch_successfactors(token: str) -> list[dict]:
    """
    SAP SuccessFactors public job board.
    The token is the tenant/company code extracted from the URL.
    SuccessFactors does not have a clean public JSON API; we use the
    careers.sap.com search endpoint or fall back to HTML scraping.
    """
    # Try the SAP careers public API search
    try:
        resp = requests.get(
            f"https://jobs.sap.com/search/?company={token}&format=json",
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        if resp.status_code == 200 and resp.content:
            data = resp.json()
            jobs = []
            for j in data.get("results", []):
                jobs.append({
                    "title": j.get("title", j.get("name", "")),
                    "location": j.get("location", ""),
                    "url": j.get("url", j.get("apply_url", "")),
                    "ats_id": str(j.get("id", "")),
                })
            if jobs:
                return jobs
    except Exception:
        pass
    # SuccessFactors pages are almost always JS-rendered; log this prominently
    log.warning(
        f"SuccessFactors ({token}): no public JSON API available; "
        "page is likely JS-rendered -- consider manual monitoring"
    )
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
    "greenhouse": _fetch_greenhouse,
    "lever": _fetch_lever,
    "personio": _fetch_personio,
    "smartrecruiters": _fetch_smartrecruiters,
    "workday": _fetch_workday,
    "ashby": _fetch_ashby,
    "teamtailor": _fetch_teamtailor,
    "recruitee": _fetch_recruitee,
    "join": _fetch_join,
    "workable": _fetch_workable,
    "bamboohr": _fetch_bamboohr,
    "successfactors": _fetch_successfactors,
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
