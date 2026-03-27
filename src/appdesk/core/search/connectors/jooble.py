"""Jooble connector for search-only listings."""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from typing import Sequence
from urllib.parse import quote_plus, urljoin

from playwright.async_api import (
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from appdesk.core.search.connectors.base import BaseConnector
from appdesk.core.search.location import compose_location, infer_german_zone
from appdesk.schemas import JobListing

BASE_URL = "https://de.jooble.org"
SEARCH_TEMPLATE = "{base}/stellenangebote-{slug}"
JOB_CARD_SELECTOR = "div[data-test-name='_jobCard']"
TITLE_SELECTOR = "h2 a"
SNIPPET_SELECTOR = ".GEyos4"
COMPANY_SELECTOR = "[data-test-name='_companyName']"
LOCATION_SELECTOR = ".caption.NTRJBV"
POSTED_SELECTOR = ".caption.Vk-5Da"
MAX_RESULTS = 20
DESKTOP_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
DEFAULT_VIEWPORT = {"width": 1280, "height": 768}
ACCEPT_LANGUAGE_HEADER = "de-DE,de;q=0.9,en;q=0.7"
WINDOWLESS_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--disable-gpu",
    "--disable-software-rasterizer",
    "--disable-notifications",
    "--mute-audio",
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--window-position=-32000,-32000",
    "--start-minimized",
]
STEALTH_INIT_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
window.chrome = window.chrome || { runtime: {} };
Object.defineProperty(navigator, 'platform', { get: () => 'Win32' });
Object.defineProperty(navigator, 'language', { get: () => 'de-DE' });
Object.defineProperty(navigator, 'languages', { get: () => ['de-DE', 'de', 'en'] });
"""
COOKIE_SELECTORS = (
    "#onetrust-accept-btn-handler",
    "button#onetrust-accept-btn-handler",
    "button:has-text('Alle akzeptieren')",
    "button:has-text('Akzeptieren')",
    "button:has-text('Zustimmen')",
    "button:has-text('Accept all')",
    "button:has-text('Agree and continue')",
)
OVERLAY_CLOSE_SELECTORS = (
    "button[aria-label='Schließen']",
    "button.ZapzXe",
)
CHALLENGE_TITLES = ("just a moment", "nur einen moment")
POSTED_PATTERN = re.compile(
    r"vor\s+(?P<amount>\d+)\s+(?P<unit>minute|minuten|stunde|stunden|tag|tage|woche|wochen)",
    re.IGNORECASE,
)


class JoobleConnector(BaseConnector):
    slug = "jooble"
    display_name = "Jooble.de"

    async def search(self, keyword: str) -> Sequence[JobListing]:
        query = keyword.strip()
        if not query:
            return []

        url = self._build_search_url(query)
        listings: list[JobListing] = []
        browser = None
        browser_context = None

        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=False, args=WINDOWLESS_ARGS)
                browser_context = await browser.new_context(
                    locale="de-DE",
                    viewport=DEFAULT_VIEWPORT,
                    user_agent=DESKTOP_USER_AGENT,
                )
                await browser_context.add_init_script(STEALTH_INIT_SCRIPT)
                await browser_context.set_extra_http_headers({"Accept-Language": ACCEPT_LANGUAGE_HEADER})
                page = await browser_context.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=60000)
                await self._dismiss_overlays(page)
                if not await self._wait_for_results(page):
                    return listings

                cards = page.locator(JOB_CARD_SELECTOR)
                count = min(await cards.count(), MAX_RESULTS)
                for idx in range(count):
                    job = await self._parse_job_card(cards.nth(idx), search_url=url)
                    if job:
                        listings.append(job)
        except PlaywrightError:
            return listings
        finally:
            if browser_context:
                try:
                    await browser_context.close()
                except PlaywrightError:
                    pass
            if browser:
                try:
                    await browser.close()
                except PlaywrightError:
                    pass
        return listings

    async def _parse_job_card(self, card, *, search_url: str) -> JobListing | None:
        title_locator = card.locator(TITLE_SELECTOR)
        if not await title_locator.count():
            return None
        title = (await title_locator.first.inner_text()).strip()
        href = await title_locator.first.get_attribute("href") or ""
        apply_url = self._normalize_url(href)
        job_id = await card.get_attribute("id") or self._extract_job_id(href)
        if not job_id:
            job_id = apply_url or title

        company = await self._text_or_none(card.locator(COMPANY_SELECTOR)) or "Unbekannt"
        snippet = await self._text_or_none(card.locator(SNIPPET_SELECTOR))
        raw_location = await self._text_or_none(card.locator(LOCATION_SELECTOR))
        zone, is_german = infer_german_zone(raw_location)
        if not is_german:
            return None
        location = compose_location(raw_location, zone)
        posted_label = await self._text_or_none(card.locator(POSTED_SELECTOR))
        posted_at = self._parse_posted_label(posted_label)
        requirements = self._extract_requirements(snippet)

        metadata = {
            "search_url": search_url,
            "job_id": str(job_id),
            "zone": zone or "Deutschland",
        }

        return JobListing(
            id=str(job_id),
            title=title,
            company=company,
            location=location,
            description=snippet,
            requirements=requirements,
            source=self.slug,
            apply_url=apply_url,
            posted_at=posted_at,
            metadata=metadata,
        )

    async def _text_or_none(self, locator) -> str | None:
        if await locator.count():
            text = await locator.first.inner_text()
            return text.strip()
        return None

    def _normalize_url(self, href: str | None) -> str | None:
        if not href:
            return None
        return urljoin(BASE_URL, href)

    def _extract_job_id(self, href: str | None) -> str | None:
        if not href:
            return None
        match = re.search(r"/(?:away|desc)/([^/?&#]+)", href)
        if match:
            return match.group(1)
        return None

    def _extract_requirements(self, snippet: str | None) -> list[str]:
        if not snippet:
            return []
        chunks = [part.strip(" .·•-") for part in snippet.split("...")]
        return [chunk for chunk in chunks if chunk]

    def _parse_posted_label(self, label: str | None) -> datetime | None:
        if not label:
            return None
        cleaned = label.replace("Neu", "").replace("NEW", "").strip().lower()
        now = datetime.utcnow()
        if cleaned in {"heute", "today", "gerade eben"}:
            return now
        match = POSTED_PATTERN.search(cleaned)
        if not match:
            return None
        amount = int(match.group("amount"))
        unit = match.group("unit").lower()
        if unit.startswith("minute"):
            delta = timedelta(minutes=amount)
        elif unit.startswith("stunde"):
            delta = timedelta(hours=amount)
        elif unit.startswith("woche"):
            delta = timedelta(weeks=amount)
        else:
            delta = timedelta(days=amount)
        return now - delta

    async def _dismiss_overlays(self, page) -> None:
        for selector in (*COOKIE_SELECTORS, *OVERLAY_CLOSE_SELECTORS):
            locator = page.locator(selector)
            if await locator.count():
                try:
                    await locator.first.click()
                    await page.wait_for_timeout(200)
                except PlaywrightError:
                    continue

    async def _wait_for_results(self, page) -> bool:
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            try:
                await page.wait_for_selector(JOB_CARD_SELECTOR, timeout=2500)
                return True
            except PlaywrightTimeoutError:
                title = (await page.title()).lower()
                if any(marker in title for marker in CHALLENGE_TITLES):
                    await page.wait_for_timeout(1500)
                else:
                    await page.wait_for_timeout(600)
        return False

    def _build_search_url(self, query: str) -> str:
        slug = self._slugify_query(query)
        return SEARCH_TEMPLATE.format(base=BASE_URL, slug=slug)

    def _slugify_query(self, query: str) -> str:
        cleaned = "-".join(filter(None, query.strip().lower().split()))
        return quote_plus(cleaned or "jobs")
