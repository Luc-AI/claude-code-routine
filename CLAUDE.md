# Swiss Fintech PM/PO Job Watcher

This repository is a **Claude Code Routine**: a scheduled Python pipeline that
discovers open Product Manager / Product Owner roles at Swiss fintech companies
and emails a digest to heer.luca@gmail.com whenever genuinely new postings appear.

---

## Running the routine

```bash
# Normal run (fetch, match, diff, email if new)
python run.py

# Preview mode -- no email sent, state unchanged
python run.py --dry-run

# Custom spreadsheet or state file path
python run.py --companies /path/to/companies.xlsx --state /path/to/seen.json
```

Expected stdout at end of run:

```
==============================================================
Run summary  2026-01-15 07:00 UTC
  Companies loaded:      120
  Resolved:              108
  Unresolved:            12
  Fetch errors:          2
  Total postings:        843
  PM/PO matches:         11
  New (not seen before): 3
  Email sent:            yes
==============================================================
```

---

## First-time setup checklist

1. `companies.xlsx` placed in repo root (sheet: "All Companies")
2. Gmail OAuth token present at `~/.config/gm_token.json`
   - Run `python setup_gmail_auth.py` once if the token does not exist
3. First seeding run:
   ```bash
   python run.py    # seeds state, sends NO email
   ```
4. Cron configured (see README.md)

---

## Key files

| File | Purpose |
|---|---|
| `load_companies.py` | Reads the xlsx and returns company dicts |
| `resolve_careers.py` | Discovers career page URLs; caches 30 days in `cache/careers_map.json` |
| `fetch_jobs.py` | Fetches listings from each ATS (Greenhouse, Lever, Personio, Workday, Ashby, Teamtailor, Recruitee, generic HTML) |
| `match.py` | PM/PO allowlist/denylist matcher; see MATCHING.md for the rule table |
| `notify.py` | State diff, email composition, send via Gmail API |
| `gmail_send.py` | Gmail OAuth2 send helper |
| `run.py` | Orchestrator: loads -> resolves -> fetches -> matches -> notifies |

---

## Tuning the matcher

Edit the `DENYLIST_PATTERNS` and `ALLOWLIST_PATTERNS` blocks at the top of
`match.py`. Test interactively:

```bash
python match.py "Head of Product DACH" "Product Marketing Manager" "Produktmanager"
```

Run `--dry-run` to see the full pipeline output without any side effects.

---

## Re-running coverage gaps

Companies whose career page could not be resolved:
- Appear in run logs as `WARNING Unresolved: <name>`
- Show in the email digest footer
- Are stored as `"status": "unresolved"` in `cache/careers_map.json`

To force re-resolution of a specific company, delete its entry from
`cache/careers_map.json` and re-run.

---

## State management

`state/seen_jobs.json` maps job IDs to metadata. Entries not confirmed open
for 60 days are pruned automatically so re-posted roles can re-alert.

To reset and re-alert on all currently open roles: delete `state/seen_jobs.json`
and run `python run.py` (which will seed the state again without emailing).
