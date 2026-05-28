# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies and emails a digest when new
Product Manager / Product Owner roles appear. One email per batch of new
postings; silent when nothing is new.

---

## How it works

1. Reads company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and web search.
   Results are cached 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs -- Personio, Greenhouse,
   Teamtailor, Workday, Lever, SmartRecruiters, Ashby, Recruitee -- or falls
   back to HTML scraping for unknown platforms.
4. Filters listings through an allowlist/denylist matcher (see `MATCHING.md`).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Emails a single digest if new roles are found.

---

## Deployment options

### Option A: Claude Code on the web (recommended)

The pipeline writes a pending email to `state/pending_email.json`. Claude Code
(the scheduled runtime) reads it and sends via the Gmail MCP connector. No
credential files or OAuth setup required.

See `CLAUDE.md` for the exact steps Claude follows on each scheduled run.

**Schedule:** daily at 07:00 Europe/Zurich via Claude Code on the web.

### Option B: Standalone cron job (OAuth)

Run the pipeline directly from a machine. Email is sent via the Gmail API
using a stored OAuth token.

```bash
GMAIL_SEND_MODE=oauth python run.py
```

**One-time OAuth setup:**

1. Go to https://console.cloud.google.com/ and create or select a project.
2. Enable the Gmail API.
3. Create OAuth 2.0 credentials (Desktop app type).
4. Download the JSON and save it to `~/.config/gm_credentials.json`
   (or set `GMAIL_CREDENTIALS_PATH`).
5. Run the auth flow once:
   ```bash
   python setup_gmail_auth.py
   ```
   A browser window opens for Google sign-in. The token is saved to
   `~/.config/gm_token.json` and auto-refreshes on subsequent runs.

**Crontab line (07:00 Zurich, Option B):**

```
0 7 * * * TZ=Europe/Zurich GMAIL_SEND_MODE=oauth /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

**Idempotency:** Running twice in one day is safe. The second run finds all
jobs already in state and does not send.

---

## Setup (both options)

### 1. Clone and install dependencies

```bash
git clone <repo-url>
cd claude-code-routine
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

The Google API packages in `requirements.txt` are needed only for Option B
(OAuth). Option A skips them entirely.

### 2. Place the company spreadsheet

Copy `companies.xlsx` into the repo root. The routine reads the sheet named
**"All Companies"** and auto-detects the header row by looking for a cell
containing the text "Company".

### 3. First seeding run

On the very first run the state file does not exist. The routine seeds it with
all currently open PM/PO roles **without sending an email**, so you do not get
spammed on day one. Only subsequent runs trigger notifications.

```bash
python run.py        # Option A (Claude Code)
# or
GMAIL_SEND_MODE=oauth python run.py   # Option B (OAuth cron)
```

Expected output: `Email sent: skipped (first run)`.

### 4. Dry-run mode

Preview what would be emailed without sending or changing state:

```bash
python run.py --dry-run
```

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
  gmail_send.py           <- email dispatch (file mode or OAuth)
  setup_gmail_auth.py     <- one-time OAuth setup (Option B only)
  run.py                  <- main orchestrator (--dry-run flag here)
  requirements.txt        <- pinned dependencies
  CLAUDE.md               <- Claude Code routine instructions
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache, gitignored)
  state/
    seen_jobs.json        <- previously notified job IDs (gitignored)
    pending_email.json    <- written when new jobs found; deleted after send
  logs/
    run_<timestamp>.log   <- one log file per run (gitignored)
```

---

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_SEND_MODE` | `file` | `file` = MCP connector mode; `oauth` = direct send |
| `PENDING_EMAIL_PATH` | `state/pending_email.json` | Where to write the pending email |
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token (Option B) |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets (Option B) |

---

## Tuning the matcher

Edit `match.py` -- the patterns are in two clearly commented blocks at the top.
See `MATCHING.md` for the full current rule set.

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
