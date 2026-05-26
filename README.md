# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and emails a digest
whenever new Product Manager / Product Owner roles appear. One email per
batch; no email when nothing is new.

---

## How it works

1. Reads company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and DuckDuckGo search.
   Results are cached 30 days in `cache/careers_map.json` to avoid redundant requests.
3. Fetches job listings using ATS-specific JSON APIs (Personio, Greenhouse, Lever,
   Workday, SmartRecruiters, Ashby, Teamtailor, Recruitee) or falls back to HTML.
4. Filters listings through an allowlist/denylist matcher (see MATCHING.md).
5. Diffs against `state/seen_jobs.json` to identify genuinely new postings.
6. Sends a single digest email if new roles are found.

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

Copy `companies.xlsx` into the repo root. The routine reads the sheet named
**"All Companies"** and auto-detects the header row by finding a cell containing
"Company".

### 3. Choose an email sending mode

There are two modes, selected with the `GMAIL_SEND_MODE` environment variable.

#### Mode A: Gmail connector via Claude Code (default, no OAuth setup needed)

This is the default when `GMAIL_SEND_MODE` is unset or set to `"pending"`.

When new jobs are found, `run.py` writes `state/pending_email.json`. The Claude
Code session then reads this file and sends the email via the Gmail MCP connector
(already authenticated -- no credential setup required).

Run the watcher from a Claude Code session:

```bash
python run.py
```

If a pending email was staged, the Claude Code session will call
`mcp__Gmail__create_draft` to deliver it to your inbox as a draft. Open Gmail
and click Send, or set up a Gmail filter to auto-send drafts from this sender.

#### Mode B: Direct Gmail API send (for unattended cron)

Set `GMAIL_SEND_MODE=api`. Requires a one-time OAuth2 setup:

**a) Create Google Cloud credentials:**

1. Go to https://console.cloud.google.com/ and create (or select) a project.
2. Enable the **Gmail API**.
3. Go to "Credentials" -> "Create credentials" -> "OAuth 2.0 Client IDs".
4. Choose application type: **Desktop app**.
5. Download the JSON file and save it to `~/.config/gm_credentials.json`.
   (Or set `GMAIL_CREDENTIALS_PATH` to a different path.)

**b) Run the auth flow once:**

```bash
python setup_gmail_auth.py
```

A browser opens for Google sign-in. After approval a token is saved to
`~/.config/gm_token.json`. The cron job refreshes it automatically.

**c) Set the mode:**

```bash
export GMAIL_SEND_MODE=api
```

Or add it to the crontab line (see Scheduling below).

### 4. First seeding run

On the very first run, `state/seen_jobs.json` does not exist. The routine seeds
it with all currently open PM/PO roles **without sending an email**. Only
subsequent runs trigger notifications for genuinely new postings.

```bash
python run.py
```

Expected output ending with `Email sent: skipped (first run)`.

### 5. Dry-run mode

Preview what would be emailed without sending or modifying state:

```bash
python run.py --dry-run
```

---

## Scheduling (cron)

Add the following line to your crontab (`crontab -e`), using Mode B (API send):

```
0 7 * * * TZ=Europe/Zurich GMAIL_SEND_MODE=api /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

This runs every day at 07:00 Swiss time.

**Idempotency:** Running twice in one day is safe. The second run finds all jobs
already in state and sends no email.

**Environment variables:**

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_SEND_MODE` | `pending` | `pending` (MCP/Claude Code) or `api` (OAuth2 cron) |
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token location (api mode only) |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets (api mode only) |

---

## File structure

```
claude-code-routine/
  companies.xlsx              <- you place this here
  load_companies.py           <- reads the spreadsheet
  resolve_careers.py          <- discovers career pages and ATS type
  fetch_jobs.py               <- fetches listings from each ATS
  match.py                    <- PM/PO title allowlist/denylist matcher
  notify.py                   <- state diff and email composition
  gmail_send.py               <- email send helper (MCP pending or OAuth2 API)
  setup_gmail_auth.py         <- one-time OAuth2 setup (api mode only)
  run.py                      <- main orchestrator (--dry-run flag here)
  requirements.txt            <- pinned dependencies
  MATCHING.md                 <- human-readable matching rules
  cache/
    careers_map.json          <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json            <- previously notified job IDs
    pending_email.json        <- staged email waiting for MCP send (auto-deleted)
  logs/
    run_<timestamp>.log       <- one log file per run
```

---

## Tuning the matcher

Edit `match.py` -- patterns are in two clearly commented blocks at the top.
See `MATCHING.md` for the full current rule set.

Test changes without sending email or changing state:

```bash
python match.py "Head of Product DACH" "Product Marketing Manager"
python run.py --dry-run
```

---

## Coverage gaps

Companies whose career page could not be resolved appear in:
- The run log as `WARNING Unresolved: <name>`
- The digest email footer under "Nicht prüfbar diesen Run"
- `cache/careers_map.json` with `"status": "unresolved"`

To force re-resolution of a specific company, delete its entry from
`cache/careers_map.json` and re-run.
