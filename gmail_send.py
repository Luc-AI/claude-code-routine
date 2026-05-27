"""
Gmail sending helper -- two modes, auto-selected at import time.

MODE A -- Claude Code / MCP connector (default, no extra credentials needed)
    The routine writes the pending email to state/pending_notification.json.
    Claude (the orchestrating agent) reads that file after run.py exits and
    calls mcp__Gmail__create_draft to create the draft in Gmail.
    The user sees it under Drafts; no OAuth token or Cloud project required.

MODE B -- Standalone / cron OAuth (opt-in)
    Set the environment variable  GMAIL_STANDALONE=1  (or point
    GMAIL_TOKEN_PATH at a valid token file) to activate this path.
    Requires a one-time `python setup_gmail_auth.py` run to create the token.
    This mode actually *sends* the email (not just drafts it).

Switch between modes with the GMAIL_STANDALONE environment variable:
  export GMAIL_STANDALONE=1   # activates OAuth send path
"""

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

# Where run.py writes the pending email when using the MCP path.
PENDING_PATH = os.environ.get(
    "PENDING_NOTIFICATION_PATH", "state/pending_notification.json"
)

# --------------------------------------------------------------------------
# Public interface (called by notify.py)
# --------------------------------------------------------------------------

def send_email(to: str, subject: str, body_text: str) -> None:
    """
    Send (or queue) an email depending on the selected mode.

    In Claude Code / MCP mode: writes to PENDING_PATH.
    In standalone OAuth mode: sends via Gmail API immediately.
    """
    if _is_standalone_mode():
        _send_via_oauth(to, subject, body_text)
    else:
        _write_pending(to, subject, body_text)


def pending_notification_exists() -> bool:
    """True if there is an unsent notification waiting to be dispatched."""
    return Path(PENDING_PATH).exists()


def read_pending_notification() -> dict | None:
    """Return the pending notification dict, or None if none exists."""
    path = Path(PENDING_PATH)
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f)


def clear_pending_notification() -> None:
    """Delete the pending notification file after it has been sent."""
    path = Path(PENDING_PATH)
    if path.exists():
        path.unlink()
        log.debug(f"Cleared pending notification: {path}")


# --------------------------------------------------------------------------
# MODE A: write pending file for MCP connector
# --------------------------------------------------------------------------

def _write_pending(to: str, subject: str, body: str) -> None:
    os.makedirs(os.path.dirname(PENDING_PATH) or ".", exist_ok=True)
    payload = {"to": to, "subject": subject, "body": body}
    with open(PENDING_PATH, "w") as f:
        json.dump(payload, f, indent=2)
    log.info(
        f"Pending notification written to '{PENDING_PATH}'. "
        "Claude will create a Gmail draft via the MCP connector."
    )


# --------------------------------------------------------------------------
# MODE B: OAuth send via google-api-python-client
# --------------------------------------------------------------------------

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

TOKEN_PATH = os.environ.get(
    "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
)
CREDENTIALS_PATH = os.environ.get(
    "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
)


def _is_standalone_mode() -> bool:
    if os.environ.get("GMAIL_STANDALONE", "").strip() in ("1", "true", "yes"):
        return True
    # Also auto-detect: if the token file exists, use it
    return os.path.exists(TOKEN_PATH)


def _send_via_oauth(to: str, subject: str, body_text: str) -> None:
    """Send via Gmail API using stored OAuth2 credentials."""
    import base64
    from email.mime.text import MIMEText

    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as e:
        raise RuntimeError(
            "google-api-python-client is not installed. "
            "Run: pip install google-api-python-client google-auth google-auth-oauthlib\n"
            f"Original error: {e}"
        ) from e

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
                "Run:  python setup_gmail_auth.py  to authenticate once, "
                "or unset GMAIL_STANDALONE to use the MCP connector path."
            )

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent to {to}: {subject}")
