# Swiss Fintech PM/PO Job Watcher

Monitors the career pages of Swiss fintech companies daily and emails a digest
whenever a new Product Manager / Product Owner role appears. One email per batch
of new postings; no email when nothing is new.

---

## How it works

1. Reads the company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and DuckDuckGo search.
   Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs (Workday, Greenhouse, Lever,
   Personio, SmartRecruiters, Ashby, Teamtailor, Recruitee) or falls back to HTML
   scraping for everything else.
4. Filters listings through an allowlist / denylist matcher (see `MATCHING.md`).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Sends a single digest email via the Gmail connector or Gmail OAuth2 (see below).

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
containing the text "Company". Relevant columns: `Company`, `HQ / main location`,
`What they do`. Career-page URLs are not required in the sheet; the routine
discovers them automatically.

### 3. Choose an email send mode

#### Mode A: Gmail connector (default, recommended for Claude Code environments)

The routine writes the email to `outbox/pending_email.json`. Claude Code reads
this file and creates a Gmail draft (or sends directly if a send tool is
available) using the already-authenticated Gmail connector.

No credentials or extra setup required if you are running inside Claude Code
on the web. The `GMAIL_SEND_MODE` variable defaults to `connector`.

**Cron integration** (two-command chain):

```bash
# In crontab:
0 7 * * * TZ=Europe/Zurich cd /path/to/claude-code-routine \
  && /path/to/.venv/bin/python run.py \
  && /opt/node22/bin/claude -p \
    "Check outbox/pending_email.json in /path/to/claude-code-routine. \
If it exists and has content, send it as an email via the Gmail connector to \
the address in the 'to' field, using the subject and body from the file. \
Then delete the file. If the file does not exist, do nothing." \
  >> logs/cron.log 2>&1
```

#### Mode B: Gmail OAuth2 (for fully headless cron jobs without Claude)

Use this when the cron environment does not have `claude` available or you prefer
a fully autonomous send.

**a) Create Google Cloud credentials (one time):**

1. Go to https://console.cloud.google.com/ and create or select a project.
2. Enable the **Gmail API**.
3. Go to "Credentials" -> "Create credentials" -> "OAuth 2.0 Client IDs".
4. Choose application type: **Desktop app**.
5. Download the JSON file and save it to `~/.config/gm_credentials.json`.
   (Or set the `GMAIL_CREDENTIALS_PATH` environment variable.)

**b) Run the auth flow once:**

```bash
python setup_gmail_auth.py
```

A browser window opens for Google sign-in. After approval, a token is saved to
`~/.config/gm_token.json`. The cron job refreshes the token automatically.

**c) Set the send mode and schedule:**

```bash
export GMAIL_SEND_MODE=oauth
```

Or pass it inline in the crontab:

```
0 7 * * * TZ=Europe/Zurich GMAIL_SEND_MODE=oauth /path/to/.venv/bin/python \
  /path/to/claude-code-routine/run.py >> /path/to/logs/cron.log 2>&1
```

---

## First seeding run

On the very first run, `state/seen_jobs.json` does not exist. The routine seeds
it with all currently open PM/PO roles **without sending an email**. Only
subsequent runs trigger notifications for genuinely new postings.

```bash
python run.py
```

Expected output ends with `Email status: skipped (first run - seeding state)`.

---

## Dry-run mode

Use `--dry-run` to preview what would be emailed without sending anything
or modifying state. Useful for tuning the matcher:

```bash
python run.py --dry-run
```

---

## Idempotency

Running the script twice in one day is safe. The second run finds all jobs
already in state and sends no email. The outbox file, if left behind by a
failed Claude send, is overwritten by the next real run (not accumulated).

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
  gmail_send.py           <- email dispatch (connector or OAuth2 mode)
  setup_gmail_auth.py     <- one-time OAuth2 setup (mode B only)
  run.py                  <- main orchestrator (--dry-run, --send-mode flags)
  requirements.txt        <- pinned dependencies
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  outbox/
    pending_email.json    <- pending email (connector mode, ephemeral)
  state/
    seen_jobs.json        <- previously notified job IDs
  logs/
    run_<timestamp>.log   <- one log file per run
```

---

## Tuning the matcher

Edit `match.py` -- the patterns are in two clearly-commented blocks at the top
of the file. See `MATCHING.md` for the full current rule set.

Test changes without sending email:

```bash
python match.py "Head of Product DACH" "Product Marketing Manager"
python run.py --dry-run
```

---

## Coverage gaps

Companies whose career page could not be resolved appear in:
- The run log: `WARNING Unresolved: <name>`
- The digest email footer under "Nicht pruefbar diesen Run"
- `cache/careers_map.json` with `"status": "unresolved"`

To force re-resolution of a specific company, delete its entry from
`cache/careers_map.json` and re-run.

---

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_SEND_MODE` | `connector` | `connector` or `oauth` (see above) |
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth2 token (mode B) |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth2 client secrets (mode B) |
