"""
Email delivery helper with two paths:

  1. OAuth2 / google-api-python-client  (used by cron; requires one-time setup)
     Credentials: ~/.config/gm_credentials.json  (env: GMAIL_CREDENTIALS_PATH)
     Token:       ~/.config/gm_token.json         (env: GMAIL_TOKEN_PATH)

  2. Pending-queue file  (used when Claude is the orchestrator)
     Writes the email to pending_email.json in the repo root so Claude can
     deliver it via the Gmail MCP connector after the run script exits.
     Cron runs skip this file; it is removed after MCP delivery.

send_email() tries OAuth first; if credentials are absent it falls back to the
queue file only.  Either way it does not raise so the run continues.
"""

import base64
import json
import logging
import os
from datetime import datetime
from email.mime.text import MIMEText

log = logging.getLogger(__name__)

TOKEN_PATH = os.environ.get(
    "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
)
CREDENTIALS_PATH = os.environ.get(
    "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
)
SCOPES = ["https://www.googleapis.com/auth/gmail.send"]
PENDING_EMAIL_PATH = "pending_email.json"


def _write_pending(to: str, subject: str, body_text: str) -> None:
    payload = {
        "to": to,
        "subject": subject,
        "body": body_text,
        "queued_at": datetime.utcnow().isoformat(),
    }
    with open(PENDING_EMAIL_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    log.info(f"Email queued to {PENDING_EMAIL_PATH} for MCP delivery")


def _send_via_oauth(to: str, subject: str, body_text: str) -> bool:
    """Returns True on success, False if credentials are missing or send fails."""
    if not os.path.exists(TOKEN_PATH) and not os.path.exists(CREDENTIALS_PATH):
        return False

    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = None
        if os.path.exists(TOKEN_PATH):
            creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                log.debug("Refreshing expired Gmail OAuth token")
                creds.refresh(Request())
                with open(TOKEN_PATH, "w") as f:
                    f.write(creds.to_json())
            else:
                log.warning(
                    f"No valid Gmail OAuth token at '{TOKEN_PATH}'. "
                    "Run setup_gmail_auth.py to authenticate once."
                )
                return False

        service = build("gmail", "v1", credentials=creds, cache_discovery=False)
        msg = MIMEText(body_text, "plain", "utf-8")
        msg["to"] = to
        msg["subject"] = subject
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        service.users().messages().send(userId="me", body={"raw": raw}).execute()
        log.info(f"Email sent via OAuth to {to} | subject: {subject}")
        return True

    except Exception as e:
        log.warning(f"OAuth send failed: {e}")
        return False


def send_email(to: str, subject: str, body_text: str) -> None:
    """
    Send an email.  Tries OAuth first; if unavailable, queues for MCP delivery.
    Does not raise -- callers treat failure as a warning, not a crash.
    """
    sent_via_oauth = _send_via_oauth(to, subject, body_text)
    if not sent_via_oauth:
        _write_pending(to, subject, body_text)
