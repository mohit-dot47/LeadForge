"""
Finds a likely official website for a company by name + city, for leads
that came back from Overpass/OSM without a website tag.

Uses DuckDuckGo's HTML search endpoint rather than Google, because Google
blocks/CAPTCHAs automated queries almost immediately, while DuckDuckGo's
HTML frontend tolerates light, non-abusive use without an API key.

IMPORTANT: this is still scraping a live search engine's HTML. Keep volume
modest (the built-in delay between requests is intentional, don't remove
it) and expect the occasional failure — search engines change their HTML
structure without notice, and heavy/rapid use can get an IP rate-limited.
This is a "best effort, free" tool, not a guaranteed API.
"""
import logging
import re
import time
from urllib.parse import parse_qs, unquote, urlparse

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )
}

SEARCH_URL = "https://html.duckduckgo.com/html/"

# Results pointing to these domains are almost never the company's own
# website (they're directories, social platforms, or aggregators) and
# should be skipped in favor of the next result.
JUNK_DOMAINS = [
    "facebook.com", "instagram.com", "linkedin.com", "youtube.com",
    "twitter.com", "x.com", "justdial.com", "indiamart.com", "yelp.com",
    "tripadvisor.com", "zomato.com", "swiggy.com", "wikipedia.org",
    "maps.google.com", "duckduckgo.com",
]


class WebsiteFinder:
    def __init__(self, delay_seconds: float = 4.0, max_retries: int = 2):
        self.delay_seconds = delay_seconds
        self.max_retries = max_retries

    def find(self, company_name: str, city: str) -> str | None:
        """
        Returns the first plausible official-site URL, or None if nothing
        usable was found (caller should treat this as "no website found",
        not as an error).
        """
        query = f"{company_name} {city} official website"

        for attempt in range(1, self.max_retries + 1):
            try:
                resp = requests.post(
                    SEARCH_URL, data={"q": query}, headers=HEADERS, timeout=20
                )
                if resp.status_code != 200:
                    logger.warning(
                        "Search returned %s for '%s' (attempt %d)",
                        resp.status_code, query, attempt,
                    )
                    time.sleep(self.delay_seconds * attempt)
                    continue

                url = self._extract_first_result(resp.text)
                time.sleep(self.delay_seconds)  # be polite between lookups
                return url

            except requests.exceptions.RequestException as e:
                logger.error("Website search failed for '%s': %s", query, e)
                time.sleep(self.delay_seconds * attempt)

        return None

    @classmethod
    def _extract_first_result(cls, html: str) -> str | None:
        soup = BeautifulSoup(html, "html.parser")
        results = soup.select("a.result__a")

        if not results:
            # Could mean: genuinely no results, OR DuckDuckGo soft-blocked/
            # rate-limited this request and served an interstitial instead
            # of real results. Log a snippet so it's possible to tell which.
            logger.warning(
                "No result__a links found. Page length=%d, first 300 chars: %s",
                len(html), html[:300].replace("\n", " "),
            )
            return None

        for link in results:
            href = cls._resolve_redirect(link.get("href", ""))
            if href and not cls._is_junk(href):
                return href

        logger.info("All %d results were junk domains, no usable site found.", len(results))
        return None

    @staticmethod
    def _resolve_redirect(href: str) -> str | None:
        """DuckDuckGo HTML wraps results as //duckduckgo.com/l/?uddg=<encoded>."""
        if "duckduckgo.com/l/" in href:
            full = "https:" + href if href.startswith("//") else href
            qs = parse_qs(urlparse(full).query)
            if "uddg" in qs:
                return unquote(qs["uddg"][0])
            return None
        match = re.search(r"https?://[^\s\"']+", href)
        return match.group(0) if match else None

    @staticmethod
    def _is_junk(url: str) -> bool:
        return any(domain in url for domain in JUNK_DOMAINS)
