"""
Gmail sending helper using the Gmail API (google-api-python-client / OAuth2).

Two modes of operation (controlled by the GMAIL_CONNECTOR_MODE env var):

  GMAIL_CONNECTOR_MODE not set  (default, standalone cron mode)
  -----------------------------------------------------------------
  Sends the email directly using the Gmail API.  Requires a one-time
  authentication run:

      python setup_gmail_auth.py

  Token paths (override with env vars):
      GMAIL_TOKEN_PATH        -- default: ~/.config/gm_token.json
      GMAIL_CREDENTIALS_PATH  -- default: ~/.config/gm_credentials.json

  GMAIL_CONNECTOR_MODE=mcp  (Claude Code routine mode)
  -----------------------------------------------------------------
  Instead of sending directly, writes the email payload to
  state/pending_digest.json.  A Claude Code routine (ROUTINE.md) reads
  this file and sends via the Gmail MCP connector (already authenticated
  in the Claude Code environment).  The pending file is deleted after send.

  Use this mode when running the routine via `claude -p ROUTINE.md`
  rather than directly with `python run.py`.
"""

import base64
import json
import logging
import os
from datetime import date
from email.mime.text import MIMEText

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

TOKEN_PATH = os.environ.get(
    "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
)
CREDENTIALS_PATH = os.environ.get(
    "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
)

PENDING_DIGEST_PATH = "state/pending_digest.json"
CONNECTOR_MODE = os.environ.get("GMAIL_CONNECTOR_MODE", "").lower()


# -----------------------------------------------------------------------
# OAuth2 / direct send
# -----------------------------------------------------------------------

def _get_gmail_service():
    """Return an authenticated Gmail API service object."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = None

    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            log.debug("Refreshing expired Gmail OAuth token ...")
            creds.refresh(Request())
            with open(TOKEN_PATH, "w") as f:
                f.write(creds.to_json())
            log.debug("Token refreshed and saved.")
        else:
            raise RuntimeError(
                f"No valid Gmail OAuth token found at '{TOKEN_PATH}'.\n"
                "Run this once to authenticate:\n\n"
                "    python setup_gmail_auth.py\n\n"
                "Alternatively, set GMAIL_CONNECTOR_MODE=mcp and run the routine "
                "via `claude -p ROUTINE.md` to use the Gmail MCP connector."
            )

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _send_via_oauth(to: str, subject: str, body_text: str) -> None:
    """Send a plain-text email via the authenticated Gmail OAuth account."""
    service = _get_gmail_service()
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent via OAuth to {to} | subject: {subject}")


# -----------------------------------------------------------------------
# MCP-connector mode (pending file)
# -----------------------------------------------------------------------

def _write_pending_digest(to: str, subject: str, body_text: str) -> None:
    """
    Write email payload to state/pending_digest.json for the Claude Code
    routine (ROUTINE.md) to pick up and send via the Gmail MCP connector.
    """
    os.makedirs(os.path.dirname(PENDING_DIGEST_PATH) or ".", exist_ok=True)
    payload = {
        "to": to,
        "subject": subject,
        "body": body_text,
        "created_at": date.today().isoformat(),
    }
    with open(PENDING_DIGEST_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    log.info(
        f"Pending digest written to {PENDING_DIGEST_PATH} "
        "(Claude Code routine will send via Gmail MCP)"
    )


# -----------------------------------------------------------------------
# Public entry point
# -----------------------------------------------------------------------

def send_email(to: str, subject: str, body_text: str) -> None:
    """
    Send (or queue for send) a plain-text email.

    Dispatches to OAuth or MCP-pending mode based on GMAIL_CONNECTOR_MODE.
    Raises on failure; callers should wrap in try/except.
    """
    if CONNECTOR_MODE == "mcp":
        _write_pending_digest(to, subject, body_text)
    else:
        _send_via_oauth(to, subject, body_text)
