"""
Orchestrates enrichment for a batch of leads produced by a collector.

Website/phone/email resolution order, cheapest and most-reliable first:
    1. OSM tags (already have it, free, zero requests)
    2. Foursquare Places API (free, NO credit card required, 10k calls/month)
    3. Google Places API (optional -- only runs if you've set a key; requires
       billing enabled, so this stays skipped until your manager approves budget)
    4. DuckDuckGo HTML search (free, no key, but currently unreliable --
       last resort only, for whatever the first three miss)

Nothing here requires spending money. Google Places is wired in but
inactive by default (no key = skipped silently) so this file doesn't need
to change again once budget is approved -- just set GOOGLE_PLACES_API_KEY
and it activates automatically, ahead of the DuckDuckGo fallback.
"""
import logging

from enrichment.contact_extractor import ContactExtractor
from enrichment.foursquare_finder import FoursquareFinder
from enrichment.google_places_finder import GooglePlacesFinder
from enrichment.website_finder import WebsiteFinder

logger = logging.getLogger(__name__)

# Community-tagged OSM website fields are sometimes wrong or point to a
# marketplace listing rather than the company's own site (e.g. an OSM
# contributor pasted the business's IndiaMART page, or an unrelated video/
# social link ended up in the field by mistake). Treating these as "found,
# skip search" produces bad or nonsensical leads. Still worth keeping as a
# secondary reference -- IndiaMART/JustDial listings sometimes have real
# contact info -- but don't let it block a proper search for the real site.
MARKETPLACE_DOMAINS = [
    "indiamart.com",
    "justdial.com",
    "tradeindia.com",
    "meesho.com",
    "amazon.in",
    "flipkart.com",
    "youtube.com",
    "facebook.com",
    "instagram.com",
]


def _is_marketplace_listing(url: str) -> bool:
    return any(domain in url.lower() for domain in MARKETPLACE_DOMAINS)


class EnrichmentManager:
    def __init__(self, delay_seconds: float = 4.0, google_api_key: str | None = None,
                 foursquare_api_key: str | None = None):
        self.foursquare_finder = FoursquareFinder(api_key=foursquare_api_key)
        self.places_finder = GooglePlacesFinder(api_key=google_api_key)
        self.ddg_finder = WebsiteFinder(delay_seconds=delay_seconds)
        self.extractor = ContactExtractor(delay_seconds=1.0)

    def enrich(self, leads: list[dict]) -> list[dict]:
        enriched = []
        for i, lead in enumerate(leads, start=1):
            logger.info("Enriching %d/%d: %s", i, len(leads), lead.get("name"))
            self._resolve_contact_sources(lead)
            self._extract_from_website(lead)
            enriched.append(lead)
        return enriched

    def _resolve_contact_sources(self, lead: dict) -> None:
        """
        Fills in website/phone/email/social from the first source in the
        priority chain that has an answer. Each source that DOES respond
        can still contribute fields the earlier ones missed (e.g. OSM might
        have a phone but no website -- Foursquare can still fill the website
        in without discarding the OSM phone).
        """
        api_phone = None
        api_email = lead.get("email")  # may already be set from OSM tags
        api_social: dict = {}

        osm_website = lead.get("website")
        marketplace_listing = None

        if osm_website and not _is_marketplace_listing(osm_website):
            lead["website_source"] = "osm"
        else:
            if osm_website:
                # Keep it as a fallback reference, but don't trust it as
                # "the" website -- go search for the real one first.
                marketplace_listing = osm_website
                logger.info(
                    "OSM website for '%s' looks like a marketplace listing "
                    "(%s) -- searching for the real site instead.",
                    lead.get("name"), osm_website,
                )
                lead["website"] = None

            fsq_result = self.foursquare_finder.find(lead["name"], lead.get("city", ""))
            if (
                fsq_result
                and fsq_result.get("website")
                and not _is_marketplace_listing(fsq_result["website"])
            ):
                lead["website"] = fsq_result["website"]
                lead["website_source"] = "foursquare"
                api_phone = fsq_result.get("phone")
                api_email = api_email or fsq_result.get("email")
                api_social = fsq_result.get("social", {})
            else:
                places_result = self.places_finder.find(lead["name"], lead.get("city", ""))
                if (
                    places_result
                    and places_result.get("website")
                    and not _is_marketplace_listing(places_result["website"])
                ):
                    lead["website"] = places_result["website"]
                    lead["website_source"] = "google_places"
                    api_phone = places_result.get("phone")
                    lead["google_rating"] = places_result.get("rating")
                else:
                    website = self.ddg_finder.find(lead["name"], lead.get("city", ""))
                    if website and not _is_marketplace_listing(website):
                        lead["website"] = website
                        lead["website_source"] = "search_ddg"
                    else:
                        lead["website"] = None
                        lead["website_source"] = None

            # Nothing better found -- fall back to the marketplace listing
            # rather than leaving the lead with nothing at all.
            if not lead.get("website") and marketplace_listing:
                lead["website"] = marketplace_listing
                lead["website_source"] = "osm_marketplace_listing"

        lead["phone_api"] = api_phone
        lead["email"] = api_email
        lead["social_api"] = api_social

    def _extract_from_website(self, lead: dict) -> None:
        website = lead.get("website")
        api_phone = lead.pop("phone_api", None)
        api_social = lead.pop("social_api", {})

        if not website:
            lead["emails"] = [lead["email"]] if lead.get("email") else []
            lead["phones_found"] = [api_phone] if api_phone else []
            lead["social"] = api_social
            return

        contacts = self.extractor.extract(website)

        emails = set(contacts["emails"])
        if lead.get("email"):
            emails.add(lead["email"])

        phones = set(contacts["phones"])
        if api_phone:
            phones.add(api_phone)

        social = {**api_social, **contacts["social"]}

        lead["emails"] = list(emails)
        lead["phones_found"] = list(phones)
        lead["social"] = social 