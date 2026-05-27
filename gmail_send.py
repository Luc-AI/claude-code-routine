"""
Gmail sending helper.

Two send modes are supported, chosen via the GMAIL_SEND_METHOD env var:

  GMAIL_SEND_METHOD=oauth (default)
    Sends directly using the Gmail API with OAuth2 credentials.
    Credentials are read from paths set by:
      GMAIL_TOKEN_PATH       -- OAuth token (default: ~/.config/gm_token.json)
      GMAIL_CREDENTIALS_PATH -- OAuth client secrets (default: ~/.config/gm_credentials.json)
    Run setup_gmail_auth.py once to generate the token interactively.
    The token auto-refreshes on each run.

  GMAIL_SEND_METHOD=draft
    Creates a Gmail DRAFT via the Claude CLI's Gmail MCP connector.
    No separate credential setup required if the Gmail connector is already
    authenticated in your Claude Code environment.
    NOTE: this creates a draft only -- it does NOT auto-send. The draft
    will appear in your Gmail Drafts folder for manual sending.
    Requires the 'claude' CLI to be available on PATH.
"""

import base64
import logging
import os
from email.mime.text import MIMEText

log = logging.getLogger(__name__)

SEND_METHOD = os.environ.get("GMAIL_SEND_METHOD", "oauth").lower()

# -----------------------------------------------------------------------
# OAuth path (default)
# -----------------------------------------------------------------------

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

TOKEN_PATH = os.environ.get(
    "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
)
CREDENTIALS_PATH = os.environ.get(
    "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
)


def _send_via_oauth(to: str, subject: str, body_text: str) -> None:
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
                f"No valid Gmail token found at '{TOKEN_PATH}'. "
                "Run:  python setup_gmail_auth.py  to authenticate once, "
                "or set GMAIL_SEND_METHOD=draft to use the Gmail MCP connector instead."
            )

    service = build("gmail", "v1", credentials=creds, cache_discovery=False)
    msg = MIMEText(body_text, "plain", "utf-8")
    msg["to"] = to
    msg["subject"] = subject
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()
    log.info(f"Email sent via OAuth to {to} | subject: {subject}")


# -----------------------------------------------------------------------
# Draft path (Claude Code Gmail MCP connector)
# -----------------------------------------------------------------------

def _send_via_draft(to: str, subject: str, body_text: str) -> None:
    """
    Create a Gmail draft using the Claude CLI's Gmail MCP connector.
    The draft appears in the Gmail Drafts folder -- it must be sent manually.
    """
    import json
    import shutil
    import subprocess

    claude_bin = shutil.which("claude")
    if not claude_bin:
        raise RuntimeError(
            "GMAIL_SEND_METHOD=draft requires the 'claude' CLI on PATH. "
            "Install Claude Code or set GMAIL_SEND_METHOD=oauth."
        )

    # Write digest to a temp file so the body doesn't need shell escaping
    import tempfile

    payload = {"to": to, "subject": subject, "body": body_text}
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    ) as tf:
        json.dump(payload, tf)
        tf_path = tf.name

    prompt = (
        f"Read the file at {tf_path} as JSON. "
        f"Create a Gmail draft to the 'to' address with the given 'subject' and 'body'. "
        f"Use the Gmail create_draft tool. "
        f"After creating the draft, confirm with: DRAFT_CREATED"
    )
    try:
        result = subprocess.run(
            [
                claude_bin,
                "--print",
                "--allowedTools", "mcp__Gmail__create_draft",
                prompt,
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode != 0 or "DRAFT_CREATED" not in result.stdout:
            raise RuntimeError(
                f"Claude CLI draft creation failed.\n"
                f"stdout: {result.stdout[:500]}\n"
                f"stderr: {result.stderr[:300]}"
            )
        log.info(
            f"Gmail draft created via MCP connector for {to} | subject: {subject}"
        )
        log.warning(
            "IMPORTANT: Draft created but NOT sent automatically. "
            "Open Gmail Drafts to send manually."
        )
    finally:
        try:
            os.unlink(tf_path)
        except OSError:
            pass


# -----------------------------------------------------------------------
# Public interface
# -----------------------------------------------------------------------

def send_email(to: str, subject: str, body_text: str) -> None:
    """
    Send (or draft) an email using the configured method.
    Defaults to OAuth; set GMAIL_SEND_METHOD=draft to use Gmail MCP connector.
    """
    if SEND_METHOD == "draft":
        _send_via_draft(to, subject, body_text)
    else:
        _send_via_oauth(to, subject, body_text)
