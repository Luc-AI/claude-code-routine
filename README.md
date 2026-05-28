# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and emails a digest
when new Product Manager / Product Owner roles appear. One email per batch
of new postings; no email when nothing is new.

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
6. Sends a single digest email if new roles are found (see "Email sending" below).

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

### 3. Email sending

Two modes are supported. Use whichever fits your setup.

#### Mode A -- Claude Code Routine (recommended, no credential setup)

Run the watcher as a Claude Code agent. The agent calls `python run.py`,
which writes the digest to `state/pending_email.json` when new jobs are
found. Claude then sends it via the Gmail MCP connector already authenticated
in your Claude Code environment using `mcp__Gmail__create_draft`.

Schedule example using GitHub Actions:

```yaml
# .github/workflows/job-watcher.yml
on:
  schedule:
    - cron: "0 6 * * *"   # 06:00 UTC = 07:00 or 08:00 Zurich depending on DST
jobs:
  watch:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run job watcher via Claude Code
        run: claude-code run "Check for new PM/PO jobs using run.py and send digest"
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```

#### Mode B -- Standalone cron job (requires one-time OAuth setup)

If you want the Python script to send email directly without Claude in the loop:

**a) Create Google Cloud credentials:**

1. Go to https://console.cloud.google.com/ and create or select a project.
2. Enable the **Gmail API**.
3. Go to "Credentials" -> "Create credentials" -> "OAuth 2.0 Client IDs".
4. Choose application type: **Desktop app**.
5. Download the JSON file and save it to `~/.config/gm_credentials.json`.

**b) Run the auth flow once:**

```bash
python setup_gmail_auth.py
```

A browser window opens for Google sign-in. After approval, a token is saved
to `~/.config/gm_token.json`. The cron job refreshes this token automatically.

**c) Add the crontab line:**

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

This runs the watcher every day at 07:00 Swiss time (Europe/Zurich).

**Idempotency:** Running the script twice in one day is safe. The second run
finds all jobs already in state and sends no email.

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

## File structure

```
claude-code-routine/
  companies.xlsx            <- you place this here
  load_companies.py         <- reads the spreadsheet
  resolve_careers.py        <- discovers career pages and ATS type
  fetch_jobs.py             <- fetches listings from each ATS
  match.py                  <- PM/PO title allowlist/denylist matcher
  notify.py                 <- state diff and email composition
  gmail_send.py             <- send helper (google-api or pending-file)
  setup_gmail_auth.py       <- one-time OAuth setup (Mode B only)
  run.py                    <- main orchestrator (--dry-run flag here)
  requirements.txt          <- pinned dependencies
  MATCHING.md               <- human-readable matching rules
  cache/
    careers_map.json        <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json          <- previously notified job IDs
    pending_email.json      <- email waiting for MCP send (cleared after send)
  logs/
    run_<timestamp>.log     <- one log file per run
```

---

## Environment variables (optional overrides)

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token (Mode B) |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets (Mode B) |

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

## ATS platforms covered

| ATS | Detection method | API used |
|---|---|---|
| Greenhouse | URL pattern `boards.greenhouse.io/<token>` | `boards-api.greenhouse.io/v1/boards/<token>/jobs` |
| Lever | URL pattern `jobs.lever.co/<token>` | `api.lever.co/v0/postings/<token>?mode=json` |
| Personio | Subdomain `<token>.jobs.personio.de` | `/search.json` or `/xml` feed |
| SmartRecruiters | URL pattern `careers.smartrecruiters.com/<token>` | `api.smartrecruiters.com/v1/companies/<token>/postings` |
| Workday | `<tenant>.<dc>.myworkdayjobs.com/<site>` | POST to `wday/cxs/<tenant>/<site>/jobs` |
| Ashby | URL pattern `jobs.ashbyhq.com/<token>` | `api.ashbyhq.com/posting-api/job-board/<token>` |
| Teamtailor | Subdomain `<token>.teamtailor.com` | `<base>/jobs.json` |
| Recruitee | Subdomain `<token>.recruitee.com` | `<base>/api/offers` |
| Generic HTML | Fallback when no ATS detected | BeautifulSoup scrape |
