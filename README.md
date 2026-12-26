# Automated Job Scraper & Email Bot

A Python automation bot that scrapes tech job postings using **BeautifulSoup**, filters them by keyword/location/remote status, deduplicates seen listings in **SQLite**, and sends HTML + plain-text alert digests via **`smtplib`**.

## Features

- **Live & offline scraping** — supports `https://www.python.org/jobs/` plus a local HTML board mode (`--source sample` / `--source html`) for instant testing.
- **SQLite deduplication** — tracks every discovered job and `alert_runs` so you are only alerted once per posting.
- **Flexible filtering** — filter by comma-separated `--keywords`, `--location`, and `--remote-only`.
- **HTML + plain-text email digests** — clean card-based emails via `smtplib` with automatic `.eml` preview export in `--dry-run` mode (or when SMTP credentials aren't configured).

## Setup

```bash
git clone https://github.com/franks1-byte/job-scraper-email-bot.git
cd job-scraper-email-bot
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
```

Optionally copy `.env.example` to `.env` with your SMTP credentials (e.g., Gmail App Password) for real email delivery.

## Usage

```bash
# Instant offline demo with dry-run .eml preview
python -m job_bot scrape --source sample --keywords python,ai --remote-only --dry-run

# Scrape live Python.org job board
python -m job_bot scrape --source python_org --keywords fastapi,backend --send-email

# Inspect saved listings and run history stats
python -m job_bot list
python -m job_bot stats

# Send any pending unnotified jobs
python -m job_bot notify --dry-run
```

## Testing

```bash
python -m pytest -v
```
