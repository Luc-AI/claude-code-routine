"""
Gmail bridge for Claude Code sessions.

Default mode (GMAIL_SEND_MODE=mcp, the default):
  Writes the outgoing email to pending_email.json and prints EMAIL_PENDING.
  The Claude Code session agent reads the file and calls mcp__Gmail__create_draft.
  No credentials or Google Cloud project needed.

Standalone mode (GMAIL_SEND_MODE=oauth):
  Sends directly via the Gmail OAuth API.
  Requires one-time setup via setup_gmail_auth.py; token auto-refreshes.
  Set env vars GMAIL_TOKEN_PATH / GMAIL_CREDENTIALS_PATH to override defaults.
"""

import json
import logging
import os
from datetime import date

log = logging.getLogger(__name__)

PENDING_PATH = "pending_email.json"
SEND_MODE = os.environ.get("GMAIL_SEND_MODE", "mcp").lower()


def send_email(to: str, subject: str, body_text: str) -> None:
    if SEND_MODE == "oauth":
        _send_oauth(to, subject, body_text)
    else:
        _write_pending(to, subject, body_text)


def _write_pending(to: str, subject: str, body_text: str) -> None:
    payload = {
        "to": to,
        "subject": subject,
        "body": body_text,
        "queued_at": date.today().isoformat(),
    }
    with open(PENDING_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    log.info(f"Email queued -> {PENDING_PATH} | subject: {subject!r}")
    # Machine-readable marker for the Claude Code session agent
    print(f"\nEMAIL_PENDING: {PENDING_PATH}")


def _send_oauth(to: str, subject: str, body_text: str) -> None:
    """OAuth path -- only imported when GMAIL_SEND_MODE=oauth."""
    import base64
    from email.mime.text import MIMEText

    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise RuntimeError(
            "Google API packages missing. Install them:\n"
            "  pip install google-api-python-client google-auth google-auth-oauthlib"
        ) from exc

    SCOPES = ["https://www.googleapis.com/auth/gmail.send"]
    token_path = os.environ.get(
        "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
    )

    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            log.debug("Refreshing expired Gmail OAuth token")
            creds.refresh(Request())
            with open(token_path, "w") as f:
                f.write(creds.to_json())
        else:
            raise RuntimeError(
                f"No valid Gmail token at '{token_path}'. "
                "Run: python setup_gmail_auth.py"
            )

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent (OAuth) to {to} | subject: {subject!r}")
