"""Search each site for active alert terms, then scrape, one site at a time."""
import sys
from typing import Sequence

from . import cankaoxiaoxi_search_discovery, scrape_pending, xinhua_search_discovery
from .alert_search import active_alert_terms
from .rss_discovery import SupabaseRest
from .search_discovery import SearchSite, discover


SITES: tuple[SearchSite, ...] = (
    cankaoxiaoxi_search_discovery.SITE,
    xinhua_search_discovery.SITE,
)


def _annotate(level: str, message: str) -> None:
    print(f"::{level}::{message}")


def main(sites: Sequence[SearchSite] = SITES) -> int:
    """Return 1 only when every site failed or alert terms could not be loaded.

    A failing site is reported as a warning and does not stop later sites, so
    one blocked site cannot prevent alert delivery for the others.
    """
    supabase = None
    try:
        supabase = SupabaseRest()
        terms = active_alert_terms(supabase)
    except Exception as error:
        print(f"Could not load active alert terms: {error}", file=sys.stderr)
        return 1
    finally:
        if supabase is not None:
            supabase.session.close()

    failures: dict[str, list[str]] = {}
    for site in sites:
        print(f"::group::{site.label}")
        problems: list[str] = []
        supabase = None
        try:
            supabase = SupabaseRest()
            outcome = discover(supabase, site, terms)
            if outcome.failed:
                problems.append("every search failed")
            elif outcome.errors:
                _annotate("warning", f"{site.label}: {len(outcome.errors)} search errors")
        except Exception as error:
            problems.append(f"discovery failed: {error}")
        finally:
            if supabase is not None:
                supabase.session.close()
        # Scrape even after a failed discovery so earlier pending URLs are not stranded.
        if scrape_pending.main(site.source) != 0:
            problems.append("extraction failed")
        print("::endgroup::")
        if problems:
            failures[site.label] = problems
            _annotate("warning", f"{site.label}: {'; '.join(problems)}")

    if sites and len(failures) == len(sites):
        print("Every site failed.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    print("Search discovery is disabled; use sitemap discovery instead.", file=sys.stderr)
    sys.exit(1)
