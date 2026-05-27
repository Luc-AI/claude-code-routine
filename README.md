# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and emails a digest
when new Product Manager / Product Owner roles appear. One email per batch
of new postings; no email when nothing is new.

---

## How it works

1. Reads company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing (`.ch` first,
   then `.io`, `.com`) and DuckDuckGo search as fallback.
   Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs (Workday, Greenhouse,
   Lever, Personio, SmartRecruiters, Ashby, Teamtailor, Recruitee) or
   falls back to HTML scraping.
4. Filters listings through an allowlist/denylist matcher (see MATCHING.md).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Sends a single digest email via Gmail if new roles are found.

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

### 3. Configure Gmail sending

Two modes are available. Set `GMAIL_SEND_METHOD` in your environment or
crontab to choose.

---

#### Mode A: Gmail API with OAuth (default, `GMAIL_SEND_METHOD=oauth`)

Fully automated -- the cron job sends email without human intervention.
Requires a one-time credential setup.

**a) Create Google Cloud credentials:**

1. Go to https://console.cloud.google.com/ and create (or select) a project.
2. Enable the **Gmail API** for the project.
3. Go to "Credentials" > "Create credentials" > "OAuth 2.0 Client IDs".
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

#### Mode B: Gmail MCP connector (`GMAIL_SEND_METHOD=draft`)

If you are running inside a **Claude Code web environment** where the Gmail
connector is already authenticated, you can skip the OAuth credential setup.

```bash
export GMAIL_SEND_METHOD=draft
python run.py
```

The routine invokes the `claude` CLI (which must be on PATH) to create a
**Gmail draft** using the MCP connector. The draft appears in your Gmail
Drafts folder ready to send.

Note: this mode creates a draft but does NOT auto-send. For a fully
automated daily digest, Mode A (OAuth) is recommended.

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

## Scheduling (cron)

Add the following line to your crontab (`crontab -e`).

**Mode A (OAuth, auto-sends):**

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

**Mode B (Gmail MCP draft, requires Claude CLI):**

```
0 7 * * * TZ=Europe/Zurich GMAIL_SEND_METHOD=draft /opt/node22/bin/node /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

This runs the watcher every day at 07:00 Swiss time.

**Idempotency:** Running the script twice in one day is safe. The second run
finds all jobs already in state and sends no email.

**Environment variables:**

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_SEND_METHOD` | `oauth` | `oauth` to auto-send via API; `draft` to create a draft via Claude MCP |
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token location (Mode A only) |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets (Mode A only) |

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
  gmail_send.py           <- Gmail send helper (OAuth or MCP draft)
  setup_gmail_auth.py     <- one-time OAuth setup (Mode A only)
  run.py                  <- main orchestrator (--dry-run flag here)
  requirements.txt        <- pinned dependencies
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json        <- previously notified job IDs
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

## ATS coverage

The following ATS platforms are handled with their native JSON APIs:

| ATS | Most common among |
|---|---|
| Personio | Swiss SMEs and tech companies (most common in DACH) |
| Workday | Larger institutions and banks |
| Greenhouse | VC-backed fintechs and scale-ups |
| Lever / Ashby | Seed-to-Series-B startups |
| Teamtailor | Mid-size tech companies |
| Recruitee | Smaller companies |
| SmartRecruiters | Mid-to-large corporates |

HTML scraping is used as a last resort for companies not on a detected ATS.
JS-rendered career pages that cannot be scraped are flagged in the run log
and included in the "Nicht pruefbar" footer of the digest.

---

## Coverage gaps

Companies whose career page could not be resolved appear in:
- The run log as `WARNING Unresolved: <name>`
- The digest email footer under "Nicht pruefbar diesen Run"
- `cache/careers_map.json` with `"status": "unresolved"`

To force re-resolution of a specific company, delete its entry from
`cache/careers_map.json` and re-run.
