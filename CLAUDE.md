# PM/PO Job Watcher - Claude Code Routine

This routine finds new Product Manager / Product Owner job postings at Swiss fintech
companies and creates a Gmail digest draft for review.

---

## Daily routine (run this every time the session starts)

### Step 1 - Run the pipeline

```bash
python run.py --send-mode outbox
```

This loads companies, resolves career pages, fetches job listings, filters PM/PO roles,
diffs against state, and writes a pending email to `outbox/pending_email.json` if new
jobs were found. State is updated so repeated runs do not re-send.

### Step 2 - Send the digest (if outbox has a pending email)

After `run.py` completes, check whether `outbox/pending_email.json` exists:

```bash
cat outbox/pending_email.json
```

If the file exists, read the `to`, `subject`, and `body` fields, then call
`mcp__Gmail__create_draft` with those values to create the digest as a Gmail draft.

After creating the draft, delete the outbox file so it does not re-trigger:

```bash
rm outbox/pending_email.json
```

### Step 3 - Report summary

Print a brief summary: how many companies were checked, how many PM/PO roles found,
how many were new, and whether a Gmail draft was created.

---

## Dry-run (preview without state changes)

```bash
python run.py --dry-run
```

Prints what would be emailed. Useful for testing the matcher after adding companies.

---

## Tuning the job title matcher

Edit the `DENYLIST_PATTERNS` and `ALLOWLIST_PATTERNS` blocks at the top of `match.py`.
Test specific titles without running the full pipeline:

```bash
python match.py "Head of Product DACH" "Product Marketing Manager" "Produktmanager:in"
```

See `MATCHING.md` for the full current rule set.

---

## First-run seeding

On the very first run (no `state/seen_jobs.json`), the routine seeds the state with all
currently open PM/PO roles WITHOUT sending a draft. This avoids a giant first notification.
The console output will show `Email sent: skipped (first run)`.

Run a second time to confirm the seeding worked and that no spurious email is triggered.

---

## Notes

- **Cache**: `cache/careers_map.json` caches career page resolutions for 30 days.
  Delete a company's entry there to force re-resolution.
- **State**: `state/seen_jobs.json` tracks all notified job IDs. Jobs not seen for
  60 days are pruned so re-posted roles can re-alert.
- **Coverage gaps**: Companies whose career page could not be resolved are listed at
  the bottom of each digest and in the run log as `WARNING Unresolved`.
