#!/usr/bin/env python3
"""
Swiss Fintech PM/PO Job Watcher -- main orchestrator.

Modes
-----
  python run.py               # normal run: compute + write pending_email.json
  python run.py --dry-run     # preview email, do NOT write state or pending file
  python run.py --send-oauth  # also send via Gmail OAuth after writing pending file
                              #   (for standalone cron without a Claude executor)
  python run.py --companies path/to/other.xlsx
  python run.py --state path/to/other_state.json

Claude Code Routine workflow
----------------------------
  1. This script runs the full pipeline and writes state/pending_email.json
     when there are new PM/PO jobs to report.
  2. After this script exits, Claude reads the pending email file and creates
     a Gmail draft via the authenticated Gmail MCP connector:
       state/pending_email.json -> mcp__Gmail__create_draft
  3. Claude clears the pending file once the draft is created.

Standalone cron workflow (no Claude executor)
---------------------------------------------
  Add --send-oauth to the run command. Requires prior OAuth setup via
  setup_gmail_auth.py and the google-api-python-client extras installed.
"""

import argparse
import logging
import os
import sys
from datetime import datetime


# ---------------------------------------------------------------------------
# Logging setup (must be first so all modules inherit the configuration)
# ---------------------------------------------------------------------------

def _setup_logging(log_dir: str = "logs") -> tuple[str, logging.Logger]:
    os.makedirs(log_dir, exist_ok=True)
    timestamp = datetime.utcnow().strftime("%Y-%m-%dT%H-%M-%S")
    log_path = os.path.join(log_dir, f"run_{timestamp}.log")

    fmt = logging.Formatter("%(asctime)s %(levelname)-8s %(name)s: %(message)s")

    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(fmt)

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    sh.setLevel(logging.INFO)

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    root.addHandler(fh)
    root.addHandler(sh)

    return log_path, logging.getLogger("run")


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Swiss Fintech PM/PO job watcher",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview email only; do not write state or pending_email.json",
    )
    parser.add_argument(
        "--send-oauth",
        action="store_true",
        help=(
            "Also send the email via Gmail OAuth (standalone cron mode). "
            "Requires setup_gmail_auth.py to have been run and google-api "
            "extras installed. Ignored with --dry-run."
        ),
    )
    parser.add_argument(
        "--companies",
        default="companies.xlsx",
        metavar="PATH",
        help="Path to the companies spreadsheet (default: companies.xlsx)",
    )
    parser.add_argument(
        "--state",
        default="state/seen_jobs.json",
        metavar="PATH",
        help="Path to the seen-jobs state file (default: state/seen_jobs.json)",
    )
    args = parser.parse_args()

    log_path, log = _setup_logging()

    if args.dry_run:
        log.info("*** DRY-RUN MODE: no email queued; state will not change ***")
    if args.send_oauth and not args.dry_run:
        log.info("OAuth send mode: will attempt to send via Gmail API after pipeline.")

    # ------------------------------------------------------------------
    # Step 1: Load companies
    # ------------------------------------------------------------------
    from load_companies import load_companies

    log.info(f"Loading companies from '{args.companies}'")
    companies = load_companies(args.companies)
    log.info(f"Loaded {len(companies)} companies")

    # ------------------------------------------------------------------
    # Step 2: Resolve career pages (with 30-day cache)
    # ------------------------------------------------------------------
    from resolve_careers import resolve_all

    log.info("Resolving career pages (cache TTL: 30 days)...")
    resolved_all = resolve_all(companies, log_ref=log)

    resolved_ok = [r for r in resolved_all if r.get("status") == "resolved"]
    unresolved = [r for r in resolved_all if r.get("status") != "resolved"]

    log.info(
        f"Resolution complete: {len(resolved_ok)} resolved, "
        f"{len(unresolved)} unresolved/errored"
    )
    for r in unresolved:
        notes = "; ".join(r.get("notes", []))
        log.warning(f"  Unresolved: {r['company']} ({r['status']}) -- {notes}")

    # ------------------------------------------------------------------
    # Step 3: Fetch job listings
    # ------------------------------------------------------------------
    from fetch_jobs import fetch_jobs_for_company

    log.info("Fetching job listings...")
    all_jobs: list[dict] = []
    fetch_errors: list[tuple[str, str]] = []

    for r in resolved_ok:
        try:
            jobs = fetch_jobs_for_company(r)
            all_jobs.extend(jobs)
            log.info(f"  {r['company']:35s} {len(jobs):4d} posting(s)")
        except Exception as e:
            fetch_errors.append((r["company"], str(e)))
            log.warning(f"  {r['company']:35s} FETCH ERROR: {e}")

    log.info(f"Total postings fetched: {len(all_jobs)}")
    if fetch_errors:
        log.warning(f"Fetch errors ({len(fetch_errors)}): {[c for c, _ in fetch_errors]}")

    # ------------------------------------------------------------------
    # Step 4: Match PM/PO roles
    # ------------------------------------------------------------------
    from match import filter_jobs

    matched_jobs = filter_jobs(all_jobs)
    log.info(f"PM/PO matches: {len(matched_jobs)}")
    for job in matched_jobs:
        log.info(
            f"  [{job.get('match_reason', '?')}] "
            f"{job['company']}: {job['title']} ({job.get('location', '-')})"
        )

    # ------------------------------------------------------------------
    # Step 5: Diff against state; prepare notification if new jobs found
    # ------------------------------------------------------------------
    from notify import (
        load_state,
        save_state,
        compute_new_jobs,
        update_state,
        prepare_digest,
        send_via_oauth,
        clear_pending_email,
    )

    is_first_run = not os.path.exists(args.state)
    state = load_state(args.state)

    new_jobs = compute_new_jobs(matched_jobs, state)

    unresolved_names = [r["company"] for r in unresolved]
    total_checked = len(resolved_ok)

    if is_first_run:
        log.info(
            "FIRST RUN DETECTED: seeding state with all current PM/PO matches. "
            "No email will be queued. Future runs will report only genuinely new postings."
        )
    elif not new_jobs:
        log.info("No new PM/PO jobs found since last run. No email needed.")

    emailed = False
    pending_written = False

    if new_jobs and not is_first_run:
        result = prepare_digest(
            new_jobs,
            unresolved_names,
            total_checked,
            dry_run=args.dry_run,
        )

        if result and not args.dry_run:
            subject, body = result
            pending_written = True
            log.info(
                f"Pending email written to state/pending_email.json "
                f"({len(new_jobs)} new job(s)). "
                "Claude will create a Gmail draft via MCP."
            )

            if args.send_oauth:
                try:
                    send_via_oauth(subject, body)
                    clear_pending_email()
                    emailed = True
                    log.info("Email sent via Gmail OAuth.")
                except Exception as e:
                    log.error(
                        f"OAuth send failed: {e}. "
                        "Pending email file retained for Claude MCP fallback."
                    )

        elif args.dry_run:
            log.info("[DRY-RUN] Email preview printed above; nothing written.")

    # ------------------------------------------------------------------
    # Update state (skipped on dry-run; first-run intentionally writes
    # state so the next real run has a baseline)
    # ------------------------------------------------------------------
    if not args.dry_run:
        updated = update_state(state, matched_jobs, new_jobs)
        save_state(args.state, updated)
        log.info(f"State updated: {len(updated)} job(s) tracked")
    else:
        log.info("[DRY-RUN] State not written.")

    # ------------------------------------------------------------------
    # Human-readable summary (stdout + log)
    # ------------------------------------------------------------------
    dry_label = " [DRY-RUN]" if args.dry_run else ""
    seed_label = " [SEEDING]" if is_first_run else ""

    if emailed:
        email_status = "sent via OAuth"
    elif args.dry_run:
        email_status = "skipped (dry-run)"
    elif is_first_run:
        email_status = "skipped (first run / seeding)"
    elif pending_written:
        email_status = "pending -- awaiting Claude MCP draft creation"
    else:
        email_status = "not needed (no new jobs)"

    summary = [
        "",
        "=" * 66,
        f"Run summary  {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}{dry_label}{seed_label}",
        f"  Companies loaded:      {len(companies)}",
        f"  Resolved:              {len(resolved_ok)}",
        f"  Unresolved:            {len(unresolved)}",
        f"  Fetch errors:          {len(fetch_errors)}",
        f"  Total postings:        {len(all_jobs)}",
        f"  PM/PO matches:         {len(matched_jobs)}",
        f"  New (not seen before): {len(new_jobs)}",
        f"  Email status:          {email_status}",
        f"  Log:                   {log_path}",
        "=" * 66,
    ]
    for line in summary:
        print(line)

    log.info("Run complete.")

    # Signal for the Claude Code Routine executor -- if a pending email was
    # written and not already sent via OAuth, Claude should now call:
    #   mcp__Gmail__create_draft with the contents of state/pending_email.json
    if pending_written and not emailed:
        print("")
        print("CLAUDE_ACTION_REQUIRED: create Gmail draft from state/pending_email.json")


if __name__ == "__main__":
    main()
