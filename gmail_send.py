"""
Gmail sending helper.

Two supported backends (selected via the GMAIL_BACKEND env var):

  mcp  (default when running inside Claude Code on the web)
       Uses the Gmail MCP connector that is already authenticated in the
       Claude Code environment.  Invoke via:
           python gmail_send.py --subject "..." --body "..."
       or import send_email() and call it.

       Under the hood this module writes a small JSON payload to
       .gmail_send_request.json, which the companion shell script
       gmail_send_mcp.sh passes to `claude --print` so the Claude Code
       CLI can use its MCP Gmail tool.  Requires the Claude Code CLI to
       be installed and authenticated.

  oauth  (fallback for standalone cron jobs without the Claude Code CLI)
        Uses the Gmail API directly via an OAuth2 token.
        Credentials are read from paths set by environment variables --
        nothing is stored in the repo:
            GMAIL_TOKEN_PATH       (default: ~/.config/gm_token.json)
            GMAIL_CREDENTIALS_PATH (default: ~/.config/gm_credentials.json)
        Run setup_gmail_auth.py once to create the token.

Set the backend:
    export GMAIL_BACKEND=mcp    # Claude Code environment (default)
    export GMAIL_BACKEND=oauth  # standalone cron job
"""

import base64
import json
import logging
import os
import subprocess
import sys
import tempfile
from email.mime.text import MIMEText

log = logging.getLogger(__name__)

# -----------------------------------------------------------------------
# Backend selection
# -----------------------------------------------------------------------

BACKEND = os.environ.get("GMAIL_BACKEND", "mcp").lower()

# -----------------------------------------------------------------------
# MCP backend (Claude Code Gmail connector)
# -----------------------------------------------------------------------

_MCP_SEND_SCRIPT = os.path.join(os.path.dirname(__file__), "gmail_send_mcp.sh")


def _send_via_mcp(to: str, subject: str, body_text: str) -> None:
    """
    Send via the Gmail MCP connector by invoking the Claude Code CLI.
    The CLI must be installed (`npm i -g @anthropic-ai/claude-code` or equivalent)
    and authenticated in this environment.
    """
    if not os.path.exists(_MCP_SEND_SCRIPT):
        raise RuntimeError(
            f"MCP send script not found at {_MCP_SEND_SCRIPT}. "
            "Run with GMAIL_BACKEND=oauth if you are in a cron context, "
            "or ensure gmail_send_mcp.sh is present."
        )

    payload = {"to": to, "subject": subject, "body": body_text}
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, dir="."
    ) as tmp:
        json.dump(payload, tmp)
        tmp_path = tmp.name

    try:
        result = subprocess.run(
            ["bash", _MCP_SEND_SCRIPT, tmp_path],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"gmail_send_mcp.sh exited {result.returncode}: {result.stderr.strip()}"
            )
        log.info(f"Email sent via MCP Gmail connector to {to}")
    finally:
        os.unlink(tmp_path)


# -----------------------------------------------------------------------
# OAuth backend (Google Gmail API, for standalone cron jobs)
# -----------------------------------------------------------------------

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

TOKEN_PATH = os.environ.get(
    "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
)
CREDENTIALS_PATH = os.environ.get(
    "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
)


def _get_oauth_service():
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise RuntimeError(
            "google-api-python-client is not installed. "
            "Run: pip install google-api-python-client google-auth google-auth-oauthlib"
        ) from exc

    creds = None
    if os.path.exists(TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            log.debug("Refreshing expired Gmail OAuth token")
            creds.refresh(Request())
            with open(TOKEN_PATH, "w") as f:
                f.write(creds.to_json())
        else:
            raise RuntimeError(
                f"No valid Gmail OAuth token found at '{TOKEN_PATH}'. "
                "Run: python setup_gmail_auth.py  to authenticate once.\n"
                "Or set GMAIL_BACKEND=mcp to use the Claude Code Gmail connector."
            )

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _send_via_oauth(to: str, subject: str, body_text: str) -> None:
    service = _get_oauth_service()
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent via Gmail OAuth to {to} | subject: {subject}")


# -----------------------------------------------------------------------
# Public interface
# -----------------------------------------------------------------------

def send_email(to: str, subject: str, body_text: str) -> None:
    """Send a plain-text email using the configured backend."""
    if BACKEND == "oauth":
        _send_via_oauth(to, subject, body_text)
    else:
        _send_via_mcp(to, subject, body_text)


# -----------------------------------------------------------------------
# CLI helper (used by gmail_send_mcp.sh tests and direct invocation)
# -----------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--to", required=True)
    parser.add_argument("--subject", required=True)
    parser.add_argument("--body", required=True)
    args = parser.parse_args()
    send_email(args.to, args.subject, args.body)
