#!/usr/bin/env python3
"""
Helper for sending a pending email via the Gmail MCP connector.

This script is intended to be run INSIDE a Claude Code session where the
Gmail MCP connector is already authenticated. It reads the email content
written by the job watcher to state/pending_email.json and prints it in
a format that Claude Code can use to dispatch via the MCP.

Usage (from within a Claude Code session):
  python send_pending_via_mcp.py

Claude Code will then use mcp__Gmail__create_draft (or equivalent) to
create the email as a draft, which you can review and send from Gmail.

For fully autonomous operation (cron), prefer the Gmail API path:
  python setup_gmail_auth.py   # one-time
  python run.py                # normal run -- sends directly
"""

import json
import os
import sys


def main() -> None:
    pending_path = os.path.join("state", "pending_email.json")

    if not os.path.exists(pending_path):
        print("No pending email found at state/pending_email.json.")
        print("Either the last run found nothing new, or it already sent via Gmail API.")
        sys.exit(0)

    with open(pending_path, encoding="utf-8") as f:
        email = json.load(f)

    print("Pending email found:")
    print(f"  To:      {email.get('to', '?')}")
    print(f"  Subject: {email.get('subject', '?')}")
    print()
    print("Body:")
    print("-" * 70)
    print(email.get("body", ""))
    print("-" * 70)
    print()
    to_addr = email.get("to", "?")
    subject = email.get("subject", "?")
    print("To send this via the Gmail MCP connector, ask Claude Code to:")
    print(f'  "Create a Gmail draft to {to_addr}, subject: {subject},')
    print('   body as shown above, then send it."')
    print()
    print(
        "After sending, delete state/pending_email.json so it is not re-sent:"
    )
    print("  rm state/pending_email.json")


if __name__ == "__main__":
    main()
