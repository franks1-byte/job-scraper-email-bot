"""Tests for Automated Job Scraper & Email Bot."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from job_bot.cli import DEFAULT_SAMPLE_HTML, main
from job_bot.database import JobDatabase
from job_bot.emailer import EmailNotifier, build_digest_message
from job_bot.scraper import (
    LocalHtmlJobScraper,
    filter_jobs,
    parse_python_org_jobs,
)

MOCK_PYTHON_ORG_HTML = """
<ol class="list-recent-jobs">
  <li>
    <h2 class="listing-company">
      <span class="listing-company-name">
        <span class="listing-new">New</span>
        <a href="/jobs/9999/">Senior Python Engineer</a><br/>
        Acme Corp
      </span>
      <span class="listing-location">Remote</span>
    </h2>
    <span class="listing-job-type">Backend, Cloud</span>
    <span class="listing-posted"><time datetime="2026-12-25">25 Dec 2026</time></span>
  </li>
</ol>
"""


def test_parse_sample_board_and_filter():
    jobs = LocalHtmlJobScraper(DEFAULT_SAMPLE_HTML).scrape()
    assert len(jobs) == 6

    py_remote = filter_jobs(jobs, keywords=["python"], remote_only=True)
    assert len(py_remote) == 3
    assert all("Remote" in j.location for j in py_remote)

    manila = filter_jobs(jobs, location="Manila")
    assert len(manila) == 1
    assert manila[0].company == "Pacific Metrics"


def test_parse_python_org_html():
    jobs = parse_python_org_jobs(MOCK_PYTHON_ORG_HTML)
    assert len(jobs) == 1
    assert jobs[0].title == "Senior Python Engineer"
    assert jobs[0].company == "Acme Corp"
    assert jobs[0].url == "https://www.python.org/jobs/9999/"
    assert jobs[0].tags == ["Backend", "Cloud"]


def test_sqlite_deduplication_and_mark_notified(tmp_path: Path):
    db_file = tmp_path / "jobs.db"
    jobs = LocalHtmlJobScraper(DEFAULT_SAMPLE_HTML).scrape()[:3]

    with JobDatabase(db_file) as db:
        first_new = db.upsert_jobs(jobs)
        second_new = db.upsert_jobs(jobs)
        assert len(first_new) == 3
        assert len(second_new) == 0

        marked = db.mark_notified([jobs[0].external_id])
        assert marked == 1
        assert len(db.list_jobs(unnotified_only=True)) == 2
        assert db.get_stats()["total_jobs"] == 3


def test_email_digest_and_dry_run_preview(tmp_path: Path):
    jobs = LocalHtmlJobScraper(DEFAULT_SAMPLE_HTML).scrape()[:2]
    msg = build_digest_message(jobs, sender="bot@test.local", recipient="dev@test.local")
    decoded_parts = [
        part.get_payload(decode=True).decode("utf-8")
        for part in msg.get_payload()
    ]
    combined = "\n".join(decoded_parts)
    assert "Backend Python Engineer" in combined
    assert "Applied AI / RAG Engineer" in combined

    notifier = EmailNotifier(preview_dir=tmp_path / "previews")
    status = notifier.send_digest(jobs, dry_run=True)
    assert status.startswith("preview:")
    preview_file = Path(status.split("preview:", 1)[1])
    assert preview_file.exists()


@patch("job_bot.emailer.smtplib.SMTP")
def test_email_notifier_live_smtp_mock(mock_smtp: MagicMock):
    jobs = LocalHtmlJobScraper(DEFAULT_SAMPLE_HTML).scrape()[:1]
    instance = mock_smtp.return_value.__enter__.return_value
    notifier = EmailNotifier(
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_user="sender@example.com",
        smtp_password="secret",
        recipient="me@example.com",
        use_tls=True,
    )
    status = notifier.send_digest(jobs, dry_run=False)
    assert status == "sent:me@example.com"
    instance.starttls.assert_called_once()
    instance.login.assert_called_once_with("sender@example.com", "secret")
    instance.sendmail.assert_called_once()


def test_cli_scrape_dedupe_and_stats(tmp_path: Path, capsys):
    db_file = tmp_path / "cli_jobs.db"
    previews = tmp_path / "previews"

    rc1 = main(
        [
            "--db",
            str(db_file),
            "scrape",
            "--source",
            "sample",
            "--keywords",
            "python",
            "--remote-only",
            "--dry-run",
            "--preview-dir",
            str(previews),
        ]
    )
    assert rc1 == 0
    out1 = capsys.readouterr().out
    assert "3 new saved, 3 notified" in out1

    rc2 = main(["--db", str(db_file), "scrape", "--source", "sample", "--keywords", "python", "--remote-only"])
    assert rc2 == 0
    out2 = capsys.readouterr().out
    assert "0 new saved, 0 notified" in out2

    rc3 = main(["--db", str(db_file), "stats"])
    assert rc3 == 0
    assert "Total jobs: 3 | Unnotified: 0 | Alert runs: 2" in capsys.readouterr().out
