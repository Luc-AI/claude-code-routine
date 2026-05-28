# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and delivers a digest
when new Product Manager / Product Owner roles appear. One message per batch
of new postings; nothing sent when nothing is new.

---

## How it works

1. Reads company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and web search.
   Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs (Workday, Greenhouse,
   Lever, Personio, SmartRecruiters, Ashby, Teamtailor, Recruitee) or
   falls back to HTML scraping for custom career pages.
4. Filters listings through an allowlist/denylist matcher (see `MATCHING.md`).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Delivers a single digest when new roles are found.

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

### 3. Email delivery

Two modes are supported. The default requires no credentials.

#### Mode A: Gmail MCP connector (default, recommended for Claude Code sessions)

No setup needed. The Gmail MCP connector is already authenticated in your
Claude Code environment. When the routine finds new jobs it writes the digest
to `pending_email.json` and the Claude Code session agent calls
`mcp__Gmail__create_draft` to place it in your Gmail Drafts folder.

You review and send with one click, or set up a Gmail filter/send-all rule
if you want full automation.

This is the default when `GMAIL_SEND_MODE` is unset or set to `mcp`.

#### Mode B: Gmail OAuth API (standalone cron, sends directly to inbox)

Set `GMAIL_SEND_MODE=oauth` in your cron environment. Then do a one-time setup:

**a) Create Google Cloud credentials:**

1. Go to https://console.cloud.google.com/ and create (or select) a project.
2. Enable the **Gmail API** for the project.
3. Go to "Credentials" -> "Create credentials" -> "OAuth 2.0 Client IDs".
4. Application type: **Desktop app**.
5. Download the JSON file and save it to `~/.config/gm_credentials.json`.
   Override the path with the `GMAIL_CREDENTIALS_PATH` env var if needed.

**b) Run the auth flow once:**

```bash
python setup_gmail_auth.py
```

A browser window opens for Google sign-in. After approval, a token is saved
to `~/.config/gm_token.json`. The cron job refreshes this token automatically.
Override the path with `GMAIL_TOKEN_PATH`.

### 4. First seeding run

On the very first run the state file does not exist. The routine seeds it
with all currently open PM/PO roles **without sending anything**. Only
subsequent runs trigger notifications for genuinely new postings.

```bash
python run.py
```

Expected summary line: `Email sent: skipped (first run)`.

### 5. Dry-run mode

Preview what would be sent without writing state or queuing an email:

```bash
python run.py --dry-run
```

---

## Scheduling

### Option A: Claude Code scheduled session (MCP mode)

Configure a scheduled Claude Code session that runs daily and executes:

```
python run.py
```

The session agent reads the `GMAIL_DRAFT_PENDING` block in stdout and calls
`mcp__Gmail__create_draft` automatically. No credentials needed in the
execution environment.

### Option B: Standalone cron (OAuth mode)

Add the following line to your crontab (`crontab -e`):

```
0 7 * * * TZ=Europe/Zurich GMAIL_SEND_MODE=oauth /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

This runs the watcher every day at 07:00 Swiss time.

**Idempotency:** Running the script twice in one day is safe. The second run
finds all jobs already in state and sends nothing.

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
  gmail_send.py           <- email bridge (MCP pending file or OAuth)
  setup_gmail_auth.py     <- one-time OAuth setup (Mode B only)
  run.py                  <- main orchestrator (--dry-run flag here)
  requirements.txt        <- pinned dependencies
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json        <- previously notified job IDs
  pending_email.json      <- created when MCP draft is queued (auto-deleted after delivery)
  logs/
    run_<timestamp>.log   <- one log file per run
```

---

## Tuning the matcher

Edit `match.py` -- the patterns live in two clearly commented blocks at the
top of the file. See `MATCHING.md` for the full current rule set.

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
