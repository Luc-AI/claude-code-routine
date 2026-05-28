"""
Gmail sending via the Gmail MCP connector (default) or Google OAuth (fallback).

GMAIL_SEND_MODE environment variable controls which backend is used:

  connector  (default)
      Writes state/pending_email.json.  The email is then sent by Claude in the
      same session via the pre-authenticated Gmail MCP connector.  This is the
      correct mode when running inside a Claude Code session on the web.

  oauth
      Sends directly via the Google OAuth API.  Requires a token file produced
      by setup_gmail_auth.py.  Use this for headless cron jobs running outside
      any Claude session (set GMAIL_TOKEN_PATH to point at the token file).

No credentials are embedded in this file.
"""

import json
import logging
import os
from datetime import date

log = logging.getLogger(__name__)

PENDING_PATH = "state/pending_email.json"
MODE = os.environ.get("GMAIL_SEND_MODE", "connector").lower()


def send_email(to: str, subject: str, body_text: str) -> None:
    """Send or prepare a plain-text email.  Behaviour depends on GMAIL_SEND_MODE."""
    if MODE == "oauth":
        _send_oauth(to, subject, body_text)
    else:
        _write_pending(to, subject, body_text)


def _write_pending(to: str, subject: str, body_text: str) -> None:
    """Write the email to a pending file for Claude to pick up via Gmail MCP."""
    os.makedirs(os.path.dirname(PENDING_PATH) or ".", exist_ok=True)
    payload = {
        "to": to,
        "subject": subject,
        "body": body_text,
        "prepared_at": date.today().isoformat(),
    }
    with open(PENDING_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    log.info(
        f"Email prepared and saved to {PENDING_PATH}. "
        "Claude will send it via the Gmail connector at the end of this run."
    )


def _send_oauth(to: str, subject: str, body_text: str) -> None:
    """Send via the Google OAuth Gmail API.  Token must exist from setup_gmail_auth.py."""
    import base64
    from email.mime.text import MIMEText

    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise RuntimeError(
            "Google API packages not installed. "
            "Install them: pip install google-api-python-client google-auth google-auth-oauthlib"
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
            with open(token_path, "w") as fh:
                fh.write(creds.to_json())
        else:
            raise RuntimeError(
                f"No valid Gmail OAuth token at '{token_path}'. "
                "Run:  python setup_gmail_auth.py   or switch to GMAIL_SEND_MODE=connector"
            )

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent (OAuth) to {to} | subject: {subject}")


def load_pending() -> dict | None:
    """Return the pending email dict if one was written this run, else None."""
    if os.path.exists(PENDING_PATH):
        with open(PENDING_PATH, encoding="utf-8") as f:
            return json.load(f)
    return None


def clear_pending() -> None:
    """Delete the pending email file after it has been sent."""
    if os.path.exists(PENDING_PATH):
        os.remove(PENDING_PATH)
        log.debug(f"Cleared {PENDING_PATH}")
