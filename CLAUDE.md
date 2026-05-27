# Swiss Fintech PM/PO Job Watcher -- Claude Code Routine

This repository is a scheduled Claude Code routine. When a session starts,
follow the steps below to run the job watcher and send the digest email.

---

## What this routine does

1. Reads Swiss fintech company names from `companies.xlsx`.
2. Discovers each company's career page (with 30-day cache).
3. Fetches job listings from known ATS platforms (Workday, Greenhouse, Lever,
   Personio, SmartRecruiters, Ashby, Teamtailor, Recruitee) or HTML fallback.
4. Filters listings through the PM/PO title matcher (`match.py`).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. If new postings exist, composes a digest and writes it to
   `outbox/pending_email.json`.
7. Creates a Gmail draft via the Gmail MCP connector.

---

## Session instructions

Run these steps in order. Do not skip any step.

### Step 1 -- Run the pipeline

```bash
python run.py --prepare-email
```

This runs the full pipeline, updates `state/seen_jobs.json`, and writes
`outbox/pending_email.json` if there are new PM/PO postings to report.
If it is the very first run (no state file), it seeds the state without
writing an outbox file -- no email is sent on a seeding run.

### Step 2 -- Check for pending email

After the command completes, check whether the outbox file was created:

```bash
ls outbox/pending_email.json 2>/dev/null && echo "PENDING" || echo "NONE"
```

If the output is `NONE`, the run is complete -- no new jobs were found.
Log the run summary and stop.

### Step 3 -- Send the digest via Gmail MCP (only if PENDING)

Read the outbox file:

```bash
cat outbox/pending_email.json
```

Parse the `subject`, `body`, and `to` fields, then create a Gmail draft
using the Gmail MCP connector (`create_draft` tool) with:
- `to`: the value of the `to` field (heer.luca@gmail.com)
- `subject`: the value of the `subject` field
- `body`: the value of the `body` field

After the draft is successfully created, delete the outbox file so it does
not get re-sent on the next run:

```bash
rm outbox/pending_email.json
```

### Step 4 -- Report outcome

Print a short summary:
- How many companies were checked
- How many new PM/PO postings were found
- Whether a Gmail draft was created (and its subject line)
- Any companies that could not be resolved this run

---

## First-run note

On the very first run, `state/seen_jobs.json` does not exist. The pipeline
seeds the state with all currently open PM/PO roles and exits without writing
an outbox file. This prevents a giant first-email dump. The next run (day 2+)
will report only genuinely new postings.

---

## Dry-run (debugging / matcher tuning)

To preview what would be emailed without updating state or creating a draft:

```bash
python run.py --dry-run
```

---

## Matcher tuning

The PM/PO filter patterns are in `match.py` (two clearly commented blocks).
Audit rules in `MATCHING.md`. Test changes with:

```bash
python match.py "Head of Product DACH" "Product Marketing Manager"
```

---

## Coverage gaps

Companies that could not be resolved appear at the bottom of each digest
and in the run log. To force re-resolution of a company, delete its entry
from `cache/careers_map.json` and re-run.
