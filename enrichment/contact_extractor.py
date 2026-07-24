"""
LeadForge Contact Extractor v0.5.0

Production-grade website contact extractor.

Features
--------
✓ URL normalization
✓ Shared requests session
✓ Automatic retries
✓ Redirect handling
✓ Contact page discovery
✓ Email extraction
✓ Phone extraction
✓ Social extraction
✓ Email ranking
✓ Better logging
"""

from __future__ import annotations

import logging
import re
import time

from urllib.parse import (
    urljoin,
    urlparse,
)

import requests

from bs4 import BeautifulSoup

from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


logger = logging.getLogger(__name__)


HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 "
        "(Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 "
        "(KHTML, like Gecko) "
        "Chrome/126.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,"
        "application/xhtml+xml,"
        "application/xml;q=0.9,*/*;q=0.8"
    ),
}


EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
)


PHONE_RE = re.compile(
    r"(?:\+?\d{1,3}[-.\s]?)?"
    r"(?:\(?\d{2,5}\)?[-.\s]?)"
    r"\d{3,5}[-.\s]?\d{3,5}"
)


SOCIAL_DOMAINS = {
    "linkedin": "linkedin.com",
    "facebook": "facebook.com",
    "instagram": "instagram.com",
    "twitter": "twitter.com",
    "youtube": "youtube.com",
}


CONTACT_HINTS = [

    "contact",

    "contact-us",

    "contactus",

    "contact_us",

    "about",

    "about-us",

    "aboutus",

    "reach-us",

    "reachus",

    "support",

    "customer-care",

    "connect",

    "get-in-touch",

    "team",
]


EMAIL_PRIORITY = [

    "sales",

    "info",

    "contact",

    "hello",

    "support",

    "enquiry",

    "enquiries",

    "career",
]


