# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and notifies when new
Product Manager / Product Owner roles appear. One digest per batch of new postings;
silent when nothing is new.

---

## How it works

1. Reads company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and DuckDuckGo search.
   Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs (Workday, Greenhouse,
   Lever, Personio, SmartRecruiters, Ashby, Teamtailor, Recruitee) or
   falls back to HTML scraping.
4. Filters listings through an allowlist/denylist matcher (see `MATCHING.md`).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Notifies via Gmail (see Scheduling below for the two delivery options).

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

### 3. First seeding run

On the very first run the state file does not exist. The routine seeds it
with all currently open PM/PO roles **without sending a notification**. Only
subsequent runs trigger notifications for genuinely new postings.

```bash
python run.py --send-mode outbox   # Claude Code mode
# or
python run.py                      # OAuth mode
```

Expected output ending with `Email sent: skipped (first run)`.

### 4. Dry-run mode

Use `--dry-run` to preview what would be sent without modifying state:

```bash
python run.py --dry-run
```

---

## Scheduling

There are two delivery modes. Choose the one that matches your setup.

### Option A: Claude Code routine (recommended -- uses Gmail connector, no OAuth needed)

This is the intended approach when running Claude Code on the web. Claude runs the
pipeline and creates a Gmail draft via the already-authenticated MCP connector.

See `CLAUDE.md` for the exact steps Claude follows each session.

**Cron line (local machine running `claude` CLI, 07:00 Zurich):**

```
0 7 * * * TZ=Europe/Zurich claude -p "run the PM/PO job watcher routine" /path/to/claude-code-routine >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

**Result**: a draft appears in your Gmail Drafts folder whenever new PM/PO roles are
found. Review and send with one click, or set a Gmail filter to auto-send drafts
matching the subject pattern `Neue PM/PO-Stellen:`.

### Option B: Traditional Python cron (sends email directly via Gmail API)

Requires one-time Gmail OAuth setup (see below). Sends the digest email directly.

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

**Idempotency (both options):** Running the script twice in one day is safe. The
second run finds all jobs already in state and sends nothing.

---

### Gmail OAuth setup (Option B only)

**a) Create Google Cloud credentials:**

1. Go to https://console.cloud.google.com/ and create (or select) a project.
2. Enable the **Gmail API** for the project.
3. Go to "Credentials" -> "Create credentials" -> "OAuth 2.0 Client IDs".
4. Choose application type: **Desktop app**.
5. Download the JSON file and save it to `~/.config/gm_credentials.json`.
   (Or set the `GMAIL_CREDENTIALS_PATH` environment variable to a different path.)

**b) Run the auth flow once:**

```bash
python setup_gmail_auth.py
```

A browser window opens for Google sign-in. After approval, a token is saved to
`~/.config/gm_token.json`. The cron job refreshes this token automatically.

**Environment variables (Option B):**

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token location |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets |

---

## File structure

```
claude-code-routine/
  companies.xlsx          <- you place this here
  CLAUDE.md               <- instructions for Claude Code routine
  load_companies.py       <- reads the spreadsheet
  resolve_careers.py      <- discovers career pages and ATS type
  fetch_jobs.py           <- fetches listings from each ATS
  match.py                <- PM/PO title allowlist/denylist matcher
  notify.py               <- state diff and email composition
  gmail_send.py           <- Gmail API send helper (Option B)
  setup_gmail_auth.py     <- one-time OAuth setup (Option B)
  run.py                  <- main orchestrator
  requirements.txt        <- pinned dependencies
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json        <- previously notified job IDs
  outbox/
    pending_email.json    <- transient; Claude reads this and creates Gmail draft
  logs/
    run_<timestamp>.log   <- one log file per run
```

---

## Tuning the matcher

Edit `match.py` -- the patterns are in two clearly commented blocks at the top of
the file. See `MATCHING.md` for the full current rule set.

Test changes without sending anything:

```bash
python match.py "Head of Product DACH" "Product Marketing Manager"
python run.py --dry-run
```

---

## Coverage gaps

Companies whose career page could not be resolved appear in:
- The run log as `WARNING Unresolved: <name>`
- The digest footer under "Nicht pruefbar diesen Run"
- `cache/careers_map.json` with `"status": "unresolved"`

To force re-resolution of a specific company, delete its entry from
`cache/careers_map.json` and re-run.
