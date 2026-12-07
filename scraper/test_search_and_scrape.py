import unittest
from unittest.mock import MagicMock, call, patch

from .search_and_scrape import main
from .search_discovery import DiscoveryOutcome, SearchSite


def site(source):
    return SearchSite(
        source=source,
        label=source,
        search_url="https://search.example.com/",
        article_domains=("example.com",),
        search=lambda *_: [],
    )


@patch("scraper.search_and_scrape.scrape_pending.main", return_value=0)
@patch("scraper.search_and_scrape.discover")
@patch("scraper.search_and_scrape.active_alert_terms", return_value=["term"])
@patch("scraper.search_and_scrape.SupabaseRest")
class SearchAndScrapeTests(unittest.TestCase):
    def test_finishes_each_site_before_starting_the_next(
        self, _supabase, _terms, discover, scrape
    ):
        order = MagicMock()
        def fake_discover(_db, s, _terms):
            order.discover(s.source)
            return DiscoveryOutcome(terms=1)

        def fake_scrape(source):
            order.scrape(source)
            return 0

        discover.side_effect = fake_discover
        scrape.side_effect = fake_scrape

        self.assertEqual(main([site("a"), site("b")]), 0)

        self.assertEqual(
            order.mock_calls,
            [call.discover("a"), call.scrape("a"), call.discover("b"), call.scrape("b")],
        )

    def test_one_failing_site_does_not_stop_the_others_or_fail_the_run(
        self, _supabase, _terms, discover, scrape
    ):
        discover.side_effect = [
            RuntimeError("blocked"),
            DiscoveryOutcome(found=1, inserted=1, terms=1),
        ]

        self.assertEqual(main([site("a"), site("b")]), 0)

        self.assertEqual(scrape.call_args_list, [call("a"), call("b")])

    def test_fails_when_every_site_fails(self, _supabase, _terms, discover, scrape):
        discover.return_value = DiscoveryOutcome(errors=["HTTP 405"], terms=1)

        self.assertEqual(main([site("a"), site("b")]), 1)
        self.assertEqual(scrape.call_count, 2)

    def test_extraction_failure_counts_against_the_site(
        self, _supabase, _terms, discover, scrape
    ):
        discover.return_value = DiscoveryOutcome(terms=1)
        scrape.return_value = 1

        self.assertEqual(main([site("a")]), 1)

    def test_fails_without_searching_if_alert_terms_cannot_load(
        self, _supabase, terms, discover, scrape
    ):
        terms.side_effect = RuntimeError("database down")

        self.assertEqual(main([site("a")]), 1)
        discover.assert_not_called()
        scrape.assert_not_called()


if __name__ == "__main__":
    unittest.main()
