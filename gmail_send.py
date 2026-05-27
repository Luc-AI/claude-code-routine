"""
Gmail sending helper using the Gmail API (google-api-python-client).

Authentication uses OAuth2 credentials stored on the local machine:
  GMAIL_TOKEN_PATH       -- OAuth token file (default: ~/.config/gm_token.json)
  GMAIL_CREDENTIALS_PATH -- OAuth client secrets (default: ~/.config/gm_credentials.json)

One-time setup: run  python setup_gmail_auth.py  and follow the browser prompt.
The token auto-refreshes on every subsequent run.

No credentials are stored in the repository; all auth state lives outside the
working directory under ~/.config/.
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
    """Return an authenticated Gmail API service client."""
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as e:
        raise RuntimeError(
            f"Gmail API libraries not installed: {e}. "
            "Run:  pip install google-api-python-client google-auth google-auth-oauthlib"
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
                f"No valid Gmail token found at '{TOKEN_PATH}'.\n"
                "Run this once on the machine that runs the cron job:\n"
                "  python setup_gmail_auth.py\n"
                "See README.md section 3 for full setup steps."
            )

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def send_email(to: str, subject: str, body_text: str) -> None:
    """
    Send a plain-text email via the authenticated Gmail account.

    Raises RuntimeError on auth failure or API error.
    """
    service = _get_service()

    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()

    try:
        service.users().messages().send(userId="me", body={"raw": raw}).execute()
    except Exception as e:
        raise RuntimeError(f"Gmail API send failed: {e}") from e

    log.info(f"Email sent to {to} | subject: {subject}")
