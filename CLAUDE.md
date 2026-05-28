# Claude Code Routine: Swiss Fintech PM/PO Job Watcher

This file instructs Claude Code on how to run this project as a scheduled routine.

## What this routine does

Checks career pages of Swiss fintech companies daily, finds new Product Manager /
Product Owner roles, and emails a digest to heer.luca@gmail.com. Runs quietly
when nothing is new.

## Routine execution steps

Run these steps in order every scheduled session:

### 1. Run the job watcher pipeline

```bash
cd /home/user/claude-code-routine
python run.py
```

This performs all five pipeline stages (load companies, resolve career pages,
fetch listings, match PM/PO titles, diff against state). If new roles are found
and it is not the seeding run, it writes `state/pending_email.json` and logs
`PENDING_EMAIL_READY`.

### 2. Send the digest email via the Gmail MCP connector

Check whether a pending email was produced:

```bash
cat state/pending_email.json 2>/dev/null
```

If the file exists and has content:
- Read `to`, `subject`, and `body` from the JSON.
- Call `mcp__Gmail__create_draft` with those values to create the digest draft
  in the Gmail account.
- After successfully creating the draft, delete the pending file:
  ```bash
  rm state/pending_email.json
  ```

If the file does not exist, no email is needed -- log it and move on.

### 3. Persist state and cache

Commit any changes to state and cache so the next run has a correct baseline:

```bash
git add state/seen_jobs.json cache/careers_map.json
git diff --staged --quiet || git commit -m "chore: job-watcher state $(date -u +%Y-%m-%d)"
git push -u origin claude/bold-cori-ea2vU
```

## Flags

| Flag | Effect |
|---|---|
| `--dry-run` | Runs the full pipeline but skips email and state write. Prints what would be sent. |
| `--companies PATH` | Use a different spreadsheet (default: `companies.xlsx`). |
| `--state PATH` | Use a different state file (default: `state/seen_jobs.json`). |

## First-run behaviour

If `state/seen_jobs.json` does not exist, the pipeline seeds it with all
currently open PM/PO roles WITHOUT sending an email. The run log will end with
`Email sent: skipped (first run)`. Subsequent runs report only genuinely new
postings.

## Tuning the matcher

Edit `match.py` (patterns are in the two blocks at the top). Test without
sending:

```bash
python match.py "Head of Product DACH" "Product Marketing Manager"
python run.py --dry-run
```

See `MATCHING.md` for the current full rule set.

## Coverage gaps

Companies whose career page could not be resolved are listed in:
- The run log: `WARNING Unresolved: <name>`
- The digest email footer under "Nicht pruefbar diesen Run"
- `cache/careers_map.json` with `"status": "unresolved"`

To force re-resolution of a company, delete its entry from
`cache/careers_map.json` and re-run.
