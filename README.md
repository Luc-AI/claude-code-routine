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
6. Sends a digest email if new roles are found (see Send modes below).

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

### 3. Choose a send mode

There are two ways to send the digest email. Pick one.

---

#### Option A: Gmail MCP connector (recommended for Claude Code sessions)

If you run this routine through a Claude Code session that has the Gmail
MCP connector configured and authenticated, use `--output-email`:

```bash
python run.py --output-email state/pending_email.json
```

This writes `state/pending_email.json` with `to`, `subject`, and `body`
fields. In your Claude Code session, read the file and call
`mcp__Gmail__create_draft` with those fields. No credential files needed
since the MCP connector is already authenticated.

For a scheduled GitHub Actions run using the Claude API, the action can
invoke the Python script and then call the Gmail API via the authenticated
MCP server in the same session.

---

#### Option B: Direct Gmail API (for bare cron jobs)

For a traditional cron job running pure Python without Claude Code, the
routine sends email via the Gmail API using OAuth2.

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

A browser window opens for Google sign-in. After approval, a token is saved
to `~/.config/gm_token.json`. The cron job refreshes this token automatically.

---

### 4. First seeding run

On the very first run the state file does not exist. The routine seeds it
with all currently open PM/PO roles **without sending an email**. Only
subsequent runs trigger notifications for genuinely new postings.

```bash
python run.py
```

Expected output ending with `Email sent: skipped (first run)`.

### 5. Dry-run mode

Use `--dry-run` to preview what would be emailed without sending anything
or modifying state. Useful for tuning the matcher:

```bash
python run.py --dry-run
```

---

## Scheduling

### Option A: GitHub Actions (recommended)

Create `.github/workflows/job-watcher.yml`:

```yaml
name: Swiss Fintech Job Watcher
on:
  schedule:
    - cron: '0 6 * * *'   # 07:00 Europe/Zurich (UTC+1); adjust for DST
  workflow_dispatch:

jobs:
  watch:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: pip install -r requirements.txt
      - run: python run.py --output-email state/pending_email.json
      # Add a step here to send via Claude API + Gmail MCP connector
```

### Option B: Traditional cron (Option B send mode only)

Add the following line to your crontab (`crontab -e`):

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

This runs the watcher every day at 07:00 Swiss time.

**Idempotency:** Running the script twice in one day is safe. The second run
finds all jobs already in state and sends no email.

**Environment variables (optional overrides for Option B):**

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
  notify.py               <- state diff and email composition
  gmail_send.py           <- Gmail API send helper (Option B)
  setup_gmail_auth.py     <- one-time OAuth setup (Option B only)
  run.py                  <- main orchestrator (--dry-run, --output-email)
  requirements.txt        <- pinned dependencies
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json        <- previously notified job IDs
    pending_email.json    <- email payload written by --output-email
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

---

## ATS landscape (Swiss fintechs)

Based on the Swiss/DACH fintech ecosystem, the four ATS platforms most
commonly encountered are:

| ATS | Typical users | API endpoint |
|---|---|---|
| Personio | Swiss-founded SMBs (Neon, Yapeal, Relai...) | `{token}.jobs.personio.de/search.json` |
| Greenhouse | VC-backed scale-ups (Sygnum, SEBA Bank...) | `boards-api.greenhouse.io/v1/boards/{token}/jobs` |
| Workday | Enterprise / bank-backed (SIX, Temenos...) | POST `{tenant}.{dc}.myworkdayjobs.com/wday/cxs/...` |
| Lever | Mid-size tech-forward companies | `api.lever.co/v0/postings/{token}?mode=json` |

Ashby and Teamtailor are also handled for newer / Scandinavian-influenced
companies that have expanded to Switzerland.
