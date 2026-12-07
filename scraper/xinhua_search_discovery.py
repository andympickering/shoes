"""Xinhua search discovery: newest results per active alert term.

The earlier Xinhua integration used sortField 0 and received newest-first
results; that value is kept but could not be re-verified because so.news.cn
has returned HTTP 403/405 to automated requests and its robots.txt has
disallowed automation. Failures are reported per term and never stop the
other sites in the unified workflow.
"""
import sys

import requests

from .search_discovery import SearchSite, Throttle, run_site
from .sitemap_discovery import _allowed_url


SOURCE = "xinhua"
SEARCH_URL = "https://so.news.cn/getNews"
ARTICLE_DOMAINS = ("news.cn", "xinhuanet.com")
MAX_PAGES = 10
NEWEST_FIRST_SORT = 0


def search(
    session: requests.Session, term: str, limit: int, throttle: Throttle
) -> list[str]:
    urls: list[str] = []
    page = 1
    while len(urls) < limit and page <= MAX_PAGES:
        throttle.wait()
        try:
            response = session.get(
                SEARCH_URL,
                params={
                    "keyword": term,
                    "curPage": page,
                    "sortField": NEWEST_FIRST_SORT,
                    "searchFields": 0,
                    "lang": "cn",
                },
                timeout=(15, 60),
                allow_redirects=False,
            )
            throttle.mark()
            if response.status_code != 200:
                raise RuntimeError(f"Xinhua search returned HTTP {response.status_code}")
            data = response.json()
        except requests.RequestException as error:
            throttle.mark()
            raise RuntimeError(f"Xinhua search request failed: {type(error).__name__}") from error
        if (
            not isinstance(data, dict)
            or data.get("code") != 200
            or not isinstance(data.get("content"), dict)
        ):
            raise ValueError("Invalid Xinhua search response")
        content = data["content"]
        results = content.get("results")
        page_count = content.get("pageCount")
        if (
            not isinstance(results, list)
            or not isinstance(page_count, int)
            or isinstance(page_count, bool)
            or page_count < 0
        ):
            raise ValueError("Invalid Xinhua search pagination")

        for item in results:
            if not isinstance(item, dict):
                raise ValueError("Invalid Xinhua search result")
            url = item.get("url")
            if not isinstance(url, str) or not _allowed_url(url, ARTICLE_DOMAINS):
                raise ValueError("Xinhua search returned a URL outside allowed article domains")
            if url.split("?", 1)[0].lower().endswith((".htm", ".html")):
                urls.append(url)
                if len(urls) >= limit:
                    break
        if page >= page_count or not results:
            break
        page += 1
    return urls


SITE = SearchSite(
    source=SOURCE,
    label="Xinhua",
    search_url=SEARCH_URL,
    article_domains=ARTICLE_DOMAINS,
    search=search,
)


def main() -> int:
    return run_site(SITE)


if __name__ == "__main__":
    print("Search discovery is disabled; use sitemap discovery instead.", file=sys.stderr)
    sys.exit(1)
