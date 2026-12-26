"""JobPosting domain model."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class JobPosting:
    """Represents a single scraped tech job posting."""

    external_id: str
    title: str
    company: str
    location: str
    url: str
    source: str
    tags: list[str] = field(default_factory=list)
    posted_at: str = ""
    notified: bool = False

    def matches(
        self,
        keywords: list[str] | None = None,
        location: str | None = None,
        remote_only: bool = False,
    ) -> bool:
        haystack = " ".join([self.title, self.company, self.location, " ".join(self.tags)]).lower()
        if keywords:
            norm_kw = [k.strip().lower() for k in keywords if k.strip()]
            if norm_kw and not any(kw in haystack for kw in norm_kw):
                return False
        if location and location.strip().lower() not in self.location.lower():
            return False
        if remote_only and "remote" not in self.location.lower() and "remote" not in haystack:
            return False
        return True
