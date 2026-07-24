from abc import ABC, abstractmethod


class BaseCollector(ABC):
    """
    Base class for all company collectors.

    Every collector must implement `search`, returning a list of
    normalized lead dicts with at least these keys:
        name, address, city, industry, phone, website, lat, lon, source
    Missing fields should be set to None rather than omitted, so
    downstream scoring/enrichment code can rely on consistent keys.
    """

    @abstractmethod
    def search(self, industry: str, city: str):
        """
        Args:
            industry: key matching an entry in config/industries/osm_tags.json
                       (e.g. "restaurant", "manufacturing", "retail_ecommerce")
            city: city name, e.g. "Gurgaon" or "Delhi"

        Returns:
            list[dict]: normalized lead records
        """
        pass
