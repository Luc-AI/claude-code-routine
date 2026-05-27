"""
State management, email composition, and notification dispatch.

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

Email dispatch is intentionally NOT done here. run.py writes a
state/pending_email.json file; the Claude Code layer sends it via the
Gmail MCP connector (mcp__Gmail__create_draft).
"""

import json
import logging
import os
from collections import defaultdict
from datetime import date, timedelta

log = logging.getLogger(__name__)

RECIPIENT = "heer.luca@gmail.com"
STATE_PRUNE_DAYS = 60
PENDING_EMAIL_PATH = "state/pending_email.json"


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

def compose_digest(
    new_jobs: list[dict],
    unresolved_companies: list[str],
    total_checked: int,
) -> tuple[str, str]:
    """
    Returns (subject, plain_text_body).
    Called both for actual dispatch and for dry-run preview.
    """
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
    )

    if unresolved_companies:
        lines.append("")
        lines.append("Nicht pruefbar diesen Run:")
        for name in sorted(unresolved_companies):
            lines.append(f"  - {name}")

    return subject, "\n".join(lines)


# -----------------------------------------------------------------------
# Pending-email file (read by the Claude Code layer for Gmail dispatch)
# -----------------------------------------------------------------------

def write_pending_email(
    new_jobs: list[dict],
    unresolved_companies: list[str],
    total_checked: int,
    pending_path: str = PENDING_EMAIL_PATH,
) -> None:
    """
    Write the digest payload to pending_path as JSON.
    The Claude Code orchestrator reads this and sends via mcp__Gmail__create_draft.
    Any previously pending unsent email is replaced (idempotent).
    """
    subject, body = compose_digest(new_jobs, unresolved_companies, total_checked)

    payload = {
        "to": RECIPIENT,
        "subject": subject,
        "body": body,
        "new_jobs_count": len(new_jobs),
        "created_at": date.today().isoformat(),
        "sent": False,
    }

    os.makedirs(os.path.dirname(pending_path) or ".", exist_ok=True)
    with open(pending_path, "w") as f:
        json.dump(payload, f, indent=2)
    log.info(f"Pending email written to {pending_path} ({len(new_jobs)} new job(s))")


def mark_email_sent(pending_path: str = PENDING_EMAIL_PATH) -> None:
    """Update the pending file to record that the draft was dispatched."""
    if not os.path.exists(pending_path):
        return
    with open(pending_path) as f:
        payload = json.load(f)
    payload["sent"] = True
    with open(pending_path, "w") as f:
        json.dump(payload, f, indent=2)
    log.debug(f"Marked {pending_path} as sent")


def load_pending_email(pending_path: str = PENDING_EMAIL_PATH) -> dict | None:
    """Return pending email payload if it exists and has not been sent."""
    if not os.path.exists(pending_path):
        return None
    with open(pending_path) as f:
        payload = json.load(f)
    return payload if not payload.get("sent") else None


# -----------------------------------------------------------------------
# Dry-run preview
# -----------------------------------------------------------------------

def preview_digest(
    new_jobs: list[dict],
    unresolved_companies: list[str],
    total_checked: int,
) -> None:
    """Print the email that would be sent (dry-run mode)."""
    subject, body = compose_digest(new_jobs, unresolved_companies, total_checked)
    print()
    print("=" * 70)
    print(f"[DRY-RUN] Subject: {subject}")
    print("-" * 70)
    print(body)
    print("=" * 70)
