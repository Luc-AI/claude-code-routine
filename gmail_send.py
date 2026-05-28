"""
Gmail send helper.

Two send paths, tried in order:
  1. Google API (google-api-python-client) -- for standalone cron job use.
     Requires a one-time OAuth setup via setup_gmail_auth.py.
     Token file defaults to ~/.config/gm_token.json.
  2. Pending-email file -- when no Google API credentials are present.
     Writes state/pending_email.json so the calling Claude Code session can
     pick it up and send via the Gmail MCP connector (mcp__Gmail__create_draft).

Returns True if the email was dispatched via google-api, False if it was
written to the pending file instead (caller should not double-send).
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

PENDING_EMAIL_PATH = "state/pending_email.json"


def _try_google_api(to: str, subject: str, body_text: str) -> bool:
    """Attempt to send via google-api-python-client. Returns True on success."""
    if not os.path.exists(TOKEN_PATH):
        return False

    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError:
        log.debug("google-api-python-client not installed; skipping google-api send path")
        return False

    try:
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
                with open(TOKEN_PATH, "w") as f:
                    f.write(creds.to_json())
            else:
                log.warning("Gmail token invalid or missing refresh_token; cannot auto-renew")
                return False

        service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        msg = MIMEText(body_text, "plain", "utf-8")
        msg["to"] = to
        msg["subject"] = subject
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        service.users().messages().send(userId="me", body={"raw": raw}).execute()
        log.info(f"Email sent via google-api to {to} | subject: {subject}")
        return True
    except Exception as e:
        log.warning(f"google-api send failed: {e}")
        return False


def _write_pending(to: str, subject: str, body_text: str) -> None:
    """Write email to pending file for MCP-based send by the Claude Code session."""
    os.makedirs(os.path.dirname(PENDING_EMAIL_PATH) or ".", exist_ok=True)
    payload = {
        "to": to,
        "subject": subject,
        "body": body_text,
        "pending_since": date.today().isoformat(),
        "sent_via_google_api": False,
    }
    with open(PENDING_EMAIL_PATH, "w") as f:
        json.dump(payload, f, indent=2)
    log.info(
        f"Pending email written to {PENDING_EMAIL_PATH}. "
        "Claude will send it via the Gmail MCP connector."
    )


def clear_pending() -> None:
    """Remove the pending-email file after a successful MCP send."""
    if os.path.exists(PENDING_EMAIL_PATH):
        os.remove(PENDING_EMAIL_PATH)
        log.debug(f"Cleared {PENDING_EMAIL_PATH}")


def send_email(to: str, subject: str, body_text: str) -> bool:
    """
    Send an email. Returns True if sent via google-api, False if written to
    pending file (MCP send required by calling Claude Code session).
    """
    sent = _try_google_api(to, subject, body_text)
    if not sent:
        _write_pending(to, subject, body_text)
    return sent
