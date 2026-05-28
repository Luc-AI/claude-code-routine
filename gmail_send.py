"""
Gmail sending helper.

Default mode (GMAIL_SEND_MODE=file):
  Writes the pending email to state/pending_email.json. The Claude Code Gmail
  MCP connector reads this file after run.py exits and creates the draft.
  No credential files required. This is the mode for Claude Code on the web.

OAuth mode (GMAIL_SEND_MODE=oauth):
  Sends directly via the Gmail API using a stored OAuth token. Requires a
  one-time setup via setup_gmail_auth.py. Use this for standalone cron jobs
  running outside Claude Code on the web.
"""

import json
import logging
import os

log = logging.getLogger(__name__)

GMAIL_SEND_MODE = os.environ.get("GMAIL_SEND_MODE", "file")
PENDING_EMAIL_PATH = os.environ.get("PENDING_EMAIL_PATH", "state/pending_email.json")


def send_email(to: str, subject: str, body_text: str) -> None:
    if GMAIL_SEND_MODE == "oauth":
        _send_oauth(to, subject, body_text)
    else:
        _write_pending(to, subject, body_text)


def _write_pending(to: str, subject: str, body_text: str) -> None:
    """Write email payload to a file for the Claude Code Gmail connector."""
    os.makedirs(os.path.dirname(PENDING_EMAIL_PATH) or ".", exist_ok=True)
    payload = {"to": to, "subject": subject, "body": body_text}
    with open(PENDING_EMAIL_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    log.info(f"Pending email written to {PENDING_EMAIL_PATH}")
    log.info("Gmail MCP connector will dispatch this on routine completion.")


def _send_oauth(to: str, subject: str, body_text: str) -> None:
    """Send directly via Gmail API + OAuth token (for standalone cron jobs)."""
    import base64
    from email.mime.text import MIMEText

    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    SCOPES = ["https://www.googleapis.com/auth/gmail.send"]
    token_path = os.environ.get(
        "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
    )
    creds_path = os.environ.get(
        "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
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
                "Run:  python setup_gmail_auth.py  to authenticate."
            )

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent via OAuth to {to} | subject: {subject}")
