"""
This module is intentionally unused.

Email is no longer sent directly from Python.  run.py writes
state/pending_email.json; the orchestrating Claude Code session reads it
and delivers the draft via mcp__Gmail__create_draft (the Gmail connector).

See README.md -> "How scheduling works" for the full flow.
"""

raise ImportError(
    "gmail_send is not used.  Email delivery goes via the Gmail connector "
    "(mcp__Gmail__create_draft).  See README.md."
)
