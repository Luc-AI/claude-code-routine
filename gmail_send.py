"""
Gmail sending helper.

TWO MODES -- selected by the GMAIL_SEND_MODE environment variable:

  1. "mcp" (default when running inside Claude Code)
     Writes the email payload to state/pending_email.json.
     The Claude Code session that invoked run.py reads this file and sends
     the message via the mcp__Gmail__create_draft tool (already authenticated).
     Set GMAIL_SEND_MODE=mcp to use this mode explicitly.

  2. "api" (for standalone cron use)
     Sends directly via the Gmail REST API using OAuth2 tokens.
     Requires:
       GMAIL_TOKEN_PATH       -- OAuth token file (default: ~/.config/gm_token.json)
       GMAIL_CREDENTIALS_PATH -- OAuth client secrets (default: ~/.config/gm_credentials.json)
     Run setup_gmail_auth.py once to generate the token file.
     Set GMAIL_SEND_MODE=api to use this mode explicitly.

The mode is auto-detected if GMAIL_SEND_MODE is not set:
  - If ~/.config/gm_token.json (or GMAIL_TOKEN_PATH) exists  -> "api"
  - Otherwise                                                 -> "mcp"
"""

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)

# Paths used by the OAuth ("api") mode
TOKEN_PATH = os.environ.get(
    "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
)
CREDENTIALS_PATH = os.environ.get(
    "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
)

# Where the MCP mode writes its pending email file
PENDING_EMAIL_PATH = "state/pending_email.json"


# ---------------------------------------------------------------------------
# Mode detection
# ---------------------------------------------------------------------------

def _resolve_mode() -> str:
    explicit = os.environ.get("GMAIL_SEND_MODE", "").strip().lower()
    if explicit in ("mcp", "api"):
        return explicit
    # Auto-detect: if we have an OAuth token file, use the API mode
    return "api" if os.path.exists(TOKEN_PATH) else "mcp"


# ---------------------------------------------------------------------------
# MCP mode: write pending payload for Claude Code to pick up
# ---------------------------------------------------------------------------

def _send_mcp(to: str, subject: str, body_text: str) -> None:
    """
    Write the email to state/pending_email.json.

    The Claude Code session that ran run.py is expected to read this file
    after the script exits and send via:
      mcp__Gmail__create_draft(to=[<to>], subject=<subject>, body=<body>)

    The file is deleted once Claude confirms the draft was created.
    """
    os.makedirs(os.path.dirname(PENDING_EMAIL_PATH), exist_ok=True)
    payload = {"to": to, "subject": subject, "body": body_text}
    with open(PENDING_EMAIL_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    log.info(
        f"[MCP mode] Email queued in {PENDING_EMAIL_PATH} -- "
        "Claude Code will send it via the Gmail connector."
    )
    # Signal to the caller that the message was staged, not sent
    print(
        f"\n[GMAIL-MCP] Email queued: {subject}\n"
        f"  Run:  cat {PENDING_EMAIL_PATH}\n"
        f"  Claude Code will now send this via the Gmail connector.\n"
    )


# ---------------------------------------------------------------------------
# API mode: send directly via Gmail REST API (OAuth2)
# ---------------------------------------------------------------------------

def _send_api(to: str, subject: str, body_text: str) -> None:
    """Send via the Gmail REST API using cached OAuth2 credentials."""
    import base64
    from email.mime.text import MIMEText

    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise RuntimeError(
            "google-api-python-client is not installed. "
            "Install it with: pip install google-api-python-client google-auth "
            "google-auth-httplib2 google-auth-oauthlib"
        ) from exc

    scopes = ["https://www.googleapis.com/auth/gmail.send"]
    creds = None

    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, scopes)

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

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent via Gmail API to {to} | subject: {subject}")


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def send_email(to: str, subject: str, body_text: str) -> None:
    """Send a plain-text email, choosing the appropriate mode automatically."""
    mode = _resolve_mode()
    log.debug(f"Gmail send mode: {mode}")
    if mode == "mcp":
        _send_mcp(to, subject, body_text)
    else:
        _send_api(to, subject, body_text)
