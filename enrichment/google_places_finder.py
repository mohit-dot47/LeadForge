"""
Uses the official Google Places API (Text Search + Place Details) to find a
business's website and phone number — no scraping, no HTML parsing.

Your enrichment_manager.py was calling only WebsiteFinder (DuckDuckGo), which
is why every lead in your last run came back with an empty website — DDG is
currently returning 202/403/timeouts for this IP. This module is the fix.

SETUP REQUIRED (one-time):
1. console.cloud.google.com -> create/select a project.
2. Enable the "Places API" under APIs & Services.
3. Create an API key under Credentials.
4. Enable billing on the project (card required, but $200/month free credit
   covers a few hundred lookups/month at $0 for this volume).
5. Set the key as an environment variable:
       Windows (PowerShell, this session):  $env:GOOGLE_PLACES_API_KEY="your-key-here"
       Windows (permanent):                 setx GOOGLE_PLACES_API_KEY "your-key-here"
                                             (open a NEW terminal after this)
   Or put it in a .env file in your project root:
       GOOGLE_PLACES_API_KEY=your-key-here
"""
import logging
import os
import time

import requests

logger = logging.getLogger(__name__)

TEXT_SEARCH_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"
DETAILS_URL = "https://maps.googleapis.com/maps/api/place/details/json"


class GooglePlacesFinder:
    def __init__(self, api_key: str | None = None, delay_seconds: float = 0.3):
        self.api_key = api_key or os.environ.get("GOOGLE_PLACES_API_KEY")
        self.delay_seconds = delay_seconds
        if not self.api_key:
            logger.warning(
                "No GOOGLE_PLACES_API_KEY set -- GooglePlacesFinder will skip "
                "all lookups until a key is configured, and every lead will "
                "fall through to the DuckDuckGo fallback."
            )

    def find(self, company_name: str, city: str) -> dict | None:
        if not self.api_key:
            return None

        place_id = self._text_search(company_name, city)
        if not place_id:
            return None

        time.sleep(self.delay_seconds)
        return self._place_details(place_id)

    def _text_search(self, company_name: str, city: str) -> str | None:
        params = {"query": f"{company_name} {city}", "key": self.api_key}
        try:
            resp = requests.get(TEXT_SEARCH_URL, params=params, timeout=15)
            data = resp.json()
        except requests.exceptions.RequestException as e:
            logger.error("Places Text Search failed for '%s': %s", company_name, e)
            return None

        status = data.get("status")
        if status != "OK":
            logger.info(
                "Places Text Search status=%s for '%s %s'%s",
                status, company_name, city,
                f" -- {data.get('error_message')}" if data.get("error_message") else "",
            )
            return None

        results = data.get("results", [])
        return results[0]["place_id"] if results else None

    def _place_details(self, place_id: str) -> dict:
        params = {
            "place_id": place_id,
            "fields": "website,formatted_phone_number,international_phone_number,formatted_address,rating",
            "key": self.api_key,
        }
        try:
            resp = requests.get(DETAILS_URL, params=params, timeout=15)
            data = resp.json()
        except requests.exceptions.RequestException as e:
            logger.error("Places Details failed for place_id=%s: %s", place_id, e)
            return {"website": None, "phone": None, "address": None, "rating": None}

        result = data.get("result", {})
        return {
            "website": result.get("website"),
            "phone": result.get("formatted_phone_number") or result.get("international_phone_number"),
            "address": result.get("formatted_address"),
            "rating": result.get("rating"),
        }
