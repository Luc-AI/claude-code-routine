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

Pending email file (state/pending_email.json) -- written when there are new
jobs to report and we are not in dry-run mode.  Claude (or a standalone cron
script) reads this file and sends/creates-draft accordingly, then clears it.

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
# Pending email helpers (MCP handoff)
# -----------------------------------------------------------------------

def write_pending_email(to: str, subject: str, body: str) -> None:
    """
    Write the composed email to state/pending_email.json so that Claude
    (the routine executor) can pick it up and create a Gmail draft via MCP.
    Also works as a reliable retry mechanism: if Claude fails to create the
    draft, the file persists and will be retried on the next invocation.
    """
    os.makedirs("state", exist_ok=True)
    payload = {
        "to": to,
        "subject": subject,
        "body": body,
        "written_at": date.today().isoformat(),
    }
    with open(PENDING_EMAIL_PATH, "w") as f:
        json.dump(payload, f, indent=2)
    log.info(f"Pending email written to {PENDING_EMAIL_PATH}")


def load_pending_email() -> dict | None:
    """Return the pending email payload dict, or None if no file exists."""
    if os.path.exists(PENDING_EMAIL_PATH):
        with open(PENDING_EMAIL_PATH) as f:
            return json.load(f)
    return None


def clear_pending_email() -> None:
    """Remove the pending email file after it has been sent/drafted."""
    if os.path.exists(PENDING_EMAIL_PATH):
        os.remove(PENDING_EMAIL_PATH)
        log.debug(f"Cleared {PENDING_EMAIL_PATH}")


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
    """Return (subject, body) for the digest email."""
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
        f"Nicht erreichbar: {n_unreachable}"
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

def prepare_digest(
    new_jobs: list[dict],
    unresolved_companies: list[str],
    total_checked: int,
    dry_run: bool = False,
) -> tuple[str, str] | None:
    """
    Compose the digest and (unless dry_run) write it to the pending email
    file so Claude can create a Gmail draft via MCP.

    Returns (subject, body) so callers can also try an OAuth send if they want.
    Returns None if there are no new jobs.
    """
    if not new_jobs:
        return None

    subject, body = compose_digest(new_jobs, unresolved_companies, total_checked)

    if dry_run:
        _print_preview(subject, body)
    else:
        write_pending_email(RECIPIENT, subject, body)

    return subject, body


def send_via_oauth(subject: str, body: str) -> None:
    """
    Send the email via the Gmail API using stored OAuth2 credentials.
    Only needed for standalone cron use; the Claude Code Routine uses MCP instead.
    Raises RuntimeError if the gmail_send module or credentials are unavailable.
    """
    try:
        from gmail_send import send_email  # noqa: PLC0415
    except ImportError as e:
        raise RuntimeError(
            "gmail_send dependencies not installed (google-api-python-client etc). "
            "Install the optional [oauth] extras or use MCP mode instead."
        ) from e

    send_email(RECIPIENT, subject, body)
    log.info(f"Email sent via OAuth to {RECIPIENT} | subject: {subject}")


def _print_preview(subject: str, body: str) -> None:
    """Print the email preview for dry-run mode."""
    print()
    print("=" * 70)
    print(f"[DRY-RUN] Subject: {subject}")
    print("-" * 70)
    print(body)
    print("=" * 70)
