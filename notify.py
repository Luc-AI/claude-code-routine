"""
State management and email notification.

State file (state/seen_jobs.json) schema per entry:
  {
    "<job_id>": {
      "job_id": str,
      "title": str,
      "company": str,
      "url": str,
      "first_seen": "YYYY-MM-DD",
      "last_confirmed_open": "YYYY-MM-DD"
    }
  }

Jobs not seen for STATE_PRUNE_DAYS days are pruned so they can re-alert
if a company re-posts the same role later.
"""

import json
import logging
import os
from collections import defaultdict
from datetime import date, timedelta

log = logging.getLogger(__name__)

RECIPIENT = "heer.luca@gmail.com"
STATE_PRUNE_DAYS = 60


# -----------------------------------------------------------------------
# State I/O
# -----------------------------------------------------------------------

def load_state(state_path: str) -> dict:
    if os.path.exists(state_path):
        with open(state_path) as f:
            return json.load(f)
    return {}


def save_state(state_path: str, state: dict) -> None:
    os.makedirs(os.path.dirname(state_path) or ".", exist_ok=True)
    with open(state_path, "w") as f:
        json.dump(state, f, indent=2, default=str)
    log.debug(f"State saved: {len(state)} tracked jobs -> {state_path}")


# -----------------------------------------------------------------------
# Diff + state update
# -----------------------------------------------------------------------

def compute_new_jobs(matched_jobs: list[dict], state: dict) -> list[dict]:
    """Return jobs whose job_id is not already in state."""
    return [j for j in matched_jobs if j["job_id"] not in state]


def update_state(
    state: dict, matched_jobs: list[dict], _new_jobs: list[dict]
) -> dict:
    """
    Merge currently matched jobs into state.
    - Existing entries get their last_confirmed_open refreshed.
    - New entries are added.
    - Entries not seen for STATE_PRUNE_DAYS days are pruned.
    """
    today = date.today().isoformat()
    updated = dict(state)

    for job in matched_jobs:
        jid = job["job_id"]
        if jid in updated:
            updated[jid]["last_confirmed_open"] = today
        else:
            updated[jid] = {
                "job_id": jid,
                "title": job["title"],
                "company": job["company"],
                "url": job["url"],
                "first_seen": job.get("first_seen", today),
                "last_confirmed_open": today,
            }

    cutoff = (date.today() - timedelta(days=STATE_PRUNE_DAYS)).isoformat()
    before = len(updated)
    updated = {
        jid: entry
        for jid, entry in updated.items()
        if entry.get("last_confirmed_open", "9999-99-99") >= cutoff
    }
    pruned = before - len(updated)
    if pruned:
        log.info(f"Pruned {pruned} stale job(s) (not seen in {STATE_PRUNE_DAYS} days)")

    return updated


# -----------------------------------------------------------------------
# Email composition
# -----------------------------------------------------------------------

def _compose_digest(
    new_jobs: list[dict],
    unresolved_companies: list[str],
    total_checked: int,
) -> tuple[str, str]:
    today_str = date.today().strftime("%d.%m.%Y")
    n = len(new_jobs)

    subject = f"Neue PM/PO-Stellen: {n} neue Treffer ({today_str})"

    lines: list[str] = [
        f"{n} neue passende Stelle{'n' if n != 1 else ''} gefunden (Stand: {today_str})",
        "",
    ]

    # Group by company, sorted alphabetically
    by_company: dict[str, list[dict]] = defaultdict(list)
    for job in new_jobs:
        by_company[job["company"]].append(job)

    for company in sorted(by_company):
        lines.append(f"-- {company} --")
        for job in by_company[company]:
            loc = job.get("location") or "Standort unbekannt"
            lines.append(f"  * {job['title']} | {loc}")
            url = job.get("url", "").strip()
            if url:
                lines.append(f"    {url}")
        lines.append("")

    n_unreachable = len(unresolved_companies)
    lines.append(
        f"Geprueft: {total_checked} Firma(en)  |  "
        f"Nicht erreichbar: {n_unreachable} (siehe unten)"
        if n_unreachable
        else f"Geprueft: {total_checked} Firma(en)  |  Alle erreichbar"
    )

    if unresolved_companies:
        lines.append("")
        lines.append("Nicht pruefbar diesen Run:")
        for name in sorted(unresolved_companies):
            lines.append(f"  - {name}")

    return subject, "\n".join(lines)


# -----------------------------------------------------------------------
# Public interface
# -----------------------------------------------------------------------

def send_digest(
    new_jobs: list[dict],
    unresolved_companies: list[str],
    total_checked: int,
) -> None:
    """Compose and send the digest email. Raises on send failure."""
    from gmail_send import send_email  # import here to keep dry-run clean

    subject, body = _compose_digest(new_jobs, unresolved_companies, total_checked)
    send_email(RECIPIENT, subject, body)
    log.info(f"Digest sent: {len(new_jobs)} new job(s) -> {RECIPIENT}")


def preview_digest(
    new_jobs: list[dict],
    unresolved_companies: list[str],
    total_checked: int,
) -> None:
    """Print the email that would be sent (dry-run mode)."""
    subject, body = _compose_digest(new_jobs, unresolved_companies, total_checked)
    print()
    print("=" * 70)
    print(f"[DRY-RUN] Subject: {subject}")
    print("-" * 70)
    print(body)
    print("=" * 70)


def write_pending_email(
    new_jobs: list[dict],
    unresolved_companies: list[str],
    total_checked: int,
    path: str,
) -> None:
    """
    Write the composed email as JSON to `path` instead of sending it.
    Intended for use with the Gmail MCP connector: after running with
    --output-email, read the file and call mcp__Gmail__create_draft with
    the `to`, `subject`, and `body` fields.
    """
    subject, body = _compose_digest(new_jobs, unresolved_companies, total_checked)
    payload = {
        "to": [RECIPIENT],
        "subject": subject,
        "body": body,
        "new_job_count": len(new_jobs),
        "composed_at": date.today().isoformat(),
    }
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    log.info(f"Pending email written to '{path}' ({len(new_jobs)} new job(s))")
