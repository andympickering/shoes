import unittest
from unittest.mock import MagicMock, patch

import requests

from . import cankaoxiaoxi_search_discovery as ckxx
from . import xinhua_search_discovery as xinhua
from .search_discovery import SearchSite, Throttle, discover, results_per_term


def ckxx_response(urls, status="200"):
    response = MagicMock(status_code=200)
    response.json.return_value = {
        "status": status,
        "list": [{"data": {"url": url}} for url in urls],
    }
    return response


def xinhua_response(urls, page, page_count):
    response = MagicMock(status_code=200)
    response.json.return_value = {
        "code": 200,
        "content": {
            "curPage": page,
            "pageCount": page_count,
            "results": [{"url": url} for url in urls],
        },
    }
    return response


class CankaoxiaoxiSearchTests(unittest.TestCase):
    def test_requests_one_page_of_top_results_and_keeps_order(self):
        urls = [f"https://ckxxapp.ckxx.net/pages/2026/11/19/{c * 32}.html" for c in "abc"]
        session = MagicMock()
        session.get.return_value = ckxx_response(urls)

        found = ckxx.search(session, "中国", 3, Throttle(0))

        self.assertEqual(found, urls)
        params = session.get.call_args.kwargs["params"]
        self.assertEqual((params["pageNum"], params["pageSize"]), (1, 3))
        self.assertEqual(session.get.call_count, 1)

    def test_rejects_http_errors_and_foreign_urls(self):
        session = MagicMock()
        session.get.return_value = MagicMock(status_code=403)
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            ckxx.search(session, "term", 10, Throttle(0))

        session.get.return_value = ckxx_response(["https://example.com/a.html"])
        with self.assertRaisesRegex(ValueError, "outside allowed"):
            ckxx.search(session, "term", 10, Throttle(0))

    def test_wraps_request_exceptions_without_leaking_details(self):
        session = MagicMock()
        session.get.side_effect = requests.ConnectionError("secret")
        with self.assertRaisesRegex(RuntimeError, "ConnectionError$"):
            ckxx.search(session, "term", 10, Throttle(0))


class XinhuaSearchTests(unittest.TestCase):
    def test_requests_newest_first_sort_and_stops_at_limit(self):
        urls = [f"https://www.news.cn/2026111{i}/a/c.html" for i in range(5)]
        session = MagicMock()
        session.get.return_value = xinhua_response(urls, 1, 9)

        found = xinhua.search(session, "中国", 3, Throttle(0))

        self.assertEqual(found, urls[:3])
        self.assertEqual(session.get.call_count, 1)
        self.assertEqual(
            session.get.call_args.kwargs["params"]["sortField"], xinhua.NEWEST_FIRST_SORT
        )

    def test_continues_to_next_page_and_skips_non_article_urls(self):
        session = MagicMock()
        session.get.side_effect = [
            xinhua_response(["https://www.news.cn/special/"], 1, 2),
            xinhua_response(["https://www.news.cn/20261119/a/c.html"], 2, 2),
        ]

        found = xinhua.search(session, "term", 5, Throttle(0))

        self.assertEqual(found, ["https://www.news.cn/20261119/a/c.html"])
        self.assertEqual(session.get.call_args.kwargs["params"]["curPage"], 2)

    def test_reports_blocked_search_hosts(self):
        session = MagicMock()
        session.get.return_value = MagicMock(status_code=405)
        with self.assertRaisesRegex(RuntimeError, "HTTP 405"):
            xinhua.search(session, "term", 10, Throttle(0))


class DiscoverTests(unittest.TestCase):
    @staticmethod
    def site(search):
        return SearchSite(
            source="test",
            label="Test",
            search_url="https://search.example.com/",
            article_domains=("example.com",),
            search=search,
        )

    def test_stores_only_new_normalized_top_urls_and_marks_partial(self):
        calls = []

        def search(_session, term, limit, _throttle):
            calls.append((term, limit))
            if term == "bad":
                raise RuntimeError("HTTP 403")
            return [
                "https://www.example.com/a.html?utm_source=x",
                "https://www.example.com/old.html",
                "https://www.example.com/beyond-limit.html",
            ]

        supabase = MagicMock()
        supabase.request.side_effect = [[{"id": "job"}], [{"id": "record"}], []]
        supabase.find_existing.return_value = {"https://www.example.com/old.html"}

        outcome = discover(supabase, self.site(search), ["good", "bad"], limit=2)

        self.assertEqual(calls, [("good", 2), ("bad", 2)])
        supabase.find_existing.assert_called_once_with(
            ["https://www.example.com/a.html", "https://www.example.com/old.html"],
            "test",
        )
        records = supabase.request.call_args_list[1].kwargs["payload"]
        self.assertEqual(
            [(r["normalized_url"], r["discovery_method"]) for r in records],
            [("https://www.example.com/a.html", "search")],
        )
        final = supabase.request.call_args_list[-1].kwargs["payload"]
        self.assertEqual((final["status"], final["duplicate_count"]), ("partial", 1))
        self.assertFalse(outcome.failed)

    def test_marks_job_failed_when_every_search_fails(self):
        def search(*_args):
            raise RuntimeError("HTTP 405")

        supabase = MagicMock()
        supabase.request.side_effect = [[{"id": "job"}], []]
        supabase.find_existing.return_value = set()

        outcome = discover(supabase, self.site(search), ["a", "b"], limit=2)

        self.assertTrue(outcome.failed)
        self.assertEqual(
            supabase.request.call_args_list[-1].kwargs["payload"]["status"], "failed"
        )

    def test_marks_job_failed_and_reraises_on_storage_errors(self):
        supabase = MagicMock()
        supabase.request.side_effect = [[{"id": "job"}], None]
        supabase.find_existing.side_effect = RuntimeError("database down")

        with self.assertRaisesRegex(RuntimeError, "database down"):
            discover(supabase, self.site(lambda *_: []), ["a"], limit=2)

        self.assertEqual(
            supabase.request.call_args_list[-1].kwargs["payload"]["status"], "failed"
        )

    def test_results_per_term_defaults_to_ten_and_reads_environment(self):
        with patch.dict("os.environ", {}, clear=False):
            with patch.dict("os.environ", {"SEARCH_RESULTS_PER_TERM": ""}):
                self.assertEqual(results_per_term(), 10)
            with patch.dict("os.environ", {"SEARCH_RESULTS_PER_TERM": "25"}):
                self.assertEqual(results_per_term(), 25)
            with patch.dict("os.environ", {"SEARCH_RESULTS_PER_TERM": "0"}):
                with self.assertRaises(ValueError):
                    results_per_term()


if __name__ == "__main__":
    unittest.main()
