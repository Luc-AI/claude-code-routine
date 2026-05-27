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
   Lever, Personio, SmartRecruiters, Ashby, Teamtailor, Recruitee, Join) or
   falls back to HTML scraping.
4. Filters listings through an allowlist/denylist matcher (see MATCHING.md).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Sends a single digest email if new roles are found (see Gmail setup below).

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

### 3. Gmail setup (choose one path)

#### Path A -- Google Gmail API (recommended for cron / unattended use)

This path sends email directly. Requires a one-time OAuth2 setup.

**a) Create Google Cloud credentials:**

1. Go to https://console.cloud.google.com/ and create (or select) a project.
2. Enable the **Gmail API** for the project.
3. Go to "Credentials" -> "Create credentials" -> "OAuth 2.0 Client IDs".
4. Choose application type: **Desktop app**.
5. Download the JSON and save it to `~/.config/gm_credentials.json`.
   (Or set `GMAIL_CREDENTIALS_PATH` to a different path.)

**b) Run the auth flow once:**

```bash
python setup_gmail_auth.py
```

A browser window opens for Google sign-in. After approval a token is saved
to `~/.config/gm_token.json`. The cron job refreshes this token automatically.

#### Path B -- Gmail connector (Claude Code sessions)

When no Google API token is present, `gmail_send.py` writes the outgoing
email to `state/pending_email.json`. To dispatch it from a Claude Code
session, run the watcher and then ask Claude:

> "There is a staged email in state/pending_email.json -- please send it
> via the Gmail connector."

Claude will read the file and call the Gmail MCP tool to create a draft
(or send directly when a send tool becomes available).

You can also force this path at any time:

```bash
GMAIL_SEND_MODE=pending_file python run.py
```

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

## Scheduling (cron)

Add the following line to your crontab (`crontab -e`):

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

This runs the watcher every day at 07:00 Swiss time.

**Idempotency:** Running the script twice in one day is safe. The second run
finds all jobs already in state and sends no email.

**Environment variables:**

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token location |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets |
| `GMAIL_SEND_MODE` | auto | `google_api` or `pending_file` |
| `PENDING_EMAIL_PATH` | `state/pending_email.json` | Staged email path |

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
  gmail_send.py           <- Gmail send helper (API or staged file)
  setup_gmail_auth.py     <- one-time OAuth setup (Path A only)
  run.py                  <- main orchestrator (--dry-run flag here)
  requirements.txt        <- pinned dependencies
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json        <- previously notified job IDs
    pending_email.json    <- staged outgoing email (Path B, not in git)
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
