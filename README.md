# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and emails a digest
when new Product Manager / Product Owner roles appear. One email per batch
of new postings; no email when nothing is new.

---

## How it works

1. Reads company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and web search.
   Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs (Greenhouse, Lever,
   Personio, SmartRecruiters, Workday, Ashby, Teamtailor, Recruitee, Join)
   or falls back to HTML scraping.
4. Filters listings through an allowlist/denylist matcher (see MATCHING.md).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Sends a single digest email via the Gmail API if new roles are found.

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

### 3. Authenticate Gmail (one-time setup)

The routine sends email via the Gmail API using OAuth2.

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

**Alternatively -- Gmail MCP connector (Claude Code sessions only):**

If you are running this inside a Claude Code session with the Gmail connector
already authenticated, set `GMAIL_DRAFT_ONLY=1` to skip the API send and
instead write the email to `state/pending_email.json`. Then run:

```bash
python send_pending_via_mcp.py
```

That script prints the email content and instructions for asking Claude Code
to dispatch it via the Gmail MCP connector (`mcp__Gmail__create_draft`).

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

This runs the watcher every day at 07:00 Swiss time (Europe/Zurich).

**Idempotency:** Running the script twice in one day is safe. The second run
finds all jobs already in state and sends no email.

**Environment variables:**

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token location |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets |
| `GMAIL_DRAFT_ONLY` | (unset) | Set to `1` to skip API send, write pending file |

---

## File structure

```
claude-code-routine/
  companies.xlsx              <- you place this here (gitignored)
  load_companies.py           <- reads the spreadsheet
  resolve_careers.py          <- discovers career pages and ATS type
  fetch_jobs.py               <- fetches listings from each ATS
  match.py                    <- PM/PO title allowlist/denylist matcher
  notify.py                   <- state diff and email composition
  gmail_send.py               <- Gmail API send helper
  setup_gmail_auth.py         <- one-time OAuth setup
  send_pending_via_mcp.py     <- helper for MCP-based dispatch in Claude Code
  generate_matching_md.py     <- regenerates MATCHING.md from match.py patterns
  run.py                      <- main orchestrator (--dry-run flag here)
  requirements.txt            <- pinned dependencies
  MATCHING.md                 <- auto-generated matching rules documentation
  cache/
    careers_map.json          <- resolved career URLs (30-day cache, gitignored)
  state/
    seen_jobs.json            <- previously notified job IDs (gitignored)
    pending_email.json        <- written when GMAIL_DRAFT_ONLY=1 (gitignored)
  logs/
    run_<timestamp>.log       <- one log file per run (gitignored)
```

---

## Tuning the matcher

Edit `match.py` -- the patterns are in two clearly commented blocks at the
top of the file. After changing patterns, regenerate the docs:

```bash
python generate_matching_md.py
```

Test your changes without sending email:

```bash
python match.py "Head of Product DACH" "Product Marketing Manager"
python run.py --dry-run
```

See `MATCHING.md` for the full current rule set.

---

## Coverage gaps

Companies whose career page could not be resolved appear in:

- The run log as `WARNING Unresolved: <name>`
- The digest email footer under "Nicht pruefbar diesen Run"
- `cache/careers_map.json` with `"status": "unresolved"`

To force re-resolution of a specific company, delete its entry from
`cache/careers_map.json` and re-run.

Companies with JS-rendered career pages (no ATS, headless browser needed)
are flagged as `"status": "js_rendered"` and appear in the unresolved list.
