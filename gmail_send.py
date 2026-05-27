"""
Gmail sending helper using the Gmail API (google-api-python-client).

This module is used ONLY in standalone cron mode (run.py --send-oauth).
In the standard Claude Code Routine workflow, Claude creates a Gmail draft
via the MCP connector instead -- no credentials or token files required.

For standalone use, credentials are expected at paths set by env vars:
  GMAIL_TOKEN_PATH       -- OAuth token file (default: ~/.config/gm_token.json)
  GMAIL_CREDENTIALS_PATH -- OAuth client secrets (default: ~/.config/gm_credentials.json)

Run setup_gmail_auth.py once to generate the token file interactively.
The token auto-refreshes on each cron run as long as the refresh_token is valid.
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
        raise ImportError(
            "Google API libraries not installed. "
            "Install them with: pip install google-api-python-client google-auth google-auth-oauthlib"
        ) from e

    creds = None

    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            log.debug("Refreshing expired Gmail token")
            creds.refresh(Request())
            # Persist refreshed token so cron does not re-auth every run
            with open(TOKEN_PATH, "w") as f:
                f.write(creds.to_json())
        else:
            raise RuntimeError(
                f"No valid Gmail token found at '{TOKEN_PATH}'. "
                "Run:  python setup_gmail_auth.py  to authenticate once."
            )

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def send_email(to: str, subject: str, body_text: str) -> None:
    """Send a plain-text email via the authenticated Gmail account (OAuth mode)."""
    service = _get_service()

    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()

    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent to {to} | subject: {subject}")
