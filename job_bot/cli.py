"""CLI for Automated Job Scraper & Email Bot."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys
from typing import Sequence

from dotenv import load_dotenv

from .database import JobDatabase
from .emailer import EmailNotifier
from .scraper import LocalHtmlJobScraper, PythonOrgJobScraper, filter_jobs

DEFAULT_SAMPLE_HTML = Path(__file__).resolve().parent.parent / "sample_data" / "sample_jobs.html"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="job_bot",
        description="Scrape tech job postings, deduplicate in SQLite, and send email digests.",
    )
    parser.add_argument("--db", default="jobs.db", help="Path to SQLite database (default: jobs.db).")
    parser.add_argument("--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scrape = sub.add_parser("scrape", help="Scrape listings, store new matches, and optionally notify.")
    p_scrape.add_argument("--source", choices=["sample", "python_org", "html"], default="sample")
    p_scrape.add_argument("--html-file", default=None, help="Path to local HTML file when --source html.")
    p_scrape.add_argument("--keywords", default="", help="Comma-separated filter keywords (e.g. python,fastapi).")
    p_scrape.add_argument("--location", default="", help="Location substring filter.")
    p_scrape.add_argument("--remote-only", action="store_true", help="Keep only remote roles.")
    p_scrape.add_argument("--send-email", action="store_true", help="Send digest email for newly discovered jobs.")
    p_scrape.add_argument("--dry-run", action="store_true", help="Write .eml preview instead of SMTP send.")
    p_scrape.add_argument("--preview-dir", default="email_previews", help="Directory for dry-run .eml previews.")

    p_list = sub.add_parser("list", help="List stored jobs.")
    p_list.add_argument("--unnotified", action="store_true")
    p_list.add_argument("--limit", type=int, default=25)

    p_notify = sub.add_parser("notify", help="Send email digest for all unnotified jobs.")
    p_notify.add_argument("--dry-run", action="store_true")
    p_notify.add_argument("--preview-dir", default="email_previews")

    sub.add_parser("stats", help="Display database statistics.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )

    try:
        with JobDatabase(args.db) as db:
            if args.command == "scrape":
                if args.source == "python_org":
                    raw_jobs = PythonOrgJobScraper().scrape()
                elif args.source == "html":
                    if not args.html_file:
                        parser.error("--html-file is required when --source html")
                    raw_jobs = LocalHtmlJobScraper(args.html_file).scrape()
                else:
                    raw_jobs = LocalHtmlJobScraper(DEFAULT_SAMPLE_HTML).scrape()

                keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
                matched = filter_jobs(
                    raw_jobs,
                    keywords=keywords,
                    location=args.location or None,
                    remote_only=args.remote_only,
                )
                new_jobs = db.upsert_jobs(matched)
                emailed_count = 0
                mode = "none"

                if new_jobs and (args.send_email or args.dry_run):
                    notifier = EmailNotifier(preview_dir=args.preview_dir)
                    status = notifier.send_digest(new_jobs, dry_run=args.dry_run)
                    mode = status.split(":", 1)[0]
                    if status.startswith("sent:") or status.startswith("preview:"):
                        emailed_count = db.mark_notified([j.external_id for j in new_jobs])
                    print(f"Notification status: {status}")

                db.record_run(
                    source=args.source,
                    found_count=len(matched),
                    new_count=len(new_jobs),
                    emailed_count=emailed_count,
                    mode=mode,
                )
                print(
                    f"Scraped {len(raw_jobs)} total, {len(matched)} matched filter, "
                    f"{len(new_jobs)} new saved, {emailed_count} notified."
                )
                for job in new_jobs:
                    print(f"  + {job.title} @ {job.company} ({job.location}) -> {job.url}")
                return 0

            if args.command == "list":
                jobs = db.list_jobs(unnotified_only=args.unnotified, limit=args.limit)
                if not jobs:
                    print("No jobs found.")
                    return 0
                for j in jobs:
                    flag = "SENT" if j.notified else "NEW "
                    print(f"[{flag}] {j.title} @ {j.company} | {j.location} | {', '.join(j.tags)}")
                return 0

            if args.command == "notify":
                pending = db.list_jobs(unnotified_only=True, limit=200)
                if not pending:
                    print("No unnotified jobs to send.")
                    return 0
                notifier = EmailNotifier(preview_dir=args.preview_dir)
                status = notifier.send_digest(pending, dry_run=args.dry_run)
                if status.startswith("sent:") or status.startswith("preview:"):
                    db.mark_notified([j.external_id for j in pending])
                print(f"Processed {len(pending)} job(s): {status}")
                return 0

            if args.command == "stats":
                stats = db.get_stats()
                print(
                    f"Total jobs: {stats['total_jobs']} | "
                    f"Unnotified: {stats['unnotified_jobs']} | "
                    f"Alert runs: {stats['alert_runs']}"
                )
                return 0

    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0
