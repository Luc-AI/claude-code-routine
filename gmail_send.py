"""
Gmail sending helper - two backends, selected by GMAIL_SEND_MODE env var:

  GMAIL_SEND_MODE=connector  (default)
    Writes the email to outbox/pending_email.json.  When the routine is run
    through Claude Code the orchestrating Claude process reads this file and
    sends via the authenticated Gmail connector (MCP).  The crontab should
    chain a 'claude' CLI call after 'python run.py' -- see README.md.

  GMAIL_SEND_MODE=oauth
    Sends directly via the Gmail API using an OAuth2 token stored at
    GMAIL_TOKEN_PATH (default: ~/.config/gm_token.json).
    Run setup_gmail_auth.py once to generate the token.
    Use this mode for fully headless cron jobs that cannot call 'claude'.

Set the mode in the shell that runs the cron job, e.g.:
  export GMAIL_SEND_MODE=oauth
"""

import base64
import json
import logging
import os
from datetime import date
from email.mime.text import MIMEText
from pathlib import Path

log = logging.getLogger(__name__)

OUTBOX_PATH = "outbox/pending_email.json"
SEND_MODE = os.environ.get("GMAIL_SEND_MODE", "connector").lower()

# OAuth2 paths (only used in 'oauth' mode)
TOKEN_PATH = os.environ.get(
    "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
)
CREDENTIALS_PATH = os.environ.get(
    "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
)
SCOPES = ["https://www.googleapis.com/auth/gmail.send"]


# ---------------------------------------------------------------------------
# Connector mode (default): write to outbox for Claude to pick up
# ---------------------------------------------------------------------------

def _write_outbox(to: str, subject: str, body_text: str) -> None:
    """
    Persist the pending email to outbox/pending_email.json.
    Claude Code reads this file and creates a Gmail draft via the
    authenticated Gmail connector (MCP tool: Gmail__create_draft).
    """
    Path(OUTBOX_PATH).parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "to": to,
        "subject": subject,
        "body": body_text,
        "queued_at": date.today().isoformat(),
    }
    with open(OUTBOX_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    log.info(
        f"Email queued to outbox: {OUTBOX_PATH} "
        "(Claude will send via Gmail connector on next interaction)"
    )


# ---------------------------------------------------------------------------
# OAuth2 mode: send directly via Gmail API
# ---------------------------------------------------------------------------

def _oauth_get_service():
    try:
        from google.auth.transport.requests import Request  # noqa: PLC0415
        from google.oauth2.credentials import Credentials  # noqa: PLC0415
        from googleapiclient.discovery import build  # noqa: PLC0415
    except ImportError as exc:
        raise RuntimeError(
            "google-api-python-client not installed. "
            "Run: pip install -r requirements.txt"
        ) from exc

    creds = None
    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            log.debug("Refreshing expired Gmail OAuth2 token")
            creds.refresh(Request())
            with open(TOKEN_PATH, "w") as f:
                f.write(creds.to_json())
        else:
            raise RuntimeError(
                f"No valid Gmail OAuth2 token at '{TOKEN_PATH}'. "
                "Run:  python setup_gmail_auth.py  to authenticate, "
                "or set GMAIL_SEND_MODE=connector to use the Gmail connector instead."
            )

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _send_oauth(to: str, subject: str, body_text: str) -> None:
    service = _oauth_get_service()
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent via OAuth2 to {to} | subject: {subject}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def send_email(to: str, subject: str, body_text: str) -> None:
    """
    Send (or queue) a plain-text email.

    Behaviour depends on GMAIL_SEND_MODE:
      'connector' (default): writes to outbox/pending_email.json
      'oauth':               sends immediately via Gmail API + OAuth2 token
    """
    if SEND_MODE == "oauth":
        _send_oauth(to, subject, body_text)
    else:
        # Default: connector mode
        _write_outbox(to, subject, body_text)


def read_pending_outbox() -> dict | None:
    """
    Return the pending email from outbox, or None if the outbox is empty.
    Used by Claude (in interactive sessions) to retrieve what to send.
    """
    if os.path.exists(OUTBOX_PATH):
        with open(OUTBOX_PATH, encoding="utf-8") as f:
            return json.load(f)
    return None


def clear_outbox() -> None:
    """Delete the outbox file after the email has been dispatched."""
    if os.path.exists(OUTBOX_PATH):
        os.remove(OUTBOX_PATH)
        log.debug("Outbox cleared.")
