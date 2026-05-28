# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and emails a digest
when new Product Manager / Product Owner roles appear. One email per batch
of new postings; no email when nothing is new.

---

## How it works

1. Reads company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and DuckDuckGo
   search. Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs (Workday, Greenhouse,
   Lever, Personio, SmartRecruiters, Ashby, Teamtailor, Recruitee) or
   falls back to HTML scraping.
4. Filters listings through an allowlist/denylist matcher (see MATCHING.md).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Sends a single digest email if new roles are found (see Email section below).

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

### 3. Email delivery

Two modes are available. Choose one.

#### Mode A -- Gmail MCP connector (default, recommended for Claude Code)

No credential setup required. When `run.py` determines an email should be sent,
it writes the email content to `state/pending_email.json` and prints:

```
EMAIL_PENDING: state/pending_email.json
```

The Claude Code session that invoked the script sees this sentinel, reads
the file, and forwards the email via the connected Gmail account using the
Gmail MCP connector. This is the default mode.

#### Mode B -- Gmail OAuth2 (for standalone cron without Claude)

Set `GMAIL_USE_OAUTH=true` to send directly via the Gmail API.

**One-time credential setup:**

1. Go to https://console.cloud.google.com/ and enable the Gmail API.
2. Create an OAuth 2.0 Desktop client ID and download the JSON file to
   `~/.config/gm_credentials.json` (or set `GMAIL_CREDENTIALS_PATH`).
3. Run the auth flow once:
   ```bash
   python setup_gmail_auth.py
   ```
   A browser window opens for Google sign-in. The token is saved to
   `~/.config/gm_token.json`. The cron job refreshes it automatically.

### 4. First seeding run

On the very first run the state file does not exist. The routine seeds it
with all currently open PM/PO roles **without sending an email**. Only
subsequent runs trigger notifications for genuinely new postings.

```bash
python run.py
```

Expected summary ending: `Email: skipped (first run / seeding)`.

### 5. Dry-run mode

Use `--dry-run` to preview what would be emailed without sending anything
or modifying state. Useful while tuning the matcher:

```bash
python run.py --dry-run
```

---

## Scheduling (cron)

### Option A: via Claude Code (recommended)

Add the following to your crontab to invoke Claude Code daily:

```
0 7 * * * TZ=Europe/Zurich claude --print "Run the Swiss fintech PM/PO job watcher: cd /path/to/claude-code-routine && python run.py" >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

Claude runs the script and handles the Gmail MCP delivery automatically.

### Option B: standalone Python (requires OAuth2 setup from Mode B above)

```
0 7 * * * TZ=Europe/Zurich GMAIL_USE_OAUTH=true /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

**Idempotency:** Running the script twice in one day is safe. The second run
finds all jobs already in state and sends no email.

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
  gmail_send.py               <- email delivery (MCP or OAuth2)
  setup_gmail_auth.py         <- one-time OAuth2 setup (Mode B only)
  run.py                      <- main orchestrator (--dry-run flag here)
  requirements.txt            <- pinned dependencies
  MATCHING.md                 <- human-readable matching rules
  cache/
    careers_map.json          <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json            <- previously notified job IDs
    pending_email.json        <- email queued for Gmail MCP delivery (transient)
  logs/
    run_<timestamp>.log       <- one log file per run
```

---

## Tuning the matcher

Edit `match.py`. The patterns live in two clearly commented blocks at the top.
See `MATCHING.md` for the full current rule set.

Test changes without sending email:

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

## Expected ATS breakdown (Swiss fintechs)

| ATS | Why common |
|---|---|
| Personio | Dominant DACH-region choice for 30-200 person fintechs |
| Greenhouse | Standard for VC-backed startups; clean JSON API |
| Workday | Enterprise-tier and bank subsidiaries |
| Teamtailor | Growing DACH footprint since ~2022 |
| Lever, SmartRecruiters, Ashby, Recruitee | Less common but handled |
