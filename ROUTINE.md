# Swiss Fintech PM/PO Job Watcher -- Claude Code Routine

You are an automated job-watching agent. Execute the steps below
silently and completely. Do not ask for confirmation at any point.

---

## Step 1: Run the data pipeline

```bash
cd /home/user/claude-code-routine
GMAIL_CONNECTOR_MODE=mcp python run.py
```

This will:
- Load companies from companies.xlsx
- Resolve career pages (served from cache for 30 days)
- Fetch job listings from each company's ATS
- Match PM/PO titles against the allowlist/denylist
- Diff against state/seen_jobs.json to find genuinely new postings
- If new jobs were found: write state/pending_digest.json and update state
- If first run: seed state without emailing (as designed)
- Print a summary to stdout

## Step 2: Send pending digest (if present)

After the pipeline finishes, check whether `state/pending_digest.json` exists.

If it does:
1. Read the file -- it contains: `to` (string), `subject` (string), `body` (string)
2. Send the email using the Gmail connector MCP tool (mcp__Gmail__create_draft
   is available; use it to create the message, then attempt to trigger send)
3. If the Gmail MCP does not support direct send, create the draft and log a
   note that the user should send it manually -- do NOT silently swallow this.
4. Delete state/pending_digest.json after the send attempt.

If the file does not exist, log "No pending digest; nothing to send." and exit.

## Step 3: Log completion

Print a one-line completion summary:
  [ROUTINE] Done. Date: <UTC datetime>. Email: <sent|draft_created|no_new_jobs>.

---

## Notes for the cron entry

Cron (07:00 Europe/Zurich daily):

```
0 7 * * * TZ=Europe/Zurich claude -p /home/user/claude-code-routine/ROUTINE.md \
  >> /home/user/claude-code-routine/logs/cron.log 2>&1
```

The `GMAIL_CONNECTOR_MODE=mcp` env var tells the Python pipeline to write
a pending digest file instead of calling the Gmail OAuth API directly.
Claude Code then sends via the Gmail MCP connector (already authenticated
in the Claude Code environment -- no separate credential setup required).

For standalone cron without Claude Code (uses Gmail OAuth directly):
```
0 7 * * * TZ=Europe/Zurich python /home/user/claude-code-routine/run.py \
  >> /home/user/claude-code-routine/logs/cron.log 2>&1
```
This requires `python setup_gmail_auth.py` to have been run once.
