import json
import logging
import os
import time

import requests

from collectors.base import BaseCollector

logger = logging.getLogger(__name__)

# Nominatim + Overpass require a real User-Agent identifying your app.
# Anonymous/default or placeholder-email requests get silently rate-limited or blocked.
# >>> Replace the email below with your real contact info. <<<
HEADERS = {
    "User-Agent": "LeadForgeAI/1.0 (contact: sisodiyamohit999@gmail.com)",
    "Accept": "application/json",
}

# Preferred location (per the LeadForge structure: one tag-mapping file that can
# grow per industry). Falls back to config/osm_tags.json if you've flattened it.
INDUSTRY_TAGS_PATH_PRIMARY = os.path.join("config", "industries", "osm_tags.json")
INDUSTRY_TAGS_PATH_FALLBACK = os.path.join("config", "osm_tags.json")


class OverpassCollector(BaseCollector):

    # Multiple public Overpass mirrors. The main overpass-api.de instance is
    # free but shared by everyone -- it gets overloaded and 504s at busy
    # times. Rather than retrying the same overloaded server twice, cycle
    # through mirrors on each retry.
    OVERPASS_URLS = [
        "https://overpass-api.de/api/interpreter",
        "https://overpass.kumi.systems/api/interpreter",
        "https://overpass.private.coffee/api/interpreter",
    ]
    NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

    def __init__(self):
        self._industry_tags = self._load_industry_tags()

    # ------------------------------------------------------------------
    # Setup helpers
    # ------------------------------------------------------------------

    def _load_industry_tags(self) -> dict:
        for path in (INDUSTRY_TAGS_PATH_PRIMARY, INDUSTRY_TAGS_PATH_FALLBACK):
            try:
                with open(path, "r") as f:
                    logger.info("Loaded industry tag config from %s", path)
                    return json.load(f)
            except FileNotFoundError:
                continue
        logger.warning(
            "Industry tag config not found at %s or %s. "
            "Falling back to a generic business filter.",
            INDUSTRY_TAGS_PATH_PRIMARY,
            INDUSTRY_TAGS_PATH_FALLBACK,
        )
        return {}

    # ------------------------------------------------------------------
    # Step 1: turn a city name into a usable Overpass area id
    # ------------------------------------------------------------------

    def _geocode_city(self, city: str):
        """
        Returns an Overpass area id for the city, or None if not found.

        Overpass area ids are derived from OSM relation/way ids:
            relation -> 3600000000 + osm_id
            way      -> 2400000000 + osm_id
        """
        params = {
            "q": city,
            "format": "jsonv2",
            "limit": 1,
            # No featureType filter: cities are sometimes stored as generic
            # "administrative" relations rather than the exact "city" type,
            # and the strict filter can return zero results for real places.
        }
        resp = requests.get(
            self.NOMINATIM_URL, params=params, headers=HEADERS, timeout=30
        )
        logger.debug("Nominatim status=%s body=%s", resp.status_code, resp.text[:300])
        resp.raise_for_status()
        results = resp.json()

        if not results:
            logger.error("Nominatim found no match for city '%s'", city)
            return None

        match = results[0]
        osm_type = match["osm_type"]
        osm_id = int(match["osm_id"])

        if osm_type == "relation":
            return 3600000000 + osm_id
        elif osm_type == "way":
            return 2400000000 + osm_id
        else:
            logger.error(
                "City '%s' resolved to a node, not an area (osm_type=%s). "
                "Cannot build an Overpass area query from a point.",
                city,
                osm_type,
            )
            return None

    # ------------------------------------------------------------------
    # Step 2: build the tag filter for the requested industry
    # ------------------------------------------------------------------

    def _build_tag_filters(self, industry: str) -> list[str]:
        tag_sets = self._industry_tags.get(industry)

        if not tag_sets:
            logger.warning(
                "No OSM tag mapping for industry '%s'. "
                "Using a generic business filter (office/shop/craft/industrial). "
                "Add '%s' to config/industries/osm_tags.json for targeted results.",
                industry,
                industry,
            )
            tag_sets = [
                {"office": "*"},
                {"shop": "*"},
                {"craft": "*"},
                {"industrial": "*"},
            ]

        clauses = []
        for tag_set in tag_sets:
            for key, value in tag_set.items():
                if value == "*":
                    # Wildcard + way is dangerous: it can match huge zoning
                    # polygons (e.g. an entire industrial belt) rather than
                    # individual businesses, and computing "out center" for
                    # those is expensive enough to time out shared Overpass
                    # servers. Nodes (point locations) don't have this
                    # problem, so wildcards are node-only.
                    clauses.append(f'node["{key}"](area.searchArea);')
                else:
                    clauses.append(f'node["{key}"="{value}"](area.searchArea);')
                    clauses.append(f'way["{key}"="{value}"](area.searchArea);')
        return clauses

    # ------------------------------------------------------------------
    # Step 3: run the query
    # ------------------------------------------------------------------

    def search(self, industry: str, city: str, max_retries: int = 3):
        area_id = self._geocode_city(city)
        if area_id is None:
            return []

        tag_clauses = self._build_tag_filters(industry)

        query = f"""
[out:json][timeout:90];
area({area_id})->.searchArea;
(
  {' '.join(tag_clauses)}
);
out center tags;
"""

        for attempt in range(1, max_retries + 1):
            # Round-robin across mirrors: attempt 1 uses mirror 0, attempt 2
            # uses mirror 1, etc. If the main server is overloaded, the next
            # attempt tries a different one instead of hitting the same wall.
            url = self.OVERPASS_URLS[(attempt - 1) % len(self.OVERPASS_URLS)]
            try:
                logger.info(
                    "Querying Overpass (%s): industry=%s city=%s attempt=%d",
                    url, industry, city, attempt,
                )
                response = requests.post(
                    url,
                    data={"data": query},
                    headers=HEADERS,
                    timeout=120,
                )

                if response.status_code == 429:
                    logger.warning("Overpass rate-limited us, backing off...")
                    time.sleep(5 * attempt)
                    continue

                if response.status_code != 200:
                    logger.error(
                        "Overpass (%s) returned %s: %s",
                        url, response.status_code, response.text[:300],
                    )
                    if attempt == max_retries:
                        response.raise_for_status()
                    time.sleep(3 * attempt)
                    continue

                data = response.json()
                elements = data.get("elements", [])
                logger.info("Overpass returned %d raw elements", len(elements))
                return self._normalize(elements, industry, city)

            except requests.exceptions.RequestException as e:
                logger.error("Overpass request failed (attempt %d, %s): %s", attempt, url, e)
                if attempt == max_retries:
                    raise
                time.sleep(3 * attempt)

        return []

    # ------------------------------------------------------------------
    # Step 4: normalize raw OSM elements into lead dicts
    # ------------------------------------------------------------------

    def _normalize(self, elements: list, industry: str, city: str) -> list[dict]:
        leads = []
        for el in elements:
            tags = el.get("tags", {})
            name = tags.get("name")
            if not name:
                continue  # skip unnamed map objects, they're not real leads

            center = el.get("center", {})
            lat = el.get("lat", center.get("lat"))
            lon = el.get("lon", center.get("lon"))

            leads.append(
                {
                    "name": name,
                    "address": self._build_address(tags),
                    "city": city,
                    "industry": industry,
                    "phone": tags.get("contact:phone") or tags.get("phone"),
                    "website": tags.get("contact:website") or tags.get("website"),
                    "email": tags.get("contact:email") or tags.get("email"),
                    "lat": lat,
                    "lon": lon,
                    "source": "overpass_osm",
                }
            )

        deduped = self._dedupe(leads)
        logger.info(
            "Normalized to %d leads (%d duplicates removed)",
            len(deduped),
            len(leads) - len(deduped),
        )
        return deduped

    @staticmethod
    def _build_address(tags: dict) -> str:
        parts = [
            tags.get("addr:housenumber"),
            tags.get("addr:street"),
            tags.get("addr:suburb"),
            tags.get("addr:city"),
        ]
        return ", ".join(p for p in parts if p)

    @staticmethod
    def _dedupe(leads: list[dict]) -> list[dict]:
        seen = set()
        result = []
        for lead in leads:
            key = (lead["name"].strip().lower(), lead.get("address", "").strip().lower())
            if key not in seen:
                seen.add(key)
                result.append(lead)
        return result