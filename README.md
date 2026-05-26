# Swiss Fintech PM/PO Job Watcher

Monitors career pages of Swiss fintech companies daily and sends a digest
when new Product Manager / Product Owner roles appear. One notification per
batch of new postings; silent when nothing is new.

---

## How it works

1. Reads company list from `companies.xlsx` (sheet: "All Companies").
2. Discovers each company's careers page via domain probing and DuckDuckGo
   search. Results are cached for 30 days in `cache/careers_map.json`.
3. Fetches job listings via ATS-specific JSON APIs (Workday, Greenhouse,
   Lever, Personio, SmartRecruiters, Ashby, Teamtailor, Recruitee) or
   falls back to HTML scraping.
4. Filters listings through an allowlist/denylist matcher (see `MATCHING.md`).
5. Diffs against `state/seen_jobs.json` to find genuinely new postings.
6. Writes `state/pending_email.json` when new roles are found.
7. The orchestrating Claude Code session reads the pending email and delivers
   it as a Gmail draft via the Gmail connector (`mcp__Gmail__create_draft`).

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

### 3. First seeding run (no email sent)

On the very first run the state file does not exist. The routine seeds it
with all currently open PM/PO roles **without sending a notification**. Only
subsequent runs report genuinely new postings.

```bash
python run.py
```

Expected output ending with `Email: skipped (first run)`.

### 4. Dry-run mode

Use `--dry-run` to preview what would be emailed without sending anything
or modifying state. Useful for tuning the matcher:

```bash
python run.py --dry-run
```

---

## Scheduling (GitHub Actions + Claude Code)

The watcher runs as a **scheduled GitHub Actions workflow** that invokes
Claude Code. Claude executes the Python pipeline and delivers the draft via
the Gmail connector already authenticated in the environment.

### Gmail connector setup

The workflow uses `mcp__Gmail__create_draft` (the Gmail MCP connector). To
enable it, the Claude Code action must have the Gmail integration configured.
Follow the Claude Code on the web documentation at
`https://code.claude.com/docs/en/claude-code-on-the-web` to add the Gmail
connector to the project environment.

No OAuth credentials or SMTP configuration needed -- the connector handles
authentication.

### GitHub Actions secrets required

| Secret | Value |
|---|---|
| `ANTHROPIC_API_KEY` | Your Anthropic API key |

The built-in `GITHUB_TOKEN` is used automatically for pushing state updates.

### Workflow file

`.github/workflows/job_watcher.yml` runs daily at 07:00 Europe/Zurich.
To change the schedule, edit the `cron` line (UTC times):

```yaml
# 07:00 CET (UTC+1, winter):
- cron: '0 6 * * *'
# 07:00 CEST (UTC+2, summer):
- cron: '0 5 * * *'
```

Manual trigger: use the "Run workflow" button in the GitHub Actions tab.

### Idempotency

Running twice in one day is safe. The second run finds all jobs already in
state and writes no pending email, so no duplicate notification is created.

---

## Traditional cron (alternative, no Claude Code required)

If you prefer a plain Python cron without the GitHub Actions + Claude Code
setup, you can modify `notify.py` to call the Gmail API directly. This
requires OAuth credentials (see Google Cloud Console) and a token file. The
legacy `setup_gmail_auth.py` pattern handles that flow.

Example crontab line for the Python-only approach:

```
0 7 * * * TZ=Europe/Zurich /path/to/.venv/bin/python /path/to/claude-code-routine/run.py >> /path/to/claude-code-routine/logs/cron.log 2>&1
```

In that mode `state/pending_email.json` accumulates but nothing reads it;
you would need to wire up the Gmail API send step yourself.

---

## File structure

```
claude-code-routine/
  companies.xlsx              <- place here (not committed)
  load_companies.py           <- reads the spreadsheet
  resolve_careers.py          <- discovers career pages and ATS type
  fetch_jobs.py               <- fetches listings from each ATS
  match.py                    <- PM/PO title allowlist/denylist matcher
  notify.py                   <- state diff and email composition
  gmail_send.py               <- intentionally stubbed (MCP handles sending)
  run.py                      <- main orchestrator (--dry-run flag here)
  requirements.txt            <- pinned dependencies
  MATCHING.md                 <- human-readable matching rules
  .github/
    workflows/
      job_watcher.yml         <- scheduled GitHub Actions workflow
  cache/
    careers_map.json          <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json            <- previously notified job IDs
    pending_email.json        <- transient: email to deliver (auto-deleted after send)
  logs/
    run_<timestamp>.log       <- one log file per run
```

---

## Tuning the matcher

Edit `match.py` -- the patterns are in two clearly commented blocks at the
top of the file. See `MATCHING.md` for the full current rule set.

Test changes without sending:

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

## Expected ATS distribution for Swiss fintechs

Based on the company list, the most commonly encountered platforms are:

| ATS | Typical users |
|---|---|
| Personio | Small to mid-size DACH fintechs |
| Greenhouse | Series A/B funded fintechs |
| Workday | Larger players (banks, insurers, neobanks at scale) |
| Lever / Ashby | Growth-stage tech-first fintechs |
| Teamtailor | Swiss/Nordic SMEs |
