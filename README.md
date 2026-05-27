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
4. Filters listings through an allowlist/denylist matcher (see `MATCHING.md`).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Sends a single digest email via the Gmail connector if new roles are found.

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

The routine supports two sending modes. Choose whichever fits your setup.

#### Mode A -- Gmail MCP connector (Claude Code environment, no credentials needed)

This is the default when no OAuth token file is present.
When `run.py` finishes with new matches, it writes the email payload to
`state/pending_email.json`. If you run the watcher as a Claude Code routine
(see Scheduling below), Claude reads that file and sends via the authenticated
Gmail MCP connector automatically -- no credentials stored anywhere.

Set explicitly:
```bash
export GMAIL_SEND_MODE=mcp
```

#### Mode B -- Gmail REST API with OAuth2 (standalone cron without Claude Code)

Use this if you run `python run.py` directly from a cron job without Claude Code.

**a) Create Google Cloud credentials:**

1. Go to https://console.cloud.google.com/ and create (or select) a project.
2. Enable the **Gmail API** for the project.
3. Go to "Credentials" -> "Create credentials" -> "OAuth 2.0 Client IDs".
4. Choose application type: **Desktop app**.
5. Download the JSON file and save it to `~/.config/gm_credentials.json`.
   (Override with the `GMAIL_CREDENTIALS_PATH` environment variable if needed.)

**b) Run the one-time auth flow:**

```bash
python setup_gmail_auth.py
```

A browser window opens for Google sign-in. After approval, a token is saved
to `~/.config/gm_token.json`. The cron job refreshes this token automatically.

The mode auto-selects to `api` when `~/.config/gm_token.json` (or
`GMAIL_TOKEN_PATH`) exists. Force it explicitly with:
```bash
export GMAIL_SEND_MODE=api
```

### 4. First seeding run

On the very first run the state file does not exist. The routine seeds it
with all currently open PM/PO roles **without sending an email**. Only
subsequent runs trigger notifications for genuinely new postings.

```bash
python run.py
```

Expected output: `Email sent: skipped (first run)`.

### 5. Dry-run mode

Use `--dry-run` to preview what would be emailed without sending anything
or modifying state. Useful for tuning the matcher:

```bash
python run.py --dry-run
```

---

## Scheduling

### Option A: as a Claude Code routine (recommended -- uses Gmail connector)

Add to your crontab (or Claude Code schedule config):

```
0 7 * * * TZ=Europe/Zurich claude --print "cd /path/to/claude-code-routine && python run.py" >> logs/cron.log 2>&1
```

After `run.py` exits, Claude reads `state/pending_email.json` (if present)
and sends via the Gmail MCP connector, then deletes the file.

### Option B: standalone Python cron (requires OAuth token from setup step 3B)

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

**Idempotency:** Running the script twice in one day is safe. The second run
finds all jobs already in state and sends no email.

**Environment variables (optional overrides):**

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_SEND_MODE` | auto-detected | `mcp` or `api` |
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token location (api mode) |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets (api mode) |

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
  gmail_send.py           <- Gmail send helper (MCP or OAuth modes)
  setup_gmail_auth.py     <- one-time OAuth setup (Mode B only)
  run.py                  <- main orchestrator (--dry-run flag here)
  requirements.txt        <- pinned dependencies
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json        <- previously notified job IDs
    pending_email.json    <- email staged for MCP connector (transient)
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

## ATS coverage

| ATS | Detection method | Endpoint used |
|---|---|---|
| Greenhouse | URL pattern `boards.greenhouse.io/<token>` | `boards-api.greenhouse.io/v1/boards/<token>/jobs` |
| Lever | URL pattern `jobs.lever.co/<token>` | `api.lever.co/v0/postings/<token>?mode=json` |
| Personio | Subdomain `<token>.jobs.personio.de/com` | `/search.json` then `/xml` fallback |
| SmartRecruiters | URL pattern `careers.smartrecruiters.com/<token>` | `api.smartrecruiters.com/v1/companies/<token>/postings` (paginated) |
| Workday | URL pattern `<t>.<dc>.myworkdayjobs.com` | POST to `/wday/cxs/<t>/<site>/jobs` (paginated) |
| Ashby | URL pattern `jobs.ashbyhq.com/<token>` | `api.ashbyhq.com/posting-api/job-board/<token>` |
| Teamtailor | Subdomain `<token>.teamtailor.com` | JSON-LD on `/jobs` page, HTML fallback |
| Recruitee | Subdomain or `app.recruitee.com/o/<token>` | `<base>/api/offers` |
| Generic HTML | Fallback for unknown ATS | HTML scraping of career page |
