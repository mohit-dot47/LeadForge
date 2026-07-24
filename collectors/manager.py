import logging

from collectors.overpass import OverpassCollector

logger = logging.getLogger(__name__)


class CollectorManager:
    """
    Thin orchestration layer over one or more collectors.
    Currently wraps OverpassCollector; add more collectors here later
    (e.g. IndiaMartCollector, GooglePlacesCollector) and merge their
    results in `search`.
    """

    def __init__(self):
        self.collectors = [OverpassCollector()]

    def search(self, industry: str, city: str) -> list[dict]:
        all_leads = []
        for collector in self.collectors:
            try:
                leads = collector.search(industry, city)
                all_leads.extend(leads)
            except Exception as e:
                logger.error(
                    "Collector %s failed for industry=%s city=%s: %s",
                    collector.__class__.__name__,
                    industry,
                    city,
                    e,
                )
        return all_leads
