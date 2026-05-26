# Swiss Fintech PM/PO Job Watcher - Claude Code Routine

## Purpose

This routine scrapes career pages of Swiss fintech companies daily and
delivers a digest of new Product Manager / Product Owner openings to
heer.luca@gmail.com via the Gmail connector.

## How to run this routine

When triggered (manually or on schedule), execute these steps in order:

### Step 1: Run the pipeline

```bash
python run.py
```

This will:
- Load companies from `companies.xlsx`
- Resolve career pages (cached for 30 days in `cache/careers_map.json`)
- Fetch job listings from each ATS
- Match PM/PO titles against the allowlist/denylist
- Diff against `state/seen_jobs.json`
- Write `logs/pending_email.json` if new jobs were found (and it is not the first run)
- Update state

Watch the output for the line `PENDING_EMAIL: logs/pending_email.json`.

### Step 2: Send the email (if pending)

If `logs/pending_email.json` exists after step 1, read it and send via the
Gmail connector:

```python
import json
with open("logs/pending_email.json") as f:
    msg = json.load(f)
# msg keys: to, subject, body, new_job_count
```

Use the Gmail MCP `create_draft` tool with:
- `to`: the value of `msg["to"]`
- `subject`: the value of `msg["subject"]`
- `body`: the value of `msg["body"]`

After successfully creating the draft, delete `logs/pending_email.json`.

### Step 3: Log outcome

Print a one-line summary: companies checked, new jobs, email status.

## First run (seeding)

On the very first run `state/seen_jobs.json` does not exist. The pipeline
seeds it with all currently open PM/PO roles WITHOUT emailing. Only
subsequent runs will produce a digest for genuinely new postings.
Expected output: `Email status: skipped (first run)`.

## Dry-run (for tuning)

```bash
python run.py --dry-run
```

Prints the digest that WOULD be sent without modifying state or writing
a pending email file. Use this while tuning match patterns in `match.py`.

## Schedule

Run daily at 07:00 Europe/Zurich.

## Files

| File | Purpose |
|---|---|
| `companies.xlsx` | Input: company list (place in repo root) |
| `cache/careers_map.json` | 30-day cache of resolved career URLs |
| `state/seen_jobs.json` | Tracks job IDs already notified |
| `logs/pending_email.json` | Transient: email payload awaiting send |
| `logs/run_<ts>.log` | Per-run debug log |
