"""
Gmail sending helper.

Two modes, selected by the GMAIL_USE_OAUTH environment variable:

Default (MCP mode):
  Writes the composed email to state/pending_email.json and prints a
  sentinel line so the calling Claude Code session can forward it via the
  Gmail MCP connector (mcp__Gmail__create_draft).  No credentials required.

OAuth2 mode (set GMAIL_USE_OAUTH=true):
  Sends directly via the Gmail API using an OAuth2 token file.  Credentials
  must be set up once with setup_gmail_auth.py.
  Relevant env vars:
    GMAIL_TOKEN_PATH       -- OAuth token file (default: ~/.config/gm_token.json)
    GMAIL_CREDENTIALS_PATH -- OAuth client secrets (default: ~/.config/gm_credentials.json)
"""

import json
import logging
import os
from datetime import datetime

log = logging.getLogger(__name__)

PENDING_EMAIL_PATH = "state/pending_email.json"
GMAIL_USE_OAUTH = os.environ.get("GMAIL_USE_OAUTH", "").lower() in ("1", "true", "yes")


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def send_email(to: str, subject: str, body_text: str) -> None:
    if GMAIL_USE_OAUTH:
        _send_via_oauth(to, subject, body_text)
    else:
        _queue_for_mcp(to, subject, body_text)


# ---------------------------------------------------------------------------
# MCP path (default)
# ---------------------------------------------------------------------------

def _queue_for_mcp(to: str, subject: str, body_text: str) -> None:
    """
    Persist the email to state/pending_email.json so the Claude Code session
    that invoked this script can forward it via the Gmail MCP connector.
    """
    os.makedirs(os.path.dirname(PENDING_EMAIL_PATH) or ".", exist_ok=True)
    payload = {
        "to": to,
        "subject": subject,
        "body": body_text,
        "queued_at": datetime.utcnow().isoformat(),
    }
    with open(PENDING_EMAIL_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    # Sentinel line that the calling Claude session scans for
    print(f"EMAIL_PENDING: {PENDING_EMAIL_PATH}")
    log.info(
        f"Email queued -> {PENDING_EMAIL_PATH}  "
        "(Claude will forward via Gmail MCP connector)"
    )


# ---------------------------------------------------------------------------
# OAuth2 path (opt-in via GMAIL_USE_OAUTH=true)
# ---------------------------------------------------------------------------

def _send_via_oauth(to: str, subject: str, body_text: str) -> None:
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
        "GMAIL_CREDENTIALS_PATH",
        os.path.expanduser("~/.config/gm_credentials.json"),
    )

    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            log.debug("Refreshing expired Gmail OAuth2 token")
            creds.refresh(Request())
            with open(token_path, "w") as f:
                f.write(creds.to_json())
        else:
            raise RuntimeError(
                f"No valid Gmail OAuth2 token at '{token_path}'. "
                "Run:  python setup_gmail_auth.py  to authenticate, "
                "or unset GMAIL_USE_OAUTH to use the MCP connector instead."
            )

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent via OAuth2 to {to} | subject: {subject}")
