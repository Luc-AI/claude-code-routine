# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and emails a digest
when new Product Manager / Product Owner roles appear. One email per batch
of new postings; no email when nothing is new.

---

## How it works

1. Reads company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and DuckDuckGo search.
   Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs (Greenhouse, Personio,
   Workday, Teamtailor, Lever, SmartRecruiters, Ashby, Recruitee) or falls
   back to HTML scraping for generic career pages.
4. Filters listings through an allowlist/denylist matcher (see `MATCHING.md`).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Writes `state/pending_email.json` with the digest content.
7. Claude reads the pending file and creates a Gmail draft via the authenticated
   Gmail connector. The draft lands in your inbox ready to send with one click.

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
**"All Companies"** and auto-detects the header row by looking for a cell
containing the text "Company".

Columns used: `Company`, `HQ / main location`, `What they do`.
Career page URLs are NOT required -- the routine discovers them automatically.

### 3. First seeding run

On the very first run the state file does not exist. The routine seeds it
with all currently open PM/PO roles **without queuing an email**. Only
subsequent runs trigger notifications for genuinely new postings.

```bash
python run.py
```

Expected output includes `Email status: skipped (first run / seeding)`.

### 4. Dry-run mode

Use `--dry-run` to preview what would be emailed without sending anything
or modifying state:

```bash
python run.py --dry-run
```

---

## Scheduling as a Claude Code Routine (recommended)

This script is designed to be run **by Claude** on a daily schedule. Claude
acts as the executor and uses its authenticated Gmail MCP connector to create
the digest as a Gmail draft.

**Workflow per run:**

1. Claude runs `python run.py`
2. If new PM/PO jobs are found, the script writes `state/pending_email.json`
   and prints `CLAUDE_ACTION_REQUIRED: create Gmail draft from state/pending_email.json`
3. Claude reads the pending email file and calls the Gmail connector to create
   a draft in your Gmail account
4. Claude removes `state/pending_email.json` after the draft is created
5. The draft appears in your Gmail inbox ready to review and send

**No Gmail credentials to manage** -- the authenticated MCP connector handles
everything.

### Crontab for the Claude Code Routine

Configure the session trigger in your Claude Code Web environment settings to
run daily at 07:00 Europe/Zurich. The Claude executor runs the full pipeline
each time it is invoked.

---

## Standalone cron mode (alternative, without Claude executor)

If you want to run this as a plain cron job that sends email directly (without
Claude executing it), use the `--send-oauth` flag. This requires one-time OAuth
setup.

### OAuth setup (one time)

**a) Create Google Cloud credentials:**

1. Go to https://console.cloud.google.com/ and create (or select) a project.
2. Enable the **Gmail API** for the project.
3. Go to "Credentials" -> "Create credentials" -> "OAuth 2.0 Client IDs".
4. Choose application type: **Desktop app**.
5. Download the JSON file and save it to `~/.config/gm_credentials.json`.

**b) Install the optional OAuth extras:**

```bash
pip install google-api-python-client google-auth google-auth-oauthlib
```

**c) Run the auth flow once:**

```bash
python setup_gmail_auth.py
```

A browser window opens for Google sign-in. After approval, a token is saved
to `~/.config/gm_token.json`. The cron job refreshes this token automatically.

### Crontab line (standalone mode)

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python /path/to/claude-code-routine/run.py --send-oauth >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

Runs every day at 07:00 Swiss time.

**Idempotency:** Running the script twice in one day is safe. The second run
finds all jobs already in state and sends no email.

**Environment variables (optional overrides for OAuth mode):**

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token location |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets |

---

## File structure

```
claude-code-routine/
  companies.xlsx          <- you place this here
  load_companies.py       <- reads the spreadsheet
  resolve_careers.py      <- discovers career pages and ATS type
  fetch_jobs.py           <- fetches listings from each ATS
  match.py                <- PM/PO title allowlist/denylist matcher
  notify.py               <- state diff, email composition, pending-file I/O
  gmail_send.py           <- Gmail API send helper (OAuth/standalone mode only)
  setup_gmail_auth.py     <- one-time OAuth setup (standalone mode only)
  run.py                  <- main orchestrator (--dry-run, --send-oauth flags)
  requirements.txt        <- pinned dependencies
  MATCHING.md             <- human-readable matching rules (auditable)
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json        <- previously notified job IDs
    pending_email.json    <- email waiting for Claude MCP draft creation
                             (cleared after draft is created)
  logs/
    run_<timestamp>.log   <- one log file per run
```

---

## ATS coverage

The resolver handles these platforms with clean JSON/API endpoints:

| ATS | Detection pattern | API endpoint |
|---|---|---|
| Greenhouse | `boards.greenhouse.io/<token>` | `boards-api.greenhouse.io/v1/boards/<token>/jobs` |
| Lever | `jobs.lever.co/<token>` | `api.lever.co/v0/postings/<token>?mode=json` |
| Personio | `<token>.jobs.personio.de` | `/search.json` or `/xml` feed |
| SmartRecruiters | `careers.smartrecruiters.com/<token>` | `api.smartrecruiters.com/v1/companies/<token>/postings` |
| Workday | `<tenant>.<dc>.myworkdayjobs.com` | POST to `wday/cxs/<tenant>/<site>/jobs` |
| Ashby | `jobs.ashbyhq.com/<token>` | `api.ashbyhq.com/posting-api/job-board/<token>` |
| Teamtailor | `<token>.teamtailor.com` | `<base>/jobs.json` |
| Recruitee | `<token>.recruitee.com` | `<base>/api/offers` |

For companies not on a known ATS, the resolver falls back to HTML scraping.
JS-rendered pages (empty body) are flagged in the log and the digest footer.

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
