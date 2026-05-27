#!/usr/bin/env bash
# gmail_send_mcp.sh
#
# Bridge between the Python job watcher and the Claude Code Gmail MCP connector.
#
# Usage: bash gmail_send_mcp.sh <path-to-payload.json>
#
# The JSON file must contain: {"to": "...", "subject": "...", "body": "..."}
#
# Requires: Claude Code CLI installed and authenticated (claude command available).
# The CLI uses the Gmail MCP connector that is already authenticated in the
# Claude Code on the web environment.

set -euo pipefail

PAYLOAD_FILE="${1:?Usage: gmail_send_mcp.sh <payload.json>}"

if [[ ! -f "$PAYLOAD_FILE" ]]; then
  echo "ERROR: payload file not found: $PAYLOAD_FILE" >&2
  exit 1
fi

TO=$(python3 -c "import json,sys; d=json.load(open('$PAYLOAD_FILE')); print(d['to'])")
SUBJECT=$(python3 -c "import json,sys; d=json.load(open('$PAYLOAD_FILE')); print(d['subject'])")
BODY=$(python3 -c "import json,sys; d=json.load(open('$PAYLOAD_FILE')); print(d['body'])")

# Ask Claude Code to send the email using the Gmail MCP connector.
# --print runs one non-interactive turn and exits.
claude --print "Use the Gmail MCP tool to send an email with these exact details:
To: ${TO}
Subject: ${SUBJECT}

Body:
${BODY}

Send it now using the mcp Gmail create_draft tool (or send tool if available).
Reply with only: SENT or DRAFT_CREATED" 2>&1

EXIT_CODE=$?
if [[ $EXIT_CODE -ne 0 ]]; then
  echo "ERROR: claude command failed with exit code $EXIT_CODE" >&2
  exit $EXIT_CODE
fi
