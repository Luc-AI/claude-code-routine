"""
Gmail sending helper.

Two modes (set GMAIL_SEND_MODE env var):

  "pending"  (default)
      Writes state/pending_email.json with {to, subject, body}.
      The Claude Code session reads this file after run.py exits and
      sends it via the Gmail MCP connector (mcp__Gmail__create_draft).
      No OAuth setup required -- uses the connector already authenticated
      in this environment.

  "api"
      Sends directly via the Gmail API (requires OAuth2 credentials).
      Run setup_gmail_auth.py once to generate the token.
      Use this for unattended cron execution on a server.
"""

import json
import logging
import os

log = logging.getLogger(__name__)

PENDING_PATH = os.path.join("state", "pending_email.json")
SEND_MODE = os.environ.get("GMAIL_SEND_MODE", "pending").lower()


def send_email(to: str, subject: str, body_text: str) -> None:
    """Send or stage an email according to GMAIL_SEND_MODE."""
    if SEND_MODE == "api":
        _send_via_api(to, subject, body_text)
    else:
        _write_pending(to, subject, body_text)


def _write_pending(to: str, subject: str, body_text: str) -> None:
    """
    Write the email to state/pending_email.json.
    The Claude Code session picks this up and calls mcp__Gmail__create_draft.
    """
    os.makedirs(os.path.dirname(PENDING_PATH), exist_ok=True)
    payload = {"to": to, "subject": subject, "body": body_text}
    with open(PENDING_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    log.info(f"Email staged -> {PENDING_PATH}  (subject: {subject})")
    print(f"\n[PENDING EMAIL] {PENDING_PATH}")
    print("Run: the Claude Code session will pick this up and send via Gmail connector.")


def _send_via_api(to: str, subject: str, body_text: str) -> None:
    """Send directly via Gmail API (OAuth2). Requires setup_gmail_auth.py first."""
    import base64
    from email.mime.text import MIMEText

    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    token_path = os.environ.get(
        "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
    )
    scopes = ["https://www.googleapis.com/auth/gmail.send"]

    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, scopes)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            log.debug("Refreshing expired Gmail token")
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
    log.info(f"Email sent via API to {to} | subject: {subject}")
