"""BeautifulSoup scrapers for python.org/jobs/ and local/sample HTML boards."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import requests

from .models import JobPosting

logger = logging.getLogger(__name__)

PYTHON_ORG_JOBS_URL = "https://www.python.org/jobs/"
DEFAULT_USER_AGENT = "Mozilla/5.0 (compatible; JobScraperBot/1.0; +https://github.com/franks1-byte/job-scraper-email-bot)"


def _stable_id(source: str, title: str, company: str, url: str) -> str:
    raw = f"{source}|{title.strip().lower()}|{company.strip().lower()}|{url.strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def parse_python_org_jobs(html: str, base_url: str = PYTHON_ORG_JOBS_URL) -> list[JobPosting]:
    """Parse job cards from https://www.python.org/jobs/ HTML."""
    soup = BeautifulSoup(html, "html.parser")
    postings: list[JobPosting] = []

    for li in soup.select("ol.list-recent-jobs > li"):
        link_el = li.select_one("h2.listing-company a")
        if not link_el:
            continue
        title = link_el.get_text(" ", strip=True)
        url = urljoin(base_url, link_el.get("href", ""))

        company_el = li.select_one("span.listing-company-name")
        company = "Unknown"
        if company_el:
            # Remove child tags like "New" badge and title link to isolate the company text
            company_copy = BeautifulSoup(str(company_el), "html.parser").select_one("span.listing-company-name")
            if company_copy:
                for noise in company_copy.select("a, span.listing-new"):
                    noise.decompose()
                cleaned = " ".join(company_copy.get_text(" ", strip=True).split())
                if cleaned:
                    company = cleaned

        loc_el = li.select_one("span.listing-location")
        location = loc_el.get_text(" ", strip=True) if loc_el else "Unspecified"

        type_el = li.select_one("span.listing-job-type")
        tags = [t.strip() for t in type_el.get_text(" ", strip=True).split(",") if t.strip()] if type_el else []

        time_el = li.select_one("span.listing-posted time")
        posted_at = time_el.get_text(" ", strip=True) if time_el else ""

        postings.append(
            JobPosting(
                external_id=_stable_id("python_org", title, company, url),
                title=title,
                company=company,
                location=location,
                url=url,
                source="python_org",
                tags=tags,
                posted_at=posted_at,
            )
        )
    return postings


def parse_sample_board_html(html: str, source_name: str = "sample_board") -> list[JobPosting]:
    """Parse structured `.job-card` HTML listings from a local or sample job board."""
    soup = BeautifulSoup(html, "html.parser")
    postings: list[JobPosting] = []

    for card in soup.select(".job-card"):
        title_el = card.select_one(".job-title")
        if not title_el:
            continue
        title = title_el.get_text(" ", strip=True)
        url = title_el.get("href", "#")
        company_el = card.select_one(".company")
        company = company_el.get_text(" ", strip=True) if company_el else "Unknown"
        loc_el = card.select_one(".location")
        location = loc_el.get_text(" ", strip=True) if loc_el else "Remote"
        posted_el = card.select_one(".posted")
        posted_at = posted_el.get_text(" ", strip=True) if posted_el else ""
        tags = [el.get_text(" ", strip=True) for el in card.select(".tag")]

        ext_id = card.get("data-job-id") or _stable_id(source_name, title, company, url)
        postings.append(
            JobPosting(
                external_id=str(ext_id),
                title=title,
                company=company,
                location=location,
                url=url,
                source=source_name,
                tags=tags,
                posted_at=posted_at,
            )
        )
    return postings


class PythonOrgJobScraper:
    """Fetches live listings from python.org/jobs/."""

    def __init__(self, timeout: float = 12.0, session: requests.Session | None = None) -> None:
        self.timeout = timeout
        self.session = session or requests.Session()

    def scrape(self) -> list[JobPosting]:
        resp = self.session.get(
            PYTHON_ORG_JOBS_URL,
            headers={"User-Agent": DEFAULT_USER_AGENT},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return parse_python_org_jobs(resp.text)


class LocalHtmlJobScraper:
    """Parses a local HTML job board file for offline demos or saved snapshots."""

    def __init__(self, html_path: str | Path) -> None:
        self.html_path = Path(html_path)

    def scrape(self) -> list[JobPosting]:
        if not self.html_path.exists():
            raise FileNotFoundError(f"HTML file not found: {self.html_path}")
        html = self.html_path.read_text(encoding="utf-8")
        return parse_sample_board_html(html, source_name=self.html_path.stem)


def filter_jobs(
    jobs: list[JobPosting],
    keywords: list[str] | None = None,
    location: str | None = None,
    remote_only: bool = False,
) -> list[JobPosting]:
    """Filter jobs by any matching keyword, location substring, and remote flag."""
    return [j for j in jobs if j.matches(keywords=keywords, location=location, remote_only=remote_only)]
