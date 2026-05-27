# Claude Code Instructions: Swiss Fintech PM/PO Job Watcher

This file tells Claude how to run the job-watcher routine and send the
digest email via the Gmail MCP connector.

---

## How to run the routine

```bash
python run.py
```

Claude should run the above command from the repo root and wait for it to
complete. It will print a summary table at the end.

---

## After run.py completes: send the digest

Check whether a pending notification was written:

```bash
cat state/pending_notification.json 2>/dev/null || echo "(no pending notification)"
```

If the file exists and has content, do the following:

1. Read the JSON: it contains `to`, `subject`, and `body` fields.
2. Call `mcp__Gmail__create_draft` with those values:
   - `to`: list containing the email address in the `to` field
   - `subject`: the `subject` field
   - `body`: the `body` field
3. After the draft is created, delete the pending file:
   ```bash
   rm state/pending_notification.json
   ```
4. Log or confirm: "Gmail draft created: <subject>"

If the file does not exist, no new jobs were found this run -- nothing to send.

---

## First run (seeding)

On the very first run, `state/seen_jobs.json` will not exist. The routine
seeds this file with all currently open PM/PO matches WITHOUT creating an
email draft. This is intentional -- it prevents a giant first-run blast.

Expected output on first run: `Email status: skipped (first run / seeding)`

---

## Dry-run (test without touching state or email)

```bash
python run.py --dry-run
```

This prints what would be emailed but neither writes state nor creates a
draft. Use it to test the matcher without side effects.

---

## Scheduler setup (GitHub Actions)

To run this routine on a schedule without keeping a server running, create
`.github/workflows/job-watcher.yml` in the repo:

```yaml
name: Swiss Fintech PM/PO Job Watcher
on:
  schedule:
    - cron: '0 6 * * *'   # 06:00 UTC = 07:00 or 08:00 Zurich depending on DST
  workflow_dispatch:        # also allow manual trigger
jobs:
  watch:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: anthropics/claude-code-action@beta
        with:
          prompt: |
            Run the Swiss fintech PM/PO job watcher by following the
            instructions in CLAUDE.md exactly.
          allowed_tools: "Bash,mcp__Gmail__create_draft"
```

This lets GitHub Actions trigger a Claude Code session daily; Claude runs
the Python scripts and uses the Gmail MCP connector to create the draft.

---

## File layout

```
companies.xlsx             <- place here; never committed
load_companies.py          <- reads the spreadsheet
resolve_careers.py         <- discovers career pages and ATS type (30-day cache)
fetch_jobs.py              <- fetches listings from each ATS
match.py                   <- PM/PO title allowlist/denylist
notify.py                  <- state diff and email composition
gmail_send.py              <- write-pending-file (MCP mode) or send (OAuth mode)
run.py                     <- main orchestrator
MATCHING.md                <- human-readable matching rules
cache/careers_map.json     <- resolved career URLs (auto-created)
state/seen_jobs.json       <- previously notified job IDs (auto-created)
state/pending_notification.json  <- email waiting to be sent (transient)
logs/run_<ts>.log          <- one log file per run
```

---

## Tuning the matcher

Edit `match.py` -- two clearly commented blocks: DENYLIST_PATTERNS (checked
first) and ALLOWLIST_PATTERNS.

Test without sending:
```bash
python match.py "Head of Product DACH" "Product Marketing Manager"
python run.py --dry-run
```

See `MATCHING.md` for the full current rule set.

---

## Standalone / cron mode (alternative to MCP)

If you prefer to run this as a traditional cron job that actually *sends*
email rather than creating a draft, configure OAuth once:

1. Create a Google Cloud project and enable the Gmail API.
2. Download OAuth 2.0 credentials and save to `~/.config/gm_credentials.json`.
3. Run `python setup_gmail_auth.py` once (browser auth flow).
4. Set `GMAIL_STANDALONE=1` in your environment.

Then add to crontab (`crontab -e`):
```
0 7 * * * TZ=Europe/Zurich GMAIL_STANDALONE=1 /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```
