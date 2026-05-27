# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and emails a digest
when new Product Manager / Product Owner roles appear. One email per batch
of new postings; no email when nothing is new.

---

## How it works

1. Reads company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and web search.
   Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs (Personio, Teamtailor,
   Greenhouse, Lever, Workday, SmartRecruiters, Ashby, Recruitee, Join)
   or falls back to HTML scraping.
4. Filters listings through an allowlist/denylist matcher (see MATCHING.md).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Sends a single digest email if new roles are found.

---

## Setup

### 1. Clone and install dependencies

```bash
git clone <repo-url>
cd claude-code-routine
pip install -r requirements.txt
```

### 2. Place the company spreadsheet

Copy `companies.xlsx` into the repo root. The routine reads the sheet
named **"All Companies"** and auto-detects the header row by looking for a
cell containing the text "Company".

### 3. Authenticate Gmail

Two options -- pick one:

#### Option A: Gmail OAuth (standalone Python cron -- recommended for servers)

Run this once on the machine that will run the cron job:

```bash
python setup_gmail_auth.py
```

You need a Google Cloud project with the Gmail API enabled and an OAuth 2.0
client credentials JSON saved to `~/.config/gm_credentials.json`.
See the script header for step-by-step instructions.

After this runs, the token at `~/.config/gm_token.json` auto-refreshes.
The cron runs `python run.py` directly.

#### Option B: Gmail MCP connector (Claude Code web environment)

If you are using Claude Code on the web (claude.ai/code), the Gmail
connector is already authenticated. No extra credential setup needed.

Set `GMAIL_CONNECTOR_MODE=mcp` (or use the supplied `ROUTINE.md` which
sets it automatically). The pipeline writes `state/pending_digest.json`
and the Claude Code routine sends it via the Gmail MCP connector.

### 4. First seeding run

On the very first run the state file does not exist. The routine seeds it
with all currently open PM/PO roles **without sending an email**. Only
subsequent runs trigger notifications for genuinely new postings.

```bash
# Option A (standalone):
python run.py

# Option B (Claude Code routine):
claude -p ROUTINE.md
```

Expected output ending with `Email sent: skipped (first run)`.

### 5. Dry-run mode

Use `--dry-run` to preview what would be emailed without sending anything
or modifying state. Useful for tuning the matcher:

```bash
python run.py --dry-run
```

---

## Scheduling (cron)

### Option A: Standalone Python cron (Gmail OAuth)

Add to your crontab (`crontab -e`):

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

### Option B: Claude Code routine cron (Gmail MCP connector)

```
0 7 * * * TZ=Europe/Zurich claude -p /path/to/claude-code-routine/ROUTINE.md >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

Both run at 07:00 Swiss time daily.

**Idempotency:** Running the script twice in one day is safe. The second run
finds all jobs already in state and sends no email.

**Environment variables:**

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token location (Option A) |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets (Option A) |
| `GMAIL_CONNECTOR_MODE` | *(not set)* | Set to `mcp` for Option B |

---

## File structure

```
claude-code-routine/
  companies.xlsx          <- you place this here
  load_companies.py       <- reads the spreadsheet
  resolve_careers.py      <- discovers career pages and ATS type
  fetch_jobs.py           <- fetches listings from each ATS
  match.py                <- PM/PO title allowlist/denylist matcher
  notify.py               <- state diff and email composition
  gmail_send.py           <- Gmail send helper (OAuth or MCP pending file)
  setup_gmail_auth.py     <- one-time OAuth setup (Option A only)
  run.py                  <- main orchestrator (--dry-run flag here)
  ROUTINE.md              <- Claude Code routine prompt (Option B cron)
  requirements.txt        <- pinned dependencies
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json        <- previously notified job IDs
    pending_digest.json   <- transient: email queued for MCP send (Option B)
  logs/
    run_<timestamp>.log   <- one log file per run
```

---

## Tuning the matcher

Edit `match.py` -- the patterns live in two clearly commented blocks at the
top of the file. See `MATCHING.md` for the full current rule set.

Test changes without sending email:

```bash
python match.py "Head of Product DACH" "Product Marketing Manager"
python run.py --dry-run
```

---

## Coverage gaps

Companies whose career page could not be resolved appear in:
- The run log as `WARNING Unresolved: <name>`
- The digest email footer under "Nicht pruefbar in diesem Run"
- `cache/careers_map.json` with `"status": "unresolved"`

To force re-resolution of a specific company, delete its entry from
`cache/careers_map.json` and re-run.

Companies flagged as `js_rendered` require a headless browser to fetch.
These are noted in the run log. Consider adding them to an exception list
with a manually found ATS URL if the company is important to you.
