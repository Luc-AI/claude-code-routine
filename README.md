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
   Lever, Personio, SmartRecruiters, Ashby, Teamtailor, Recruitee,
   SuccessFactors, Workable) or falls back to HTML scraping.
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

The routine sends email via the Gmail API using OAuth2. No SMTP and no
hardcoded credentials are used.

**a) Create Google Cloud credentials:**

1. Go to https://console.cloud.google.com/ and create (or select) a project.
2. Enable the **Gmail API** for the project.
3. Go to "Credentials" -> "Create credentials" -> "OAuth 2.0 Client IDs".
4. Choose application type: **Desktop app**.
5. Download the JSON file and save it to `~/.config/gm_credentials.json`.
   (Or set `GMAIL_CREDENTIALS_PATH` to a different path.)

**b) Run the auth flow once:**

```bash
python setup_gmail_auth.py
```

A browser window opens for Google sign-in. After approval, a token is saved
to `~/.config/gm_token.json`. The cron job refreshes this token automatically
on every subsequent run.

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

**Environment variables (optional overrides):**

| Variable | Default | Purpose |
|---|---|---|
| `GMAIL_TOKEN_PATH` | `~/.config/gm_token.json` | OAuth token location |
| `GMAIL_CREDENTIALS_PATH` | `~/.config/gm_credentials.json` | OAuth client secrets |

---

## Advanced flags

```
python run.py --dry-run                        # preview email, skip send + state write
python run.py --force-resolve                  # re-probe all career pages, bypass cache
python run.py --only-company "Neon"            # single-company test run (substring match)
python run.py --only-company "Neon" --dry-run  # combine flags freely
python run.py --companies /path/to/other.xlsx  # alternate company list
python run.py --state /path/to/other.json      # alternate state file
```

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
  gmail_send.py           <- Gmail API send helper
  setup_gmail_auth.py     <- one-time OAuth setup
  run.py                  <- main orchestrator (--dry-run, --force-resolve, --only-company)
  requirements.txt        <- pinned dependencies
  MATCHING.md             <- human-readable matching rules
  cache/
    careers_map.json      <- resolved career URLs (30-day cache)
  state/
    seen_jobs.json        <- previously notified job IDs
  logs/
    run_<timestamp>.log   <- one log file per run
    cron.log              <- cron stdout/stderr (created by cron redirect)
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

To force re-resolution of a specific company, either:
- Delete its entry from `cache/careers_map.json` and re-run, or
- Run: `python run.py --force-resolve --only-company "CompanyName"`

---

## Career page discovery

No career-page URLs are stored in `companies.xlsx`. The routine discovers
them automatically in this order:

1. **Cache** (fresh entries, TTL 30 days)
2. **Domain probing** -- constructs URLs like `company.ch/careers`,
   `company.com/jobs`, etc. and checks via HTTP HEAD
3. **Web search** (DuckDuckGo) -- falls back to a `"<company> careers Switzerland"`
   query if domain probing fails
4. **ATS detection** -- identifies the ATS from the URL or page source
   (Greenhouse, Lever, Workday, Personio, SmartRecruiters, Ashby,
   Teamtailor, Recruitee, SuccessFactors, Workable, and more)
5. **Generic HTML scrape** -- for companies not on a known ATS;
   JS-rendered pages are flagged in the log rather than silently ignored
