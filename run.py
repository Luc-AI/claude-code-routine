#!/usr/bin/env python3
"""
Swiss Fintech PM/PO Job Watcher - main orchestrator.

Usage:
  python run.py               # normal run
  python run.py --dry-run     # everything except email send and state write
  python run.py --companies path/to/other.xlsx
  python run.py --state path/to/other_state.json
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
        description="Swiss Fintech PM/PO job watcher"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be emailed; do not send or update state",
    )
    parser.add_argument(
        "--send-mode",
        choices=["api", "outbox"],
        default="api",
        metavar="MODE",
        help=(
            "api: send via Gmail OAuth (traditional cron); "
            "outbox: write to outbox/pending_email.json for Claude to send via Gmail MCP "
            "(default: api)"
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
    parser.add_argument(
        "--outbox",
        default="outbox/pending_email.json",
        metavar="PATH",
        help="Path for outbox file when --send-mode outbox (default: outbox/pending_email.json)",
    )
    args = parser.parse_args()

    log_path, log = _setup_logging()

    if args.dry_run:
        log.info("*** DRY-RUN MODE: no email will be sent; state will not change ***")
    elif args.send_mode == "outbox":
        log.info(f"Send mode: outbox -> {args.outbox} (Claude will create Gmail draft)")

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

    log.info("Resolving career pages (using cache where available)...")
    resolved_all = resolve_all(companies, log_ref=log)

    resolved_ok = [r for r in resolved_all if r.get("status") == "resolved"]
    unresolved = [r for r in resolved_all if r.get("status") != "resolved"]

    log.info(
        f"Resolution complete: {len(resolved_ok)} resolved, "
        f"{len(unresolved)} unresolved/errored"
    )
    if unresolved:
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
    # Step 5: Diff against state; notify if new jobs found
    # ------------------------------------------------------------------
    from notify import (
        load_state,
        save_state,
        compute_new_jobs,
        update_state,
        send_digest,
        preview_digest,
        save_to_outbox,
    )

    is_first_run = not os.path.exists(args.state)
    state = load_state(args.state)

    new_jobs = compute_new_jobs(matched_jobs, state)

    unresolved_names = [r["company"] for r in unresolved]
    total_checked = len(resolved_ok)

    if is_first_run:
        log.info(
            "FIRST RUN DETECTED: seeding state with all current PM/PO matches. "
            "No email will be sent. Future runs will report only genuinely new postings."
        )
    elif not new_jobs:
        log.info("No new PM/PO jobs found since last run. No email sent.")
    else:
        log.info(f"New jobs to report: {len(new_jobs)}")

    emailed = False
    outboxed = False
    if new_jobs and not is_first_run:
        if args.dry_run:
            preview_digest(new_jobs, unresolved_names, total_checked)
            log.info("[DRY-RUN] Email preview printed above; nothing sent.")
        elif args.send_mode == "outbox":
            try:
                save_to_outbox(args.outbox, new_jobs, unresolved_names, total_checked)
                outboxed = True
                log.info(
                    f"Outbox written: Claude should now read '{args.outbox}' "
                    "and create a Gmail draft via mcp__Gmail__create_draft, "
                    "then delete the file."
                )
            except Exception as e:
                log.error(f"Failed to write outbox file: {e}")
        else:
            try:
                send_digest(new_jobs, unresolved_names, total_checked)
                emailed = True
            except Exception as e:
                log.error(f"Failed to send digest email: {e}")

    # ------------------------------------------------------------------
    # Update state (skip on dry-run and first-run seeding intentionally
    # writes state so the next real run has a baseline)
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
    email_status = (
        "yes (sent via Gmail API)" if emailed
        else f"pending -> {args.outbox}" if outboxed
        else "skipped (dry-run)" if args.dry_run
        else "skipped (first run)" if is_first_run
        else "no (0 new jobs)"
    )

    summary = [
        "",
        "=" * 62,
        f"Run summary  {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}{dry_label}{seed_label}",
        f"  Companies loaded:      {len(companies)}",
        f"  Resolved:              {len(resolved_ok)}",
        f"  Unresolved:            {len(unresolved)}",
        f"  Fetch errors:          {len(fetch_errors)}",
        f"  Total postings:        {len(all_jobs)}",
        f"  PM/PO matches:         {len(matched_jobs)}",
        f"  New (not seen before): {len(new_jobs)}",
        f"  Email sent:            {email_status}",
        f"  Log:                   {log_path}",
        "=" * 62,
    ]
    print("\n".join(summary))
    log.info("Run complete.")


if __name__ == "__main__":
    main()
