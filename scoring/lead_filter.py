"""
LeadForge v0.7.0

Lead Qualification Engine

Filters out businesses that are unlikely to become clients BEFORE
enrichment.

CHANGES FROM v0.6.0:
- Fixed a contradiction where "hospital", "clinic", "school", "college",
  "university" were hard-rejected globally, even when the search industry
  was healthcare or education (which are legitimate target industries in
  aronix.json). The reject list is now industry-aware: pass the industry
  being searched, and the filter won't reject the category you're
  deliberately targeting.
- Fixed unicode/accent matching: "Café Coffee Day" (accented e) was
  silently passing through the "cafe coffee day" (unaccented) keyword
  check because Python's `in` does exact character matching. Names are
  now normalized (accents stripped, case-folded) before comparison.
- NOTE: chain-brand rejection is still restaurant/food-service specific
  (Pizza Hut, KFC, etc). It won't catch large non-food companies like
  "Hero MotoCorp" in a manufacturing search -- there's no reliable
  employee-count or revenue signal available from OSM data to filter on.
  Treat this as a known gap: for company-size screening in industries
  where it matters, you'll need a scoring signal (later stage) rather
  than a hard reject here.

Author: LeadForge
"""

from __future__ import annotations

import logging
import unicodedata

logger = logging.getLogger(__name__)


# Rejected everywhere, regardless of which industry is being searched.
# These are never legitimate B2B service leads under any client's config.
ALWAYS_REJECT = {
    "metro",
    "rail",
    "railway",
    "station",
    "bus",
    "bus depot",
    "bus stand",
    "government",
    "municipal",
    "municipality",
    "police",
    "court",
    "embassy",
    "army",
    "navy",
    "air force",
    "temple",
    "church",
    "mosque",
    "gurudwara",
    "cemetery",
    "graveyard",
    "park",
    "zoo",
    "museum",
    "library",
    "atm",
    "petrol pump",
    "fuel station",
    "public toilet",
    "parking",
}

# Rejected ONLY when the industry being searched is NOT the matching target
# industry. e.g. "hospital" is rejected when searching "restaurant", but
# allowed through when searching "healthcare".
CONDITIONAL_REJECT = {
    "healthcare": {"hospital", "clinic", "dispensary"},
    "education": {"school", "college", "university"},
}

CHAIN_BRANDS = {
    "pizza hut",
    "dominos",
    "domino's",
    "kfc",
    "mcdonald",
    "burger king",
    "subway",
    "starbucks",
    "costa coffee",
    "haldiram",
    "cafe coffee day",
    "ccd",
    "barbeque nation",
    "bbq nation",
}

TARGET_INDUSTRIES = {
    "manufacturing",
    "logistics",
    "healthcare",
    "education",
    "retail",
    "construction",
    "real estate",
    "finance",
}


def _normalize(text: str) -> str:
    """
    Lowercase and strip accents so 'Café Coffee Day' matches 'cafe coffee
    day'. Without this, accented names silently bypass keyword filters.
    """
    text = text.strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text


class LeadFilter:
    def __init__(self, remove_chains: bool = True):
        self.remove_chains = remove_chains

    def _build_reject_set(self, industry: str) -> set[str]:
        """
        Combines ALWAYS_REJECT with CONDITIONAL_REJECT, excluding whichever
        conditional category matches the industry currently being searched.
        """
        reject_set = set(ALWAYS_REJECT)
        normalized_industry = (industry or "").strip().lower()

        for category, keywords in CONDITIONAL_REJECT.items():
            if category != normalized_industry:
                reject_set |= keywords

        return reject_set

    def filter(self, leads: list[dict], industry: str = "") -> list[dict]:
        accepted, stats = self.filter_with_stats(leads, industry=industry)
        return accepted

    def filter_with_stats(self, leads: list[dict], industry: str = "") -> tuple[list[dict], dict]:
        reject_set = self._build_reject_set(industry)

        stats = {
            "total": len(leads),
            "accepted": 0,
            "rejected": 0,
            "keyword_rejections": 0,
            "chain_rejections": 0,
        }

        accepted = []

        for lead in leads:
            reason = self._reject_reason(lead, reject_set)

            if reason is None:
                accepted.append(lead)
                stats["accepted"] += 1
                continue

            stats["rejected"] += 1
            if reason == "keyword":
                stats["keyword_rejections"] += 1
            if reason == "chain":
                stats["chain_rejections"] += 1

        logger.info(
            "Lead Filter: accepted=%d rejected=%d (industry=%s)",
            stats["accepted"], stats["rejected"], industry,
        )

        return accepted, stats

    def _reject_reason(self, lead: dict, reject_set: set[str]) -> str | None:
        name = _normalize(lead.get("name", ""))
        industry_field = _normalize(lead.get("industry", ""))
        address = _normalize(lead.get("address", ""))

        searchable = f"{name} {industry_field} {address}"

        if self._contains_keyword(searchable, reject_set):
            logger.info("Rejected (keyword): %s", lead.get("name"))
            return "keyword"

        if self.remove_chains and self._contains_keyword(searchable, CHAIN_BRANDS):
            logger.info("Rejected (chain): %s", lead.get("name"))
            return "chain"

        return None

    @staticmethod
    def _contains_keyword(text: str, keywords: set[str]) -> bool:
        return any(keyword in text for keyword in keywords)

    @staticmethod
    def print_stats(stats: dict) -> None:
        logger.info("========== Lead Filter ==========")
        logger.info("Total Leads      : %d", stats["total"])
        logger.info("Accepted         : %d", stats["accepted"])
        logger.info("Rejected         : %d", stats["rejected"])
        logger.info("Keyword Reject   : %d", stats["keyword_rejections"])
        logger.info("Chain Reject     : %d", stats["chain_rejections"])
        logger.info("=================================")