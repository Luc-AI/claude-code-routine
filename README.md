# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and emails a digest
when new Product Manager / Product Owner roles appear. One email per batch
of new postings; no email when nothing is new.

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
6. Sends a single digest email via the Gmail API if new roles are found.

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
cell containing the text "Company".

### 3. Gmail -- choose one of two sending modes

**Mode A (recommended): Claude Code routine with Gmail MCP connector**

If you run this as a scheduled Claude Code routine (claude.ai/code), the Gmail
MCP connector is already authenticated. No extra setup needed. Claude reads
`outbox/pending_email.json` after each run and creates a Gmail draft via the
MCP `create_draft` tool. Review the draft and hit Send.

See `CLAUDE.md` for the exact routine instructions.

**Mode B: Standalone cron with Gmail OAuth**

For a cron job running without Claude, the script sends email directly via the
Gmail API.

a) Create a Google Cloud project, enable the Gmail API, and download an
OAuth 2.0 credentials file (Desktop app type) to `~/.config/gm_credentials.json`.

b) Run the auth flow once:

```bash
python setup_gmail_auth.py
```

A browser window opens for sign-in. The token is saved to
`~/.config/gm_token.json` and refreshed automatically on every cron run.

c) In this mode, run `python run.py` directly (not `--prepare-email`).

### 4. First seeding run (Mode A)

On the very first run the state file does not exist. The routine seeds it
with all currently open PM/PO roles **without sending an email**. Only
subsequent runs trigger notifications for genuinely new postings.

```bash
# Claude Code routine mode (creates outbox file, not a direct send)
python run.py --prepare-email

# Standalone cron mode (direct OAuth send)
python run.py
```

Expected output ending with `Email sent: skipped (first run)`.

### 5. Dry-run mode (both modes)

Use `--dry-run` to preview what would be emailed without sending anything
or modifying state. Useful for tuning the matcher:

```bash
python run.py --dry-run
```

---

## Scheduling

### Option A: Claude Code scheduled routine

Set up a daily scheduled session on claude.ai/code pointing to this repo.
The `CLAUDE.md` file tells Claude exactly what to run each session. Claude
handles the Gmail draft creation via MCP connector.

### Option B: System cron (standalone OAuth mode)

Add the following line to your crontab (`crontab -e`) for standalone OAuth mode:

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

This runs the watcher every day at 07:00 Swiss time.

**Idempotency:** Running the script twice in one day is safe. The second run
finds all jobs already in state and sends no email.

**Environment variables (optional overrides):**

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token location |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets |

---

## File structure

```
claude-code-routine/
  companies.xlsx          <- you place this here
  CLAUDE.md               <- Claude Code routine instructions (session steps)
  load_companies.py       <- reads the spreadsheet
  resolve_careers.py      <- discovers career pages and ATS type
  fetch_jobs.py           <- fetches listings from each ATS
  match.py                <- PM/PO title allowlist/denylist matcher
  notify.py               <- state diff, email composition, outbox writer
  gmail_send.py           <- Gmail OAuth send helper (Mode B / cron only)
  setup_gmail_auth.py     <- one-time OAuth setup (Mode B only)
  run.py                  <- orchestrator (--dry-run, --prepare-email)
  requirements.txt        <- pinned dependencies
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  outbox/
    pending_email.json    <- written by --prepare-email; deleted after send
  state/
    seen_jobs.json        <- previously notified job IDs
  logs/
    run_<timestamp>.log   <- one log file per run
```

---

## Tuning the matcher

Edit `match.py` -- the patterns are in two clearly commented blocks at the
top of the file. See `MATCHING.md` for the full current rule set.

Test your changes without sending email:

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