class ContactExtractor:

    def __init__(

        self,

        timeout: int = 15,

        delay_seconds: float = 1.0,

    ):

        self.timeout = timeout

        self.delay_seconds = delay_seconds

        retry = Retry(

            total=3,

            backoff_factor=1,

            status_forcelist=[
                429,
                500,
                502,
                503,
                504,
            ],

            allowed_methods=[
                "HEAD",
                "GET",
            ],

        )

        adapter = HTTPAdapter(
            max_retries=retry
        )

        self.session = requests.Session()

        self.session.headers.update(HEADERS)

        self.session.mount(
            "https://",
            adapter,
        )

        self.session.mount(
            "http://",
            adapter,
        )
    def extract(self, website_url: str) -> dict:

        result = {
            "emails": [],
            "phones": [],
            "social": {},
        }

        if not website_url:
            return result

        website_url = self._normalize_url(website_url)

        pages = []

        home_html = self._fetch(website_url)

        if home_html:

            pages.append(home_html)

            contact_url = self._find_contact_page(
                website_url,
                home_html,
            )

            if contact_url:

                time.sleep(self.delay_seconds)

                contact_html = self._fetch(contact_url)

                if contact_html:
                    pages.append(contact_html)

        emails = set()
        phones = set()
        social = {}

        for html in pages:

            emails.update(
                self._extract_emails(html)
            )

            phones.update(
                self._extract_phones(html)
            )

            social.update(
                self._extract_social(html)
            )

        result["emails"] = self._rank_emails(emails)

        result["phones"] = sorted(list(phones))[:5]

        result["social"] = social

        return result

    def _normalize_url(self, url: str) -> str:

        url = url.strip()

        if not url.startswith(
            ("http://", "https://")
        ):
            url = "https://" + url

        return url

    def _fetch(self, url: str) -> str | None:

        try:

            response = self.session.get(
                url,
                timeout=self.timeout,
                allow_redirects=True,
            )

            final_url = response.url

            logger.info(
                "Fetched %s -> %s (%s)",
                url,
                final_url,
                response.status_code,
            )

            if response.status_code == 200:
                return response.text

            if response.status_code == 403:

                logger.warning(
                    "403 Forbidden: %s",
                    final_url,
                )

                return None

            logger.warning(
                "HTTP %s for %s",
                response.status_code,
                final_url,
            )

            return None

        except requests.exceptions.SSLError:

            if url.startswith("https://"):

                fallback = url.replace(
                    "https://",
                    "http://",
                    1,
                )

                logger.info(
                    "Retrying with HTTP: %s",
                    fallback,
                )

                return self._fetch(fallback)

            return None

        except requests.exceptions.RequestException as exc:

            logger.warning(
                "Fetch failed for %s : %s",
                url,
                exc,
            )

            return None
    @staticmethod
    def _find_contact_page(
        base_url: str,
        html: str,
    ) -> str | None:

        soup = BeautifulSoup(
            html,
            "html.parser",
        )

        candidates = []

        for link in soup.find_all(
            "a",
            href=True,
        ):

            href = link["href"].strip()

            text = (
                link.get_text(" ", strip=True)
                .lower()
            )

            target = href.lower()

            if any(
                hint in target or hint in text
                for hint in CONTACT_HINTS
            ):

                candidates.append(
                    urljoin(
                        base_url,
                        href,
                    )
                )

        if candidates:
            return candidates[0]

        return None

    @staticmethod
    def _extract_emails(
        html: str,
    ) -> set[str]:

        emails = set()

        for email in EMAIL_RE.findall(html):

            email = email.strip()

            if email.lower().endswith(
                (
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".gif",
                    ".svg",
                    ".webp",
                )
            ):
                continue

            emails.add(email)

        return emails

    @staticmethod
    def _extract_phones(
        html: str,
    ) -> set[str]:

        soup = BeautifulSoup(
            html,
            "html.parser",
        )

        phones = set()

        # tel: links

        for a in soup.find_all(
            "a",
            href=True,
        ):

            href = a["href"]

            if href.startswith("tel:"):

                phone = (
                    href.replace(
                        "tel:",
                        "",
                    )
                    .strip()
                )

                if phone:
                    phones.add(phone)

        # visible numbers

        for match in PHONE_RE.finditer(html):

            candidate = (
                match.group(0)
                .strip()
            )

            digits = re.sub(
                r"\D",
                "",
                candidate,
            )

            # Reject timestamps and IDs

            if len(digits) < 7:
                continue

            if len(digits) > 13:
                continue

            # Reject obvious Unix timestamps

            if (
                digits.startswith("16")
                and len(digits) == 10
            ):
                continue

            if (
                digits.startswith("17")
                and len(digits) == 10
            ):
                continue

            if (
                digits.startswith("18")
                and len(digits) == 10
            ):
                continue

            # Reject unformatted digit blocks with no separators at all.
            # Real phone numbers displayed on a page are almost always
            # written with spaces/hyphens/parens; a bare run of digits with
            # none of that is usually an ID, pincode, or other page data
            # that happens to be the right length (e.g. '00015837').
            has_separator = any(c in candidate for c in " -.()")
            if not has_separator and not candidate.startswith("+"):
                continue

            # Validate actual phone-number shape (not just "digit-run with
            # a separator somewhere"). This catches decimals, coordinates,
            # and version-like strings that a plain regex can't tell apart
            # from a real number -- e.g. '451.82758621' has a separator and
            # a plausible digit count, but is not a valid phone number in
            # any real numbering plan. Falls back to the looser check if
            # the phonenumbers library isn't installed.
            if not ContactExtractor._looks_like_real_phone(candidate):
                continue

            phones.add(candidate)

        return ContactExtractor._rank_phones(phones)

    @staticmethod
    def _looks_like_real_phone(candidate: str) -> bool:
        try:
            import phonenumbers
        except ImportError:
            return True  # library not installed -- don't block on it

        for region in ("IN", None):
            try:
                parsed = phonenumbers.parse(candidate, region)
                if phonenumbers.is_valid_number(parsed):
                    return True
            except phonenumbers.NumberParseException:
                continue
        return False

    @staticmethod
    def _rank_phones(phones: set[str]) -> list[str]:
        """
        Puts India-format numbers first (+91, or a bare 10-digit mobile/
        landline), and foreign-country-code numbers last. These are B2B
        leads for Delhi NCR -- a scraped +1 (US) number is far more likely
        to be a client testimonial or unrelated footer content than the
        business's actual contact number, so it shouldn't rank alongside
        a real Indian number without context.
        """
        def priority(phone: str) -> int:
            digits = re.sub(r"\D", "", phone)
            if phone.strip().startswith("+91") or digits.startswith("91") and len(digits) == 12:
                return 0
            if not phone.strip().startswith("+") and len(digits) in (10, 11):
                return 0
            if phone.strip().startswith("+"):
                return 2  # some other country code
            return 1

        return sorted(phones, key=priority)
    @staticmethod
    def _extract_social(
        html: str,
    ) -> dict:

        soup = BeautifulSoup(
            html,
            "html.parser",
        )

        social = {}

        for a in soup.find_all(
            "a",
            href=True,
        ):

            href = a["href"].strip()

            for platform, domain in SOCIAL_DOMAINS.items():

                if domain not in href:
                    continue

                if platform in social:
                    continue

                if ContactExtractor._is_placeholder_social(
                    href,
                    domain,
                ):
                    continue

                social[platform] = href

        return social

    @staticmethod
    def _is_placeholder_social(
        href: str,
        domain: str,
    ) -> bool:

        after = (
            href.split(domain, 1)[-1]
            .strip("/")
            .strip()
        )

        return len(after) == 0

    @staticmethod
    def _rank_emails(
        emails: set[str],
    ) -> list[str]:

        def score(email: str):

            local = (
                email.split("@")[0]
                .lower()
            )

            for index, prefix in enumerate(
                EMAIL_PRIORITY
            ):

                if local.startswith(prefix):
                    return index

            return len(EMAIL_PRIORITY) + 1

        return sorted(
            emails,
            key=score,
        )

    @staticmethod
    def _dedupe(items):

        seen = set()

        output = []

        for item in items:

            key = item.strip().lower()

            if key in seen:
                continue

            seen.add(key)

            output.append(item)

        return output

    @staticmethod
    def _clean_phone(
        phone: str,
    ) -> str:

        phone = phone.strip()

        phone = re.sub(
            r"\s+",
            " ",
            phone,
        )

        return phone

    @staticmethod
    def _clean_email(
        email: str,
    ) -> str:

        return email.strip().lower()

    def healthcheck(self):

        logger.info(
            "ContactExtractor v0.5.0 ready."
        )