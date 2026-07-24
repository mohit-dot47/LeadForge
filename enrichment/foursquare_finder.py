"""
Uses the official Foursquare Places API to find a business's website, phone,
and sometimes email -- no scraping.

FIX (2026-07-20): Foursquare migrated their API to a new domain and auth
format since this was first written. The old `api.foursquare.com/v3/...`
endpoint with a raw API key in the Authorization header now returns
401 "Invalid request token" (their generic auth-failure message) on every
call -- confirmed against Foursquare's current official docs:
  https://docs.foursquare.com/fsq-developers-places/reference/place-search
Current requirements:
  - Base URL:  https://places-api.foursquare.com  (no /v3/ prefix)
  - Auth:      Authorization: Bearer <key>          (not a raw key)
  - Required header: X-Places-Api-Version: 2025-06-17

SETUP (one-time, no credit card):
1. foursquare.com/developers -> sign up (email only).
2. Create a project in the Developer Console.
3. Settings -> Service API Keys -> Generate Service API Key. Copy it
   immediately -- Foursquare only shows it once.
4. Set it as an environment variable or in a .env file:
       FOURSQUARE_API_KEY=your-key-here
"""
import logging
import os
import time

import requests

logger = logging.getLogger(__name__)

BASE_URL = "https://places-api.foursquare.com"
SEARCH_URL = f"{BASE_URL}/places/search"
DETAILS_URL_TEMPLATE = f"{BASE_URL}/places/{{fsq_id}}"
API_VERSION = "2025-06-17"

DETAILS_FIELDS = "name,tel,website,email,social_media,link"


class FoursquareFinder:
    def __init__(self, api_key: str | None = None, delay_seconds: float = 0.3):
        self.api_key = api_key or os.environ.get("FOURSQUARE_API_KEY")
        self.delay_seconds = delay_seconds
        if not self.api_key:
            logger.warning(
                "No FOURSQUARE_API_KEY set -- FoursquareFinder will skip all "
                "lookups until a key is configured."
            )

    def find(self, company_name: str, city: str) -> dict | None:
        if not self.api_key:
            return None

        result = self._search(company_name, city)
        if not result:
            return None

        time.sleep(self.delay_seconds)
        return self._details(result)

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "X-Places-Api-Version": API_VERSION,
        }

    def _search(self, company_name: str, city: str) -> dict | None:
        params = {
            "query": company_name,
            "near": city,
            "limit": 1,
            "tel_format": "E164",  # cleaner, unambiguous phone format
        }
        try:
            resp = requests.get(
                SEARCH_URL, params=params, headers=self._headers(), timeout=15
            )
        except requests.exceptions.RequestException as e:
            logger.error("Foursquare search failed for '%s': %s", company_name, e)
            return None

        if resp.status_code != 200:
            logger.info(
                "Foursquare search returned %s for '%s %s': %s",
                resp.status_code, company_name, city, resp.text[:200],
            )
            return None

        results = resp.json().get("results", [])
        if not results:
            logger.info("Foursquare: 0 results for '%s %s'", company_name, city)
            return None

        logger.info(
            "Foursquare: matched '%s' for query '%s %s'",
            results[0].get("name"), company_name, city,
        )
        return results[0]

    def _details(self, search_result: dict) -> dict:
        # Prefer the API's own ready-made link (e.g. "/places/4be5...ab15")
        # over reconstructing the URL from fsq_place_id ourselves.
        link = search_result.get("link")
        if link:
            url = f"{BASE_URL}{link}"
        else:
            url = DETAILS_URL_TEMPLATE.format(fsq_id=search_result.get("fsq_place_id"))

        params = {"fields": DETAILS_FIELDS}
        try:
            resp = requests.get(
                url, params=params, headers=self._headers(), timeout=15
            )
        except requests.exceptions.RequestException as e:
            logger.error("Foursquare details failed for %s: %s", url, e)
            return {"website": None, "phone": None, "email": None, "social": {}}

        if resp.status_code != 200:
            logger.info("Foursquare details returned %s for %s: %s", resp.status_code, url, resp.text[:200])
            return {"website": None, "phone": None, "email": None, "social": {}}

        data = resp.json()
        social_media = data.get("social_media") or {}
        social = {}
        if social_media.get("facebook_id"):
            social["facebook"] = f"https://facebook.com/{social_media['facebook_id']}"
        if social_media.get("instagram"):
            social["instagram"] = f"https://instagram.com/{social_media['instagram']}"
        if social_media.get("twitter"):
            social["twitter"] = f"https://twitter.com/{social_media['twitter']}"

        logger.info(
            "Foursquare details: website=%s phone=%s email=%s",
            data.get("website"), data.get("tel"), data.get("email"),
        )

        return {
            "website": data.get("website"),
            "phone": data.get("tel"),
            "email": data.get("email"),
            "social": social,
        }