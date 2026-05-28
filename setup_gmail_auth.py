#!/usr/bin/env python3
"""
One-time Gmail OAuth2 setup.

Run this once on the machine that will execute the cron job:
  python setup_gmail_auth.py

It opens a browser window for Google sign-in and saves the OAuth token to
~/.config/gm_token.json (or the path set by GMAIL_TOKEN_PATH).

Requirements:
  1. A Google Cloud project with the Gmail API enabled.
  2. An OAuth 2.0 client credentials file (client_secrets.json / credentials.json)
     downloaded from the Cloud Console.
  3. Place the credentials file at ~/.config/gm_credentials.json
     or point GMAIL_CREDENTIALS_PATH to its actual path.

After this script runs, the cron job will auto-refresh the token silently.
"""

import os
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]

TOKEN_PATH = os.environ.get(
    "GMAIL_TOKEN_PATH", os.path.expanduser("~/.config/gm_token.json")
)
CREDENTIALS_PATH = os.environ.get(
    "GMAIL_CREDENTIALS_PATH", os.path.expanduser("~/.config/gm_credentials.json")
)


def main() -> None:
    if not os.path.exists(CREDENTIALS_PATH):
        print(f"ERROR: credentials file not found at {CREDENTIALS_PATH}")
        print()
        print("Steps to create it:")
        print("  1. Go to https://console.cloud.google.com/")
        print("  2. Create a project (or select existing).")
        print("  3. Enable the Gmail API.")
        print("  4. Create OAuth 2.0 credentials (Desktop application type).")
        print("  5. Download the JSON and save it to:")
        print(f"       {CREDENTIALS_PATH}")
        print("  6. Re-run this script.")
        sys.exit(1)

    print(f"Using credentials: {CREDENTIALS_PATH}")

    flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_PATH, SCOPES)
    try:
        # Prefer local server (opens browser) if a display is available
        creds = flow.run_local_server(port=0, open_browser=True)
    except Exception:
        # Headless fallback: prints a URL and waits for the auth code on stdin
        print("No browser available -- using console auth flow.")
        creds = flow.run_console()

    os.makedirs(os.path.dirname(TOKEN_PATH), exist_ok=True)
    with open(TOKEN_PATH, "w") as f:
        f.write(creds.to_json())

    print(f"Token saved to: {TOKEN_PATH}")
    print("Gmail authentication complete. You can now run:  python run.py")


if __name__ == "__main__":
    main()
