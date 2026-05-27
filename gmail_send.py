"""
Gmail sending helper -- OPTIONAL standalone/OAuth path.

This module is NOT used by the default Claude Code routine flow.
The routine writes state/pending_email.json and Claude Code dispatches
it via the Gmail MCP connector (mcp__Gmail__create_draft).

This file is kept as a fallback for users who want to run the pipeline
as a raw Python cron job (without Claude Code as the runtime). It
requires a one-time OAuth setup via setup_gmail_auth.py.

Credentials are expected at paths set by environment variables:
  GMAIL_TOKEN_PATH       -- OAuth token file (default: ~/.config/gm_token.json)
  GMAIL_CREDENTIALS_PATH -- OAuth client secrets (default: ~/.config/gm_credentials.json)
"""

import base64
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


def _get_service():
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as e:
        raise RuntimeError(
            "google-api-python-client not installed. "
            "Install it with: pip install google-api-python-client google-auth-oauthlib\n"
            f"Original error: {e}"
        ) from e

    creds = None

    if os.path.exists(TOKEN_PATH):
        from google.oauth2.credentials import Credentials  # noqa: F811
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            from google.auth.transport.requests import Request  # noqa: F811
            log.debug("Refreshing expired Gmail token")
            creds.refresh(Request())
            with open(TOKEN_PATH, "w") as f:
                f.write(creds.to_json())
        else:
            raise RuntimeError(
                f"No valid Gmail token found at '{TOKEN_PATH}'. "
                "Run:  python setup_gmail_auth.py  to authenticate once."
            )

    from googleapiclient.discovery import build  # noqa: F811
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def send_email(to: str, subject: str, body_text: str) -> None:
    """
    Send a plain-text email via the authenticated Gmail account (OAuth path).
    Only used when running as a standalone Python script rather than a
    Claude Code routine.
    """
    service = _get_service()

    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()

    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent to {to} | subject: {subject}")
