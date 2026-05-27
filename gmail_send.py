"""
Gmail sending helper.

Two modes (selected automatically, or forced via GMAIL_SEND_MODE env var):

  "connector"  (default when no OAuth token is present)
               Writes the email to state/pending_email.json and exits.
               Intended for Claude Code sessions: the orchestrator reads
               that file and sends/drafts via the Gmail MCP connector.

  "oauth"      Sends directly via the Gmail API using an OAuth2 token.
               Requires prior setup with setup_gmail_auth.py.
               Set GMAIL_SEND_MODE=oauth to force this mode.

Environment variables:
  GMAIL_SEND_MODE          "connector" or "oauth" (auto-detected if unset)
  GMAIL_TOKEN_PATH         OAuth token file (default: ~/.config/gm_token.json)
  GMAIL_CREDENTIALS_PATH   OAuth client secrets (default: ~/.config/gm_credentials.json)
  GMAIL_PENDING_PATH       Pending-email file path (default: state/pending_email.json)
"""

import base64
import json
import logging
import os
from email.mime.text import MIMEText
from pathlib import Path

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

TOKEN_PATH = os.environ.get(
    "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
)
CREDENTIALS_PATH = os.environ.get(
    "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
)
PENDING_PATH = os.environ.get("GMAIL_PENDING_PATH", "state/pending_email.json")


# ---------------------------------------------------------------------------
# Mode detection
# ---------------------------------------------------------------------------

def _use_oauth() -> bool:
    """True if we should send via OAuth; False to write connector file."""
    forced = os.environ.get("GMAIL_SEND_MODE", "").lower()
    if forced == "oauth":
        return True
    if forced == "connector":
        return False
    # Auto-detect: use OAuth only when token file is present
    return os.path.exists(TOKEN_PATH)


# ---------------------------------------------------------------------------
# Connector mode: write pending_email.json
# ---------------------------------------------------------------------------

def _write_pending(to: str, subject: str, body_text: str) -> None:
    """
    Persist the outgoing email to a JSON file.
    Claude Code reads this and sends/drafts via the Gmail MCP connector.
    """
    pending = {
        "to": to,
        "subject": subject,
        "body": body_text,
    }
    path = Path(PENDING_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(pending, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info(f"Email staged for Gmail connector at: {PENDING_PATH}")
    log.info(f"  To:      {to}")
    log.info(f"  Subject: {subject}")


def load_pending() -> dict | None:
    """
    Return the staged email dict (keys: to, subject, body) or None if no
    pending email exists.  Called by the orchestrator after run.py finishes.
    """
    path = Path(PENDING_PATH)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        log.warning(f"Could not load pending email from {PENDING_PATH}: {e}")
        return None


def clear_pending() -> None:
    """Remove the pending-email file after it has been sent/drafted."""
    path = Path(PENDING_PATH)
    if path.exists():
        path.unlink()
        log.debug(f"Cleared {PENDING_PATH}")


# ---------------------------------------------------------------------------
# OAuth mode: send directly via Gmail API
# ---------------------------------------------------------------------------

def _get_service():
    """Build an authenticated Gmail API service object."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = None
    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            log.debug("Refreshing expired Gmail token")
            creds.refresh(Request())
            with open(TOKEN_PATH, "w") as f:
                f.write(creds.to_json())
        else:
            raise RuntimeError(
                f"No valid Gmail token at '{TOKEN_PATH}'. "
                "Run:  python setup_gmail_auth.py  to authenticate once."
            )

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _send_oauth(to: str, subject: str, body_text: str) -> None:
    service = _get_service()
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent via OAuth -> {to} | subject: {subject}")


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def send_email(to: str, subject: str, body_text: str) -> None:
    """
    Send (or stage) a plain-text email.

    In oauth mode:      sends immediately via Gmail API.
    In connector mode:  writes state/pending_email.json for the Gmail MCP
                        connector to pick up.
    """
    if _use_oauth():
        _send_oauth(to, subject, body_text)
    else:
        _write_pending(to, subject, body_text)
