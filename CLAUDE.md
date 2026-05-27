# Claude Code Routine: Swiss Fintech PM/PO Job Watcher

## What this project does

Daily routine that checks career pages of Swiss fintech companies and sends
a Gmail digest whenever new Product Manager / Product Owner roles appear.

## How to run this routine

When invoked (manually or by schedule), execute these steps in order:

### Step 1 -- Run the Python pipeline

```bash
python run.py
```

Capture the exit code:
- **Exit 0**: Pipeline ran cleanly; nothing to email (no new jobs, or first-run seeding).
- **Exit 10**: New jobs found; `state/pending_email.json` was written and needs dispatch.
- **Exit 1+**: Fatal error; check `logs/` for details. Do NOT send any email.

### Step 2 -- Send the digest (only on exit code 10)

If `run.py` exits with code 10, read `state/pending_email.json`:

```json
{
  "to": "heer.luca@gmail.com",
  "subject": "Neue PM/PO-Stellen: 3 neue Treffer (27.05.2026)",
  "body": "...",
  "new_jobs_count": 3,
  "created_at": "2026-05-27",
  "sent": false
}
```

Create a Gmail draft using the Gmail connector:
- **to**: the `to` field from the JSON (array of one address)
- **subject**: the `subject` field from the JSON
- **body**: the `body` field from the JSON

After the draft is created successfully, mark the email as dispatched by
setting `"sent": true` in `state/pending_email.json` (use the
`notify.mark_email_sent()` function, or update the file directly).

### Step 3 -- Report outcome

Print a one-line summary to stdout:
- On success: `Routine complete. N new PM/PO job(s) found. Draft created in Gmail.`
- On no new jobs: `Routine complete. No new PM/PO jobs found since last run.`
- On first run: `Routine complete. First run: state seeded with N job(s). No email sent.`
- On error: include the error message.

---

## Important behaviours

- **Idempotency**: Running twice in one day is safe. The second run finds all
  jobs already in state and produces no pending email.
- **First-run seeding**: If `state/seen_jobs.json` does not exist, the run
  seeds state with all current matches and exits with code 0 (no email).
  The NEXT run will diff from this baseline and email genuine new postings.
- **Dry-run mode**: `python run.py --dry-run` prints the would-be email to
  stdout and writes nothing. Use this when tuning the matcher.
- **Do not double-send**: If `state/pending_email.json` already has `"sent": true`,
  skip Gmail dispatch even if exit code was somehow 10.

---

## Key files

| File | Purpose |
|---|---|
| `companies.xlsx` | Company list (place in repo root before first run) |
| `state/seen_jobs.json` | Persists known job IDs across runs |
| `state/pending_email.json` | Transient: email payload awaiting dispatch |
| `cache/careers_map.json` | 30-day cache of resolved career URLs |
| `logs/run_<timestamp>.log` | Full debug log per run |
| `MATCHING.md` | Human-readable explanation of all matching rules |

---

## Cron / scheduled invocation

The cron job should invoke `claude` (the Claude Code CLI), not `python run.py`
directly, so that the Gmail MCP connector is available for draft creation.

Example crontab line (07:00 Europe/Zurich daily):

```
0 7 * * * TZ=Europe/Zurich /path/to/claude --print "Run the Swiss fintech PM/PO job watcher routine" --project /path/to/claude-code-routine >> /path/to/claude-code-routine/logs/cron_claude.log 2>&1
```

Claude Code will read this file (CLAUDE.md) and follow the steps above.

---

## Tuning the title matcher

Edit `match.py` -- the `DENYLIST_PATTERNS` and `ALLOWLIST_PATTERNS` blocks
at the top of the file. Then test without touching state:

```bash
python match.py "Head of Product DACH" "Product Marketing Manager"
python run.py --dry-run
```

See `MATCHING.md` for the full rule documentation.

---

## Extending the company list

Add rows to `companies.xlsx` in the `All Companies` sheet.
Delete the company's entry from `cache/careers_map.json` if you want to
force immediate re-resolution. Otherwise the cache TTL is 30 days.
