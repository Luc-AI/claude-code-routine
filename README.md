# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and emails a digest
when new Product Manager / Product Owner roles appear. One notification per
batch of new postings; silent when nothing is new.

---

## How it works

1. Reads the company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing then web search.
   Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings using ATS-specific JSON APIs: Greenhouse, Lever,
   Personio, SmartRecruiters, Workday, Ashby, Teamtailor, Recruitee -- or
   falls back to HTML scraping for unknown platforms.
4. Filters listings through an allowlist/denylist matcher (see `MATCHING.md`).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Sends a single digest notification when new roles are found.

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

### 3. Choose a notification method

There are two ways to receive the digest. Pick one.

---

#### Option A -- Claude Code + Gmail connector (recommended, no credentials needed)

The routine writes the pending email to `state/pending_notification.json`.
Claude reads that file and creates a Gmail draft via the built-in Gmail MCP
connector, which is already authenticated in the Claude Code environment.

**Run via Claude Code (interactive or GitHub Actions):**

```bash
# Claude will follow CLAUDE.md automatically:
# 1. python run.py
# 2. read state/pending_notification.json
# 3. call mcp__Gmail__create_draft
# 4. clean up the pending file
```

See `CLAUDE.md` for the full orchestration instructions and a ready-to-use
GitHub Actions workflow for scheduling.

---

#### Option B -- Standalone cron with Gmail OAuth (actually sends the email)

If you want a traditional cron job that sends email directly (not just
drafts), set up Gmail OAuth once and set an environment variable.

**One-time setup:**

1. Go to https://console.cloud.google.com/ and create (or select) a project.
2. Enable the **Gmail API**.
3. Create an OAuth 2.0 credential (Desktop app) and download the JSON file.
4. Save it to `~/.config/gm_credentials.json`
   (or point `GMAIL_CREDENTIALS_PATH` to another path).
5. Run the auth flow once:
   ```bash
   python setup_gmail_auth.py
   ```
   A browser window opens for sign-in. The token is saved to
   `~/.config/gm_token.json` and auto-refreshes on each run.

**Cron job (07:00 Europe/Zurich daily):**

```
0 7 * * * TZ=Europe/Zurich GMAIL_STANDALONE=1 /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

The run is idempotent: running twice in a day will not double-notify because
the second run finds all jobs already in state.

---

### 4. First seeding run

On the very first run the state file does not exist. The routine seeds it
with all currently open PM/PO roles **without sending a notification**.
Only subsequent runs trigger notifications for genuinely new postings.

```bash
python run.py
```

Expected output ending with `Email status: skipped (first run / seeding)`.

### 5. Dry-run mode

Use `--dry-run` to preview what would be sent without touching state:

```bash
python run.py --dry-run
```

---

## Email digest format

```
Subject: Neue PM/PO-Stellen: 3 neue Treffer (27.05.2026)

3 neue passende Stellen gefunden (Stand: 27.05.2026)

-- Neon --
  * Product Manager Payments | Zurich, Switzerland
    https://jobs.lever.co/neon/abc123

-- SIX Group --
  * Senior Product Manager (m/w/d) | Zurich
    https://careers.six-group.com/jobs/def456

Geprueft: 84 Firma(en)  |  Nicht erreichbar: 3 (siehe unten)

Nicht pruefbar diesen Run:
  - SomeCompany AG
  - AnotherFintech GmbH
```

---

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_STANDALONE` | (unset) | Set to `1` to use OAuth send instead of MCP draft |
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token location |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets |
| `PENDING_NOTIFICATION_PATH` | `state/pending_notification.json` | Where the MCP-mode pending email is written |

---

## File structure

```
claude-code-routine/
  companies.xlsx               <- you place this here (not committed)
  CLAUDE.md                    <- orchestration instructions for Claude Code
  load_companies.py            <- reads the spreadsheet
  resolve_careers.py           <- discovers career pages and ATS type
  fetch_jobs.py                <- fetches listings from each ATS
  match.py                     <- PM/PO title allowlist/denylist matcher
  notify.py                    <- state diff and email composition
  gmail_send.py                <- write-pending (MCP) or send (OAuth)
  setup_gmail_auth.py          <- one-time OAuth setup (Option B only)
  run.py                       <- main orchestrator (--dry-run flag here)
  requirements.txt             <- dependencies
  MATCHING.md                  <- human-readable matching rules
  cache/
    careers_map.json           <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json             <- previously notified job IDs
    pending_notification.json  <- transient: email waiting to be created as draft
  logs/
    run_<timestamp>.log        <- one log file per run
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

## Tuning the matcher

Edit `match.py` -- the patterns live in two clearly commented blocks at the
top. See `MATCHING.md` for the full current rule set.

Test without touching state or email:
```bash
python match.py "Head of Product DACH" "Product Marketing Manager"
python run.py --dry-run
```
