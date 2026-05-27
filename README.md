# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and sends a Gmail
digest when new Product Manager / Product Owner roles appear. One draft
per batch of new postings; nothing sent when nothing is new.

---

## How it works

1. Reads the company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and web search.
   Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs (Workday, Greenhouse,
   Lever, Personio, SmartRecruiters, Ashby, Teamtailor, Recruitee) or
   falls back to HTML scraping.
4. Filters listings through an allowlist/denylist matcher (see MATCHING.md).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Writes a digest payload to `state/pending_email.json`.
7. Claude Code dispatches the draft via the Gmail connector (MCP).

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
named **"All Companies"** and auto-detects the header row by looking for a
cell containing the text "Company". The sheet must have columns for company
name, location (HQ), and a description field; there are no career-page URLs
-- the routine discovers those itself.

### 3. First seeding run

On the first run the state file does not exist. The routine seeds it with
all currently open PM/PO roles **without writing a pending email**. Only
subsequent runs trigger notifications for genuinely new postings.

```bash
python run.py
```

Expected output ending with `Email status: skipped (first run / seeding)`.

### 4. Dry-run mode

Use `--dry-run` to preview what would be emailed without writing state
or the pending-email file. Useful when tuning the matcher:

```bash
python run.py --dry-run
```

---

## Running as a Claude Code routine (recommended)

Gmail dispatch goes through the **Gmail MCP connector** that Claude Code
has authenticated access to. Claude Code reads `CLAUDE.md` and handles
the full flow automatically.

### Interactive invocation

Open this repository in Claude Code and ask:

```
Run the Swiss fintech PM/PO job watcher routine.
```

Claude Code will:
1. Execute `python run.py`
2. Check the exit code
3. Read `state/pending_email.json` if new jobs were found
4. Create a Gmail draft via the Gmail connector
5. Mark the pending file as sent

### Scheduled via cron (Claude Code as runtime)

Add the following to crontab (`crontab -e`):

```
0 7 * * * TZ=Europe/Zurich /path/to/claude --print "Run the Swiss fintech PM/PO job watcher routine" --project /path/to/claude-code-routine >> /path/to/claude-code-routine/logs/cron_claude.log 2>&1
```

This runs the watcher every day at 07:00 Swiss time via Claude Code,
which handles Gmail dispatch automatically.

**Idempotency:** Running the routine twice in one day is safe. The second
run finds all jobs already in state and produces no pending email.

---

## Standalone Python cron (fallback, no Claude Code)

If you want to run as a raw Python script without Claude Code, you can
use the OAuth-based Gmail sender as a fallback:

### Gmail OAuth setup (one-time)

**a) Create Google Cloud credentials:**

1. Go to https://console.cloud.google.com/ and create or select a project.
2. Enable the **Gmail API** for the project.
3. Go to Credentials, then Create credentials, then OAuth 2.0 Client IDs.
4. Choose application type: Desktop app.
5. Download the JSON file and save it to `~/.config/gm_credentials.json`.
   (Or set the `GMAIL_CREDENTIALS_PATH` environment variable.)

**b) Uncomment the Google API deps in requirements.txt, then install:**

```bash
pip install -r requirements.txt
```

**c) Run the auth flow once:**

```bash
python setup_gmail_auth.py
```

A browser window opens for Google sign-in. After approval, a token is
saved to `~/.config/gm_token.json`. The cron job refreshes it automatically.

**d) Modify run.py to call the OAuth sender after writing the pending file.**
   (The pending file contains everything needed: to, subject, body.)

### Standalone crontab line

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

---

## File structure

```
claude-code-routine/
  companies.xlsx            <- you place this here
  CLAUDE.md                 <- Claude Code routine instructions
  load_companies.py         <- reads the spreadsheet
  resolve_careers.py        <- discovers career pages and ATS type
  fetch_jobs.py             <- fetches listings from each ATS
  match.py                  <- PM/PO title allowlist/denylist matcher
  notify.py                 <- state diff and email payload composition
  gmail_send.py             <- OAuth Gmail helper (standalone fallback)
  setup_gmail_auth.py       <- one-time OAuth setup (standalone mode only)
  run.py                    <- main orchestrator (--dry-run flag here)
  requirements.txt          <- pinned dependencies
  MATCHING.md               <- human-readable matching rules
  cache/
    careers_map.json        <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json          <- previously notified job IDs
    pending_email.json      <- transient: email payload awaiting Gmail dispatch
  logs/
    run_<timestamp>.log     <- one log file per run
```

---

## Tuning the matcher

Edit `match.py` -- the patterns are in two clearly commented blocks at
the top of the file. See `MATCHING.md` for the full current rule set.

Test your changes without sending email or touching state:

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

---

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token (standalone mode) |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth secrets (standalone mode) |
