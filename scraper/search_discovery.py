"""Shared top-N search discovery for sites with an on-site search API."""
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

import requests

from .alert_search import active_alert_terms
from .rss_discovery import BATCH_SIZE, TABLE, SupabaseRest, normalize_url, utc_now


DEFAULT_RESULTS_PER_TERM = 10
SEARCH_DELAY_SECONDS = 3.0
JOBS_TABLE = "chnscraping_crawl_jobs"
SEARCH_USER_AGENT = "CHNscraping search discovery; contact repository owner"


def results_per_term() -> int:
    """Number of top search results kept per term, from SEARCH_RESULTS_PER_TERM."""
    value = (os.environ.get("SEARCH_RESULTS_PER_TERM") or "").strip()
    if not value:
        return DEFAULT_RESULTS_PER_TERM
    limit = int(value)
    if limit < 1:
        raise ValueError("SEARCH_RESULTS_PER_TERM must be at least 1")
    return limit


class Throttle:
    """Enforce a minimum delay between consecutive search requests."""

    def __init__(self, delay_seconds: float = SEARCH_DELAY_SECONDS):
        self.delay_seconds = delay_seconds
        self.last_request_at: float | None = None

    def wait(self) -> None:
        if self.last_request_at is not None:
            remaining = self.delay_seconds - (time.monotonic() - self.last_request_at)
            if remaining > 0:
                time.sleep(remaining)

    def mark(self) -> None:
        self.last_request_at = time.monotonic()


@dataclass(frozen=True)
class SearchSite:
    """A site searched once per alert term.

    `search` returns up to `limit` article URLs in the site's own result order
    (relevance where the site supports it). It must call `throttle.wait()`
    before and `throttle.mark()` after every HTTP request.
    """

    source: str
    label: str
    search_url: str
    article_domains: tuple[str, ...]
    search: Callable[[requests.Session, str, int, Throttle], list[str]]
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class DiscoveryOutcome:
    found: int = 0
    inserted: int = 0
    errors: list[str] = field(default_factory=list)
    terms: int = 0

    @property
    def failed(self) -> bool:
        """True when no search succeeded, so nothing useful was discovered."""
        return self.terms > 0 and len(self.errors) >= self.terms


def collect_results(
    session: requests.Session,
    site: SearchSite,
    terms: list[str],
    limit: int,
    throttle: Throttle,
) -> tuple[dict[str, str], list[str]]:
    articles: dict[str, str] = {}
    errors: list[str] = []
    for index, term in enumerate(terms, 1):
        try:
            urls = site.search(session, term, limit, throttle)
        except (ValueError, RuntimeError) as error:
            throttle.mark()
            errors.append(f"Search {index}: {error}")
            print(f"{site.label}: {errors[-1]}", file=sys.stderr)
            continue
        for url in urls[:limit]:
            normalized = normalize_url(url, site.article_domains)
            if normalized:
                articles.setdefault(normalized, url)
    return articles, errors


def discover(
    supabase: SupabaseRest,
    site: SearchSite,
    terms: list[str],
    limit: int | None = None,
) -> DiscoveryOutcome:
    """Search every term, store new URLs as pending, and record a crawl job."""
    limit = limit or results_per_term()
    timestamp = datetime.now(timezone.utc).isoformat()
    jobs = supabase.request(
        "POST",
        JOBS_TABLE,
        payload=[{
            "source": site.source,
            "job_type": "daily",
            "crawl_type": "discovery",
            "status": "running",
            "started_at": timestamp,
        }],
        params={"select": "id"},
        prefer="return=representation",
    )
    if not jobs or not jobs[0].get("id"):
        raise RuntimeError("Supabase did not return the crawl job ID")
    job = jobs[0]["id"]
    try:
        with requests.Session() as session:
            session.headers.update({"User-Agent": SEARCH_USER_AGENT, **site.headers})
            articles, errors = collect_results(
                session, site, terms, limit, Throttle()
            )
        existing = supabase.find_existing(list(articles), site.source)
        records = [
            {
                "crawl_job_id": job,
                "source": site.source,
                "discovered_url": url,
                "normalized_url": normalized,
                "discovered_from_url": site.search_url,
                "discovery_method": "search",
                "processing_status": "pending",
                "discovered_at": timestamp,
                "last_seen_at": timestamp,
            }
            for normalized, url in articles.items()
            if normalized not in existing
        ]
        inserted_count = 0
        for start in range(0, len(records), BATCH_SIZE):
            inserted = supabase.request(
                "POST",
                TABLE,
                params={"on_conflict": "source,normalized_url,discovery_method"},
                payload=records[start:start + BATCH_SIZE],
                prefer="resolution=ignore-duplicates,return=representation",
            )
            inserted_count += len(inserted)
        outcome = DiscoveryOutcome(
            found=len(articles), inserted=inserted_count, errors=errors, terms=len(terms)
        )
        status = "failed" if outcome.failed else "partial" if errors else "completed"
        supabase.request(
            "PATCH",
            JOBS_TABLE,
            params={"id": f"eq.{job}"},
            payload={
                "status": status,
                "discovered_count": len(articles),
                "duplicate_count": len(articles) - inserted_count,
                "failed_count": len(errors),
                "error_summary": "\n".join(errors)[:1000] or None,
                "completed_at": utc_now(),
                "updated_at": utc_now(),
            },
            prefer="return=minimal",
        )
        print(
            f"{site.label} discovery {status}: {len(articles)} URLs "
            f"(top {limit} per term), {inserted_count} new, {len(errors)} search errors."
        )
        return outcome
    except Exception as error:
        try:
            supabase.request(
                "PATCH",
                JOBS_TABLE,
                params={"id": f"eq.{job}"},
                payload={
                    "status": "failed",
                    "failed_count": 1,
                    "error_summary": str(error)[:1000],
                    "completed_at": utc_now(),
                    "updated_at": utc_now(),
                },
                prefer="return=minimal",
            )
        except Exception as update_error:
            print(f"Could not update failed crawl job: {update_error}", file=sys.stderr)
        raise


def run_site(site: SearchSite) -> int:
    """Run discovery alone for one site (the unified workflow also scrapes)."""
    supabase = None
    try:
        supabase = SupabaseRest()
        outcome = discover(supabase, site, active_alert_terms(supabase))
        return 1 if outcome.errors else 0
    except Exception as error:
        print(f"{site.label} discovery failed: {error}", file=sys.stderr)
        return 1
    finally:
        if supabase is not None:
            supabase.session.close()
