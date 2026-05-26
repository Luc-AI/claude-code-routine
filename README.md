# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and delivers a digest
when new Product Manager / Product Owner roles appear. One digest per batch
of new postings; no message when nothing is new.

---

## How it works

1. Reads company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and web search.
   Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs (Workday, Greenhouse,
   Lever, Personio, SmartRecruiters, Ashby, Teamtailor, Recruitee) or
   falls back to HTML scraping.
4. Filters listings through an allowlist/denylist matcher (see MATCHING.md).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Writes a digest payload to `logs/pending_email.json` if new roles exist.
7. The Claude Code session reads that file and sends a Gmail draft via the
   authenticated Gmail connector.

---

## Setup

### 1. Clone and install dependencies

```bash
git clone <repo-url>
cd claude-code-routine
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Place the company spreadsheet

Copy `companies.xlsx` into the repo root. The routine reads the sheet
named **"All Companies"** and auto-detects the header row (the one
containing the text "Company").

### 3. First seeding run

On the very first run `state/seen_jobs.json` does not exist. The routine
seeds it with all currently open PM/PO roles **without sending a digest**.
Only subsequent runs notify you of genuinely new postings.

```bash
python run.py
```

Expected output ends with `Email status: skipped (first run)`.

### 4. Dry-run mode

Use `--dry-run` to preview what would be sent without modifying state or
writing a pending email. Useful for tuning the matcher:

```bash
python run.py --dry-run
```

---

## Scheduling (Claude Code Routine)

This watcher runs as a daily **Claude Code scheduled session**. The Python
pipeline handles all scraping and state management; the Claude Code session
handles sending the digest via the pre-authenticated Gmail connector.

### Recommended: Claude Code session cron

Configure a daily session that triggers this prompt (e.g. via the Claude
Code web platform or by invoking the CLI):

```
Run the PM/PO job watcher routine in /path/to/claude-code-routine.
Follow the steps in CLAUDE.md exactly.
```

Or via the `claude` CLI on a machine where Claude Code is installed:

```
0 7 * * * TZ=Europe/Zurich /usr/local/bin/claude --print \
  "Follow CLAUDE.md: run the Swiss fintech PM/PO job watcher in $(pwd)" \
  >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

### Alternative: standalone Python cron (OAuth2)

If you want to run the Python scripts directly without a Claude Code session,
you need Gmail OAuth2 credentials. Uncomment the Google auth lines in
`requirements.txt`, install them, then:

```bash
python setup_gmail_auth.py  # one-time browser sign-in
```

Crontab line:

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python \
  /path/to/claude-code-routine/run_standalone.py \
  >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

**Idempotency:** Running the routine twice in one day is safe. The second
run finds all jobs already in state and writes no pending email.

---

## File structure

```
claude-code-routine/
  companies.xlsx          <- place here (not committed)
  load_companies.py       <- reads the spreadsheet
  resolve_careers.py      <- discovers career pages and ATS type
  fetch_jobs.py           <- fetches listings from each ATS
  match.py                <- PM/PO title allowlist/denylist matcher
  notify.py               <- state diff and email payload writer
  gmail_send.py           <- optional OAuth2 Gmail sender (standalone mode)
  setup_gmail_auth.py     <- optional one-time OAuth setup (standalone mode)
  run.py                  <- main orchestrator (--dry-run flag here)
  requirements.txt        <- pinned dependencies
  CLAUDE.md               <- instructions for Claude Code sessions
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json        <- previously notified job IDs
  logs/
    pending_email.json    <- transient: digest payload awaiting send
    run_<timestamp>.log   <- one log file per run
```

---

## Tuning the matcher

Edit `match.py` - the patterns are in two clearly commented blocks at the
top of the file. See `MATCHING.md` for the full current rule set.

Test changes without sending:

```bash
python match.py "Head of Product DACH" "Product Marketing Manager"
python run.py --dry-run
```

---

## Coverage gaps

Companies whose career page could not be resolved appear in:
- The run log as `WARNING Unresolved: <name>`
- The digest email footer under "Nicht pruefbar diesen Run"
- `cache/careers_map.json` with `"status": "unresolved"`

To force re-resolution of a specific company, delete its entry from
`cache/careers_map.json` and re-run.
