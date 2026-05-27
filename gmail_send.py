"""
Gmail sending helper.

Two send paths are provided:

PATH 1 -- Google Gmail API (OAuth2)  [for cron / unattended execution]
  Reads token from GMAIL_TOKEN_PATH  (default: ~/.config/gm_token.json).
  Run setup_gmail_auth.py once to obtain the token.
  The token auto-refreshes on each cron run.

PATH 2 -- Pending-email file  [for Claude Code sessions]
  When the Google API credentials are not present, send_email() writes the
  email to state/pending_email.json instead of raising.  Claude can then
  read that file in the same session and dispatch via the Gmail MCP connector.

Set GMAIL_SEND_MODE=google_api  to force path 1 (default when token exists).
Set GMAIL_SEND_MODE=pending_file to force path 2.

The pending-email file is cleared after a successful send in either path so
repeated runs never double-send.
"""

import base64
import json
import logging
import os
from datetime import date
from email.mime.text import MIMEText

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

TOKEN_PATH = os.environ.get(
    "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
)
CREDENTIALS_PATH = os.environ.get(
    "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
)

# When running inside a Claude Code session without Google API creds, the
# email content is staged here for Claude to pick up and send via MCP.
PENDING_EMAIL_PATH = os.environ.get(
    "PENDING_EMAIL_PATH", "state/pending_email.json"
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _google_api_available() -> bool:
    """Return True if a valid token file exists."""
    return os.path.exists(TOKEN_PATH)


def _send_via_google_api(to: str, subject: str, body_text: str) -> None:
    """Send a plain-text email via the Gmail REST API using stored OAuth2 token."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise RuntimeError(
            "google-api-python-client is not installed. "
            "Run:  pip install google-api-python-client google-auth  "
            "or switch to GMAIL_SEND_MODE=pending_file."
        ) from exc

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

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent via Google API | to: {to} | subject: {subject}")


def _stage_pending_email(to: str, subject: str, body_text: str) -> None:
    """
    Write email metadata to PENDING_EMAIL_PATH so a Claude Code session can
    pick it up and dispatch via the Gmail MCP connector (mcp__Gmail__create_draft
    or a future send tool).
    """
    os.makedirs(os.path.dirname(PENDING_EMAIL_PATH) or ".", exist_ok=True)
    payload = {
        "to": to,
        "subject": subject,
        "body": body_text,
        "staged_at": date.today().isoformat(),
    }
    with open(PENDING_EMAIL_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    log.info(
        f"Email staged to '{PENDING_EMAIL_PATH}' for Claude to send via Gmail connector. "
        f"Subject: {subject}"
    )


def clear_pending_email() -> None:
    """Remove the pending-email staging file after a successful send."""
    if os.path.exists(PENDING_EMAIL_PATH):
        os.remove(PENDING_EMAIL_PATH)
        log.debug(f"Cleared pending email file: {PENDING_EMAIL_PATH}")


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def send_email(to: str, subject: str, body_text: str) -> None:
    """
    Send a plain-text email.

    Decision order:
      1. If GMAIL_SEND_MODE=pending_file, always stage.
      2. If GMAIL_SEND_MODE=google_api (or unset) and a token exists, use API.
      3. Otherwise stage to pending file (requires manual Claude dispatch).
    """
    mode = os.environ.get("GMAIL_SEND_MODE", "").lower()

    if mode == "pending_file":
        _stage_pending_email(to, subject, body_text)
        return

    if mode == "google_api" or _google_api_available():
        _send_via_google_api(to, subject, body_text)
        clear_pending_email()  # clean up any stale staged file
        return

    # No Google API credentials available -- stage for Claude to send.
    log.warning(
        "No Gmail OAuth token found at '%s'. "
        "Staging email for manual dispatch via Claude + Gmail connector.",
        TOKEN_PATH,
    )
    _stage_pending_email(to, subject, body_text)
