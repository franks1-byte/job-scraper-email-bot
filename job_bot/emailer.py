"""Email digest builder and smtplib notifier with safe dry-run .eml preview."""

from __future__ import annotations

from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import html
import logging
import os
from pathlib import Path
import smtplib

from .models import JobPosting

logger = logging.getLogger(__name__)


class EmailConfigError(RuntimeError):
    """Raised when live SMTP delivery is requested without complete credentials."""


def build_digest_message(
    jobs: list[JobPosting],
    sender: str,
    recipient: str,
    subject: str | None = None,
) -> MIMEMultipart:
    """Build a multipart plain-text + HTML email digest for matching jobs."""
    msg = MIMEMultipart("alternative")
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject or f"[Job Bot] {len(jobs)} New Tech Job Match(es)"

    text_lines = [f"Found {len(jobs)} new matching job posting(s):", ""]
    html_cards: list[str] = []

    for job in jobs:
        tag_str = ", ".join(job.tags)
        text_lines.append(f"- {job.title} @ {job.company} ({job.location})")
        if tag_str:
            text_lines.append(f"  Tags: {tag_str}")
        text_lines.append(f"  Apply: {job.url}")
        text_lines.append("")

        badges = "".join(
            f'<span style="display:inline-block;background:#e0f2fe;color:#0369a1;padding:2px 8px;'
            f'border-radius:999px;font-size:12px;margin-right:4px;">{html.escape(t)}</span>'
            for t in job.tags
        )
        html_cards.append(
            f"""
            <div style="border:1px solid #e2e8f0;border-radius:10px;padding:14px;margin-bottom:12px;">
              <h3 style="margin:0 0 4px;">
                <a href="{html.escape(job.url)}" style="color:#0f172a;text-decoration:none;">{html.escape(job.title)}</a>
              </h3>
              <p style="margin:0 0 8px;color:#475569;font-size:14px;">
                <strong>{html.escape(job.company)}</strong> · {html.escape(job.location)}
                {f' · {html.escape(job.posted_at)}' if job.posted_at else ''}
              </p>
              <div>{badges}</div>
            </div>
            """
        )

    html_body = f"""
    <html>
      <body style="font-family:Segoe UI,Arial,sans-serif;color:#0f172a;max-width:640px;margin:0 auto;padding:16px;">
        <h2 style="margin-top:0;">🚀 {len(jobs)} New Tech Job Match(es)</h2>
        {''.join(html_cards)}
        <p style="font-size:12px;color:#64748b;">Sent by Automated Job Scraper & Email Bot</p>
      </body>
    </html>
    """

    msg.attach(MIMEText("\n".join(text_lines), "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))
    return msg


class EmailNotifier:
    """Sends HTML job digests via SMTP or writes .eml previews in dry-run mode."""

    def __init__(
        self,
        smtp_host: str | None = None,
        smtp_port: int | None = None,
        smtp_user: str | None = None,
        smtp_password: str | None = None,
        recipient: str | None = None,
        use_tls: bool | None = None,
        preview_dir: str | Path = "email_previews",
    ) -> None:
        self.smtp_host = smtp_host or os.getenv("SMTP_HOST", "smtp.gmail.com")
        self.smtp_port = smtp_port if smtp_port is not None else int(os.getenv("SMTP_PORT", "587"))
        self.smtp_user = (smtp_user if smtp_user is not None else os.getenv("SMTP_USER", "")).strip()
        self.smtp_password = (smtp_password if smtp_password is not None else os.getenv("SMTP_PASSWORD", "")).strip()
        self.recipient = (recipient if recipient is not None else os.getenv("ALERT_RECIPIENT", "")).strip()
        if use_tls is None:
            self.use_tls = os.getenv("SMTP_USE_TLS", "true").lower() not in {"0", "false", "no"}
        else:
            self.use_tls = use_tls
        self.preview_dir = Path(preview_dir)

    @property
    def is_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_user and self.smtp_password and self.recipient)

    def send_digest(self, jobs: list[JobPosting], dry_run: bool = False) -> str:
        """Deliver job digest email or write a preview .eml file. Returns mode/path info."""
        if not jobs:
            return "skipped:no_jobs"

        sender = self.smtp_user or "job-bot@example.local"
        recipient = self.recipient or "alerts@example.local"
        msg = build_digest_message(jobs, sender=sender, recipient=recipient)

        if dry_run or not self.is_configured:
            if not dry_run and not self.is_configured:
                logger.warning("SMTP credentials missing; falling back to dry-run .eml preview.")
            self.preview_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
            preview_path = self.preview_dir / f"job_digest_{stamp}.eml"
            preview_path.write_text(msg.as_string(), encoding="utf-8")
            return f"preview:{preview_path}"

        with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=15) as server:
            server.ehlo()
            if self.use_tls:
                server.starttls()
                server.ehlo()
            server.login(self.smtp_user, self.smtp_password)
            server.sendmail(sender, [recipient], msg.as_string())
        return f"sent:{recipient}"
