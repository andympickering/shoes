"""Cankaoxiaoxi search discovery: top results per active alert term.

The public search API only returns results newest-first and has no relevance
sort, so "top" means the most recent matches.
"""
import sys
import uuid
from urllib.parse import urlsplit

import requests

from .search_discovery import SearchSite, Throttle, run_site
from .sitemap_discovery import _allowed_url


SOURCE = "cankaoxiaoxi"
SEARCH_URL = "https://ckxxapp.ckxx.net/contentapi/api/content/getChannelAllContents"
SEARCH_REFERER = "https://www.cankaoxiaoxi.com/statics/ckxx-website/index.html"
CHANNEL_ID = "d0b20aa58694484c83508e65c0c9a582"
SITE_ID = "2b0cbbb1d563414393513f147f7e9799"
ARTICLE_DOMAINS = ("ckxxapp.ckxx.net",)


def _client_app_id() -> str:
    """Match the public site's per-client `pc-` identifier format."""
    return f"pc-{uuid.uuid4().hex}"


def search(
    session: requests.Session, term: str, limit: int, throttle: Throttle
) -> list[str]:
    throttle.wait()
    try:
        response = session.get(
            SEARCH_URL,
            params={
                "channelId": CHANNEL_ID,
                "pageNum": 1,
                "keyword": term,
                "pageSize": limit,
                "appId": _client_app_id(),
                "siteId": SITE_ID,
            },
            timeout=(15, 60),
            allow_redirects=False,
        )
        throttle.mark()
        if response.status_code != 200:
            raise RuntimeError(f"Cankaoxiaoxi search returned HTTP {response.status_code}")
        data = response.json()
    except requests.RequestException as error:
        throttle.mark()
        raise RuntimeError(
            f"Cankaoxiaoxi search request failed: {type(error).__name__}"
        ) from error
    if not isinstance(data, dict) or str(data.get("status")) != "200":
        raise ValueError("Invalid Cankaoxiaoxi search response")
    results = data.get("list")
    if not isinstance(results, list):
        raise ValueError("Invalid Cankaoxiaoxi search results")

    urls = []
    for item in results[:limit]:
        if not isinstance(item, dict) or not isinstance(item.get("data"), dict):
            raise ValueError("Cankaoxiaoxi search result is missing article data")
        url = item["data"].get("url")
        if (
            not isinstance(url, str)
            or not _allowed_url(url, ARTICLE_DOMAINS)
            or not urlsplit(url).path.lower().endswith(".html")
        ):
            raise ValueError(
                "Cankaoxiaoxi search returned a URL outside allowed article pages"
            )
        urls.append(url)
    return urls


SITE = SearchSite(
    source=SOURCE,
    label="Cankaoxiaoxi",
    search_url=SEARCH_URL,
    article_domains=ARTICLE_DOMAINS,
    search=search,
    headers={
        "Referer": SEARCH_REFERER,
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json, text/plain, */*",
    },
)


def main() -> int:
    return run_site(SITE)


if __name__ == "__main__":
    print("Search discovery is disabled; use sitemap discovery instead.", file=sys.stderr)
    sys.exit(1)
