"""
Gmail sending helper.

Two backends are supported, tried in order:

1. Gmail API (google-api-python-client) -- the primary backend for cron jobs.
   Requires a one-time OAuth setup via setup_gmail_auth.py.
   Token auto-refreshes on each run.

   Environment variables (optional overrides):
     GMAIL_TOKEN_PATH       -- OAuth token file (default: ~/.config/gm_token.json)
     GMAIL_CREDENTIALS_PATH -- OAuth client secrets (default: ~/.config/gm_credentials.json)

   Run setup_gmail_auth.py once on the machine that will run the cron job.

2. Draft fallback -- when GMAIL_DRAFT_ONLY=1 is set, or when the API send
   fails and the token is available, writes the email to
   state/pending_email.json for manual review / MCP-based dispatch.

See README.md for full setup instructions.
"""

import base64
import json
import logging
import os
from email.mime.text import MIMEText

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

TOKEN_PATH = os.environ.get(
    "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
)
CREDENTIALS_PATH = os.environ.get(
    "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
)

# Set GMAIL_DRAFT_ONLY=1 to skip actual send and just write the pending file.
DRAFT_ONLY = os.environ.get("GMAIL_DRAFT_ONLY", "").strip() in ("1", "true", "yes")


def _get_service():
    """Build an authenticated Gmail API service object."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = None

    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            log.debug("Refreshing expired Gmail token")
            creds.refresh(Request())
            with open(TOKEN_PATH, "w") as f:
                f.write(creds.to_json())
        else:
            raise RuntimeError(
                f"No valid Gmail token found at '{TOKEN_PATH}'. "
                "Run:  python setup_gmail_auth.py  to authenticate once."
            )

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _write_pending(to: str, subject: str, body_text: str) -> None:
    """
    Write email content to state/pending_email.json so it can be reviewed
    or dispatched manually (e.g. via the Gmail MCP connector in Claude Code).
    """
    pending = {
        "to": to,
        "subject": subject,
        "body": body_text,
    }
    path = os.path.join("state", "pending_email.json")
    os.makedirs("state", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(pending, f, indent=2, ensure_ascii=False)
    log.info(f"Email content saved to {path} for manual review.")


def send_email(to: str, subject: str, body_text: str) -> None:
    """
    Send a plain-text email.

    Tries the Gmail API first. Falls back to writing a pending file if
    GMAIL_DRAFT_ONLY=1 or if the API is unavailable.
    """
    if DRAFT_ONLY:
        log.info("GMAIL_DRAFT_ONLY=1: skipping API send, writing pending file.")
        _write_pending(to, subject, body_text)
        return

    try:
        service = _get_service()
        msg = MIMEText(body_text, "plain", "utf-8")
        msg["to"] = to
        msg["subject"] = subject
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        service.users().messages().send(userId="me", body={"raw": raw}).execute()
        log.info(f"Email sent to {to} | subject: {subject}")
    except RuntimeError:
        # Token not configured -- write pending file so the email isn't lost
        log.warning(
            "Gmail API token not configured. "
            "Writing email to state/pending_email.json instead. "
            "Run setup_gmail_auth.py for autonomous sending."
        )
        _write_pending(to, subject, body_text)
        raise
