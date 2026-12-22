"""Discover educational links from an approved provider."""

import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx2

BASE = "https://openstax.org/books/prealgebra-2e/pages/"

CHAPTERS = {
    2: "2-introduction-to-the-language-of-algebra",
    3: "3-introduction-to-integers",
    4: "4-introduction-to-fractions",
    5: "5-introduction-to-decimals",
    6: "6-introduction-to-percents",
    7: "7-introduction-to-the-properties-of-real-numbers",
    8: "8-introduction-to-solving-linear-equations",
}

SEARCH_CONFIG = {
    "MATH-001": ((5, 6), "decimals fractions percent"),
    "MATH-002": ((2, 8), "solve solving equations equality"),
    "MATH-003": ((3,), "add subtract integers"),
    "MATH-004": ((4,), "add subtract fractions denominators"),
    "MATH-005": ((3,), "multiply divide integers"),
    "MATH-006": ((4,), "multiply divide fractions"),
    "MATH-007": ((2,), "evaluate simplify expressions operations"),
    "MATH-008": ((7,), "systems measurement"),
}


class SectionLinks(HTMLParser):
    def __init__(self, source_url: str):
        super().__init__()
        self.source_url = source_url
        self.links: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return

        href = dict(attrs).get("href")

        if not href:
            return

        parsed = urlsplit(urljoin(self.source_url, href))

        if parsed.scheme != "https" or parsed.netloc != "openstax.org":
            return

        match = re.fullmatch(
            r"/books/prealgebra-2e/pages/(\d+)-(\d+)-([a-z0-9-]+)",
            parsed.path,
        )

        if match is None:
            return

        chapter, section, title = match.groups()

        url = "https://openstax.org" + parsed.path

        self.links[url] = f"{chapter}.{section} {title.replace('-', ' ').title()}"


def discover_resources(skill_code: str) -> list[dict]:
    """Rank link metadata from approved chapter indexes."""

    config = SEARCH_CONFIG.get(skill_code)

    if config is None:
        return []

    chapters, query = config
    terms = set(query.split())

    discovered = {}
    fallback = []

    for chapter in chapters:
        source_url = BASE + CHAPTERS[chapter]

        fallback.append(
            {
                "provider": "OpenStax",
                "title": f"Prealgebra 2e — Chapter {chapter} outline",
                "url": source_url,
                "discovery_mode": "verified_chapter_fallback",
            }
        )

        try:
            response = httpx2.get(
                source_url,
                timeout=5.0,
                follow_redirects=False,
                trust_env=False,
            )

            if response.status_code != 200:
                continue

            parser = SectionLinks(source_url)
            parser.feed(response.text)

        except httpx2.HTTPError:
            continue

        for url, title in parser.links.items():
            if not url.startswith(BASE + f"{chapter}-"):
                continue

            words = set(re.findall(r"[a-z]+", title.casefold()))
            score = len(terms & words)

            if score >= 2:
                discovered[url] = (score, title)

    ranked = sorted(
        discovered.items(),
        key=lambda entry: (-entry[1][0], entry[0]),
    )

    return [
        {
            "provider": "OpenStax",
            "title": title,
            "url": url,
            "discovery_mode": "provider_index",
        }
        for url, (_, title) in ranked[:3]
    ] or fallback
