"""LinkedIn connector providing credential and Google logins."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from typing import Any, Sequence
from urllib.parse import urlencode

from playwright.async_api import (
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
    BrowserContext,
    Locator,
)
import httpx
from bs4 import BeautifulSoup, Tag

from appdesk.core.search.connectors.base import BaseConnector, ConnectorAuthResult
from appdesk.core.search.connectors.context import ConnectorContext
from appdesk.core.search.location import compose_location, infer_german_zone
from appdesk.schemas import JobListing

LOGIN_URL = "https://www.linkedin.com/login"
FEED_URL = "https://www.linkedin.com/feed/"
SEARCH_URL = "https://www.linkedin.com/jobs/search/"
SEARCH_LOCATION = "Deutschland"
SEARCH_GEO_ID = "101282230"  # Germany
TITLE_SELECTOR = "h3.base-search-card__title"
COMPANY_SELECTOR = "h4.base-search-card__subtitle"
LOCATION_SELECTOR = "span.job-search-card__location"
DESCRIPTION_SELECTORS = (
    ".job-search-card__snippet",
    ".base-search-card__metadata",
    "p.base-search-card__snippet",
)
POSTED_SELECTOR = "time"
MAX_RESULTS = 20
DEFAULT_VIEWPORT = {"width": 1280, "height": 768}
ACCEPT_LANGUAGE_HEADER = "de-DE,de;q=0.9,en;q=0.7"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
USERNAME_SELECTORS = (
    "input#username",
    "input[name='session_key']",
    "input[name='username']",
    "input[type='email']",
)
PASSWORD_SELECTORS = (
    "input#password",
    "input[name='session_password']",
    "input[name='password']",
    "input[type='password']",
)
SUBMIT_SELECTORS = (
    "button[aria-label='Sign in']",
    "button[type='submit']",
    "button:has-text('Sign in')",
    "button:has-text('Anmelden')",
)
GOOGLE_BUTTON_SELECTORS = (
    "button:has-text('Sign in with Google')",
    "button:has-text('Continue with Google')",
    "[data-tracking-control-name='login_google_button']",
)
ERROR_SELECTORS = (
    "[data-test-form-error]",
    ".alert.error",
    "#error-for-username",
    "#error-for-password",
    ".alert-content",
)
PROFILE_NAME_SELECTORS = (
    ".feed-identity-module__member-name",
    ".feed-identity-module__actor-meta a span",
    "[data-test-global-nav-link='profile'] span",
    "[data-anonymize='person-name']",
)
CARD_SELECTOR_CANDIDATES = (
    "ul.jobs-search__results-list li",
    "li[data-occludable-job-id]",
    "li.jobs-search-results__list-item",
    "div.jobs-search-two-pane__results-list li",
    "li.base-card",
    ".base-card.base-search-card",
)
CARD_LOCATOR_SELECTOR = ", ".join(CARD_SELECTOR_CANDIDATES)
NO_RESULTS_SELECTORS = (
    ".jobs-search-two-pane__no-results",
    "[data-test-jobs-empty-state]",
    "div.jobs-search-no-results",
)
STEALTH_INIT_SCRIPT = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
window.chrome = window.chrome || {runtime: {}};
Object.defineProperty(navigator, 'languages', {get: () => ['de-DE', 'de', 'en']});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2]});
"""
CHROMIUM_LAUNCH_ARGS = ["--disable-blink-features=AutomationControlled"]
MANUAL_LOGIN_TIMEOUT = 600
GUEST_SEARCH_URL = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
GUEST_CARD_SELECTOR_CANDIDATES = CARD_SELECTOR_CANDIDATES
GUEST_TITLE_SELECTOR = TITLE_SELECTOR
GUEST_COMPANY_SELECTOR = COMPANY_SELECTOR
GUEST_LOCATION_SELECTOR = LOCATION_SELECTOR
GUEST_DESCRIPTION_SELECTORS = DESCRIPTION_SELECTORS + (
    "div.job-card-list__insight",
)
GUEST_LINK_SELECTORS = (
    "a.base-card__full-link",
    "a.job-card-container__link",
    "a[href*='/jobs/view/']",
)
HTTP_FALLBACK_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": ACCEPT_LANGUAGE_HEADER,
    "Referer": SEARCH_URL,
}


class LinkedInConnector(BaseConnector):
    slug = "linkedin"
    display_name = "LinkedIn"
    requires_credentials = True

    async def search(self, keyword: str) -> Sequence[JobListing]:
        return await self._run_search(keyword, allow_refresh=True)

    async def _run_search(self, keyword: str, *, allow_refresh: bool) -> Sequence[JobListing]:
        storage_state = self._session_state()
        if not storage_state:
            if allow_refresh and await self._refresh_session_from_credentials():
                print("LinkedIn session refreshed; retrying LinkedIn search.")
                return await self._run_search(keyword, allow_refresh=False)
            return []

        listings: list[JobListing] = []
        headless = self.context.headless if self.context else True
        params = {
            "keywords": keyword,
            "location": SEARCH_LOCATION,
            "geoId": SEARCH_GEO_ID,
            "refresh": "true",
        }
        url = f"{SEARCH_URL}?{urlencode(params)}"

        browser = None
        browser_context = None
        request_refresh = False
        fallback_used = False
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    headless=headless,
                    args=CHROMIUM_LAUNCH_ARGS,
                )
                context_kwargs = {
                    "viewport": DEFAULT_VIEWPORT,
                    "locale": "de-DE",
                    "user_agent": USER_AGENT,
                    "storage_state": storage_state,
                }
                browser_context = await browser.new_context(**context_kwargs)
                await browser_context.add_init_script(STEALTH_INIT_SCRIPT)
                browser_context.set_default_navigation_timeout(60000)
                browser_context.set_default_timeout(45000)
                await browser_context.set_extra_http_headers({"Accept-Language": ACCEPT_LANGUAGE_HEADER})
                page = await browser_context.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=60000)
                await page.wait_for_load_state("networkidle", timeout=60000)

                if await self._is_logged_out(page):
                    print("LinkedIn search skipped: session expired or not found.")
                    request_refresh = allow_refresh
                elif await self._detect_checkpoint(page):
                    print("LinkedIn search blocked: checkpoint or captcha detected.")
                else:
                    cards = await self._locate_job_cards(page)
                    if cards is None:
                        print("LinkedIn search did not detect job cards after waiting for selectors.")
                        fallback = await self._guest_fallback(
                            keyword,
                            remaining=MAX_RESULTS - len(listings),
                        )
                        if fallback:
                            fallback_used = True
                            listings.extend(fallback)
                    else:
                        count = min(await cards.count(), MAX_RESULTS)
                        print(f"LinkedIn search: detected {count} job card(s).")
                        for idx in range(count):
                            listing = await self._parse_job_card(cards.nth(idx), url)
                            if listing:
                                listings.append(listing)
        except PlaywrightError as exc:
            print(f"LinkedIn search failed: {exc}")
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

        if not listings and not fallback_used:
            fallback = await self._guest_fallback(keyword, remaining=MAX_RESULTS)
            if fallback:
                listings.extend(fallback)
                fallback_used = True

        if request_refresh and not fallback_used:
            refreshed = await self._refresh_session_from_credentials()
            if refreshed:
                print("LinkedIn session refreshed; retrying LinkedIn search.")
                return await self._run_search(keyword, allow_refresh=False)

        print(f"LinkedIn search returned {len(listings)} German result(s).")
        return listings

    async def _parse_job_card(self, card, search_url: str) -> JobListing | None:
        title = await self._text_or_none(card.locator(TITLE_SELECTOR))
        if not title:
            return None
        company = await self._text_or_none(card.locator(COMPANY_SELECTOR)) or "Unbekannt"
        raw_location = await self._text_or_none(card.locator(LOCATION_SELECTOR))
        zone, is_german = infer_german_zone(raw_location)
        if not is_german:
            return None
        location = compose_location(raw_location, zone)
        description = await self._extract_description(card)
        posted_at = await self._parse_posted_at(card)

        link_locator = card.locator("a.base-card__full-link, a.job-card-container__link")
        apply_url = None
        if await link_locator.count():
            apply_url = await link_locator.first.get_attribute("href")

        job_id = self._extract_job_id(apply_url) or await card.get_attribute("data-entity-urn") or title
        requirements = self._requirements_from_snippet(description)

        contact_email = await self._extract_contact_email(card)
        if not contact_email and apply_url:
            contact_email = await self._fetch_email_from_url(apply_url)

        return JobListing(
            id=job_id,
            title=title.strip(),
            company=company.strip(),
            location=location,
            description=description,
            requirements=requirements,
            source=self.slug,
            apply_url=apply_url,
            posted_at=posted_at,
            salary=None,
            metadata={
                "search_url": search_url,
                "zone": zone or "Deutschland",
                "contact_email": contact_email or "",
            },
        )

    async def _locate_job_cards(self, page) -> Locator | None:
        try:
            await page.wait_for_selector(CARD_LOCATOR_SELECTOR, timeout=45000)
        except PlaywrightTimeoutError:
            if await self._has_no_results_state(page):
                print("LinkedIn search reports no matches for this keyword.")
                return None
            await self._log_page_diagnostics(page, reason="selector-timeout")
            return None

        for selector in CARD_SELECTOR_CANDIDATES:
            locator = page.locator(selector)
            count = await locator.count()
            if count:
                print(f"LinkedIn search located job cards via '{selector}' ({count}).")
                return locator

        if await self._has_no_results_state(page):
            print("LinkedIn search reports no matches for this keyword.")
            return None

        await self._log_page_diagnostics(page, reason="selector-empty")
        return None

    async def _has_no_results_state(self, page) -> bool:
        for selector in NO_RESULTS_SELECTORS:
            try:
                locator = page.locator(selector)
                if await locator.count():
                    return True
            except PlaywrightError:
                continue
        return False

    async def _log_page_diagnostics(self, page, *, reason: str) -> None:
        counts: dict[str, int] = {}
        for selector in CARD_SELECTOR_CANDIDATES:
            try:
                counts[selector] = await page.locator(selector).count()
            except PlaywrightError:
                counts[selector] = -1
        try:
            title = await page.title()
        except PlaywrightError:
            title = "<unknown>"
        print(
            "LinkedIn search debug (%s): url=%s title=%s selector_counts=%s"
            % (reason, page.url, title, counts)
        )

    async def _extract_description(self, card) -> str | None:
        for selector in DESCRIPTION_SELECTORS:
            locator = card.locator(selector)
            if await locator.count():
                text = await locator.first.inner_text()
                if text:
                    return text.strip()
        return None

    async def _extract_contact_email(self, card) -> str | None:
        email_pattern = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
        text_blocks = []
        try:
            text_blocks.append(await card.inner_text())
        except PlaywrightError:
            pass
        try:
            text_blocks.append(await card.inner_html())
        except PlaywrightError:
            pass
        for block in text_blocks:
            if not block:
                continue
            match = email_pattern.search(block)
            if match:
                return match.group(0).strip()
        return None

    async def _fetch_email_from_url(self, url: str) -> str | None:
        headers = {
            "User-Agent": USER_AGENT,
            "Accept-Language": ACCEPT_LANGUAGE_HEADER,
        }
        try:
            async with httpx.AsyncClient(headers=headers, timeout=10.0, follow_redirects=True) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                email_pattern = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
                match = email_pattern.search(resp.text)
                if match:
                    return match.group(0).strip()
        except httpx.HTTPError:
            return None
        return None

    async def _guest_fallback(self, keyword: str, *, remaining: int) -> list[JobListing]:
        if remaining <= 0:
            return []
        listings: list[JobListing] = []
        start = 0
        async with httpx.AsyncClient(headers=HTTP_FALLBACK_HEADERS, timeout=30.0) as client:
            while len(listings) < remaining:
                params = {
                    "keywords": keyword,
                    "location": SEARCH_LOCATION,
                    "geoId": SEARCH_GEO_ID,
                    "start": start,
                }
                try:
                    response = await client.get(GUEST_SEARCH_URL, params=params)
                    response.raise_for_status()
                except httpx.HTTPError as exc:
                    print(f"LinkedIn guest fallback HTTP error: {exc}")
                    break

                html = response.text.strip()
                if not html:
                    print("LinkedIn guest fallback: empty payload received.")
                    break

                soup = BeautifulSoup(html, "html.parser")
                cards = []
                selector_used = None
                for selector in GUEST_CARD_SELECTOR_CANDIDATES:
                    cards = soup.select(selector)
                    if cards:
                        selector_used = selector
                        break
                if not cards:
                    preview = html[:200].replace("\n", " ")
                    print(
                        "LinkedIn guest fallback: no cards detected in payload. Preview: %s" % preview
                    )
                    break

                if selector_used:
                    print(
                        f"LinkedIn guest fallback: using selector '{selector_used}' with {len(cards)} cards."
                    )
                for card in cards:
                    listing = self._parse_guest_card(card, str(response.request.url))
                    if listing:
                        listings.append(listing)
                        if len(listings) >= remaining:
                            break
                start += len(cards)

        if listings:
            print(f"LinkedIn guest fallback returned {len(listings)} result(s).")
        else:
            print("LinkedIn guest fallback yielded 0 result(s).")
        return listings

    def _parse_guest_card(self, card: Tag, search_url: str) -> JobListing | None:
        title_el = card.select_one(GUEST_TITLE_SELECTOR)
        if not title_el:
            return None
        title = title_el.get_text(strip=True)
        company_el = card.select_one(GUEST_COMPANY_SELECTOR)
        company = company_el.get_text(strip=True) if company_el else "Unbekannt"
        location_el = card.select_one(GUEST_LOCATION_SELECTOR)
        raw_location = location_el.get_text(strip=True) if location_el else None
        zone, is_german = infer_german_zone(raw_location)
        if not is_german:
            return None
        location = compose_location(raw_location, zone)
        description = self._extract_guest_description(card)
        posted_at = self._parse_posted_from_tag(card)

        apply_url = None
        for selector in GUEST_LINK_SELECTORS:
            link_tag = card.select_one(selector)
            if link_tag and link_tag.has_attr("href"):
                apply_url = link_tag["href"]
                break

        job_id = self._extract_job_id(apply_url)
        if not job_id:
            job_id = card.get("data-id") or title
        requirements = self._requirements_from_snippet(description)

        return JobListing(
            id=job_id,
            title=title,
            company=company,
            location=location,
            description=description,
            requirements=requirements,
            source=self.slug,
            apply_url=apply_url,
            posted_at=posted_at,
            salary=None,
            metadata={
                "search_url": search_url,
                "zone": zone or "Deutschland",
                "fallback": "true",
            },
        )

    def _extract_guest_description(self, card: Tag) -> str | None:
        for selector in GUEST_DESCRIPTION_SELECTORS:
            snippet = card.select_one(selector)
            if snippet:
                text = snippet.get_text(strip=True)
                if text:
                    return text
        return None

    async def _parse_posted_at(self, card) -> datetime | None:
        locator = card.locator(POSTED_SELECTOR)
        if not await locator.count():
            return None
        iso_value = await locator.first.get_attribute("datetime")
        return self._parse_iso_timestamp(iso_value)

    def _parse_posted_from_tag(self, card: Tag) -> datetime | None:
        time_tag = card.select_one(POSTED_SELECTOR)
        if not time_tag:
            return None
        iso_value = time_tag.get("datetime") or time_tag.get("data-iso")
        return self._parse_iso_timestamp(iso_value)

    def _parse_iso_timestamp(self, iso_value: str | None) -> datetime | None:
        if not iso_value:
            return None
        try:
            cleaned = iso_value.replace("Z", "+00:00")
            return datetime.fromisoformat(cleaned)
        except ValueError:
            return None

    async def _text_or_none(self, locator) -> str | None:
        if await locator.count():
            text = await locator.first.inner_text()
            if text:
                return text.strip()
        return None

    def _requirements_from_snippet(self, snippet: str | None) -> list[str]:
        if not snippet:
            return []
        parts = re.split(r"[\n•·]\s*", snippet)
        cleaned = [part.strip() for part in parts if part.strip()]
        return cleaned[:5]

    def _extract_job_id(self, apply_url: str | None) -> str | None:
        if not apply_url:
            return None
        match = re.search(r"/(?:view|jobs/view)/(?P<id>\d+)", apply_url)
        if match:
            return match.group("id")
        match = re.search(r"urn:li:jobPosting:(\d+)", apply_url)
        if match:
            return match.group(1)
        return None

    async def _is_logged_out(self, page) -> bool:
        if await page.locator("input#username, input[name='session_key']").count():
            return True
        return "authwall" in page.url.lower()

    async def authenticate(
        self,
        *,
        context: ConnectorContext,
        credentials: dict[str, str],
    ) -> ConnectorAuthResult:
        username = credentials.get("username", "").strip()
        password = credentials.get("password", "")
        if not username or not password:
            return ConnectorAuthResult.failed(message="Username and password are required")

        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    headless=context.headless,
                    args=CHROMIUM_LAUNCH_ARGS,
                )
                context_kwargs = {
                    "viewport": DEFAULT_VIEWPORT,
                    "locale": "de-DE",
                    "user_agent": USER_AGENT,
                }
                browser_context = await browser.new_context(**context_kwargs)
                await browser_context.add_init_script(STEALTH_INIT_SCRIPT)
                browser_context.set_default_navigation_timeout(60000)
                browser_context.set_default_timeout(45000)
                await browser_context.set_extra_http_headers({"Accept-Language": ACCEPT_LANGUAGE_HEADER})
                page = await browser_context.new_page()
                await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
                await self._fill_field(page, USERNAME_SELECTORS, username)
                await self._fill_field(page, PASSWORD_SELECTORS, password)
                await self._click_first(page, SUBMIT_SELECTORS)
                if await self._detect_checkpoint(page):
                    return ConnectorAuthResult.failed(
                        message=(
                            "LinkedIn requested additional verification. Complete the challenge in the "
                            "browser and retry."
                        ),
                        needs_mfa=True,
                    )
                if not await self._wait_for_feed(browser_context):
                    error_message = await self._extract_error(page)
                    return ConnectorAuthResult.failed(message=error_message or "Invalid credentials")
                profile_name = await self._fetch_profile_name(browser_context)
                raw_state = await browser_context.storage_state()
                session_state = self._coerce_storage_state(raw_state)
                return ConnectorAuthResult.ok(profile_name=profile_name, session_state=session_state)
        except PlaywrightTimeoutError as exc:
            return ConnectorAuthResult.failed(message=f"Login timed out: {exc}")
        except PlaywrightError as exc:
            return ConnectorAuthResult.failed(message=f"Playwright error: {exc}")

    async def authenticate_with_google(
        self,
        *,
        context: ConnectorContext,
    ) -> ConnectorAuthResult:
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    headless=context.headless,
                    args=CHROMIUM_LAUNCH_ARGS,
                )
                context_kwargs = {
                    "viewport": DEFAULT_VIEWPORT,
                    "locale": "de-DE",
                    "user_agent": USER_AGENT,
                }
                browser_context = await browser.new_context(**context_kwargs)
                await browser_context.add_init_script(STEALTH_INIT_SCRIPT)
                browser_context.set_default_navigation_timeout(60000)
                browser_context.set_default_timeout(45000)
                await browser_context.set_extra_http_headers({"Accept-Language": ACCEPT_LANGUAGE_HEADER})
                page = await browser_context.new_page()
                await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
                await self._click_first(page, GOOGLE_BUTTON_SELECTORS)

                try:
                    await page.wait_for_event("popup", timeout=20000)
                except (TimeoutError, PlaywrightError):
                    pass

                if page.is_closed():
                    page = await browser_context.new_page()
                    await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)

                if not await self._wait_for_feed(browser_context, timeout=300):
                    return ConnectorAuthResult.failed(
                        message=(
                            "Google login must be completed in the opened window. Finish the flow and try again."
                        ),
                        needs_mfa=True,
                    )
                profile_name = await self._fetch_profile_name(browser_context)
                raw_state = await browser_context.storage_state()
                session_state = self._coerce_storage_state(raw_state)
                return ConnectorAuthResult.ok(profile_name=profile_name, session_state=session_state)
        except PlaywrightTimeoutError as exc:
            return ConnectorAuthResult.failed(message=f"Google login timed out: {exc}")
        except PlaywrightError as exc:
            return ConnectorAuthResult.failed(message=f"Playwright error: {exc}")

    async def authenticate_manually(
        self,
        *,
        context: ConnectorContext,
    ) -> ConnectorAuthResult:
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    headless=context.headless,
                    args=CHROMIUM_LAUNCH_ARGS,
                )
                context_kwargs = {
                    "viewport": DEFAULT_VIEWPORT,
                    "locale": "de-DE",
                    "user_agent": USER_AGENT,
                }
                browser_context = await browser.new_context(**context_kwargs)
                await browser_context.add_init_script(STEALTH_INIT_SCRIPT)
                browser_context.set_default_navigation_timeout(60000)
                browser_context.set_default_timeout(45000)
                await browser_context.set_extra_http_headers({"Accept-Language": ACCEPT_LANGUAGE_HEADER})
                page = await browser_context.new_page()
                await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60000)
                try:
                    await page.bring_to_front()
                except PlaywrightError:
                    pass

                if not await self._wait_for_feed(browser_context, timeout=MANUAL_LOGIN_TIMEOUT):
                    return ConnectorAuthResult.failed(
                        message=(
                            "Browser login not detected. Finish signing in within the opened window and retry."
                        ),
                        needs_mfa=True,
                    )

                profile_name = await self._fetch_profile_name(browser_context)
                raw_state = await browser_context.storage_state()
                session_state = self._coerce_storage_state(raw_state)
                return ConnectorAuthResult.ok(profile_name=profile_name, session_state=session_state)
        except PlaywrightTimeoutError as exc:
            return ConnectorAuthResult.failed(message=f"Browser login timed out: {exc}")
        except PlaywrightError as exc:
            return ConnectorAuthResult.failed(message=f"Playwright error: {exc}")

    async def _fill_field(
        self,
        page,
        selectors: Sequence[str],
        value: str,
        *,
        optional: bool = False,
    ) -> bool:
        for frame in self._iter_frames(page):
            for selector in selectors:
                locator = frame.locator(selector)
                if await locator.count():
                    await locator.first.wait_for(state="visible", timeout=5000)
                    await locator.first.fill(value)
                    return True
        if optional:
            return False
        raise PlaywrightError(f"Unable to find field with selectors: {selectors}")

    async def _click_first(
        self,
        page,
        selectors: Sequence[str],
        *,
        optional: bool = False,
    ) -> bool:
        for frame in self._iter_frames(page):
            for selector in selectors:
                locator = frame.locator(selector)
                if await locator.count():
                    await locator.first.wait_for(state="visible", timeout=5000)
                    await locator.first.click()
                    return True
        if optional:
            return False
        buttons = page.locator("button[type='submit']")
        if await buttons.count():
            try:
                await buttons.first.click()
                return True
            except PlaywrightError:
                pass
        forms = page.locator("form")
        if await forms.count():
            try:
                await forms.first.evaluate(
                    "form => form.requestSubmit ? form.requestSubmit() : form.submit()"
                )
                return True
            except PlaywrightError:
                pass
        if optional:
            return False
        raise PlaywrightError("Unable to find submit button on LinkedIn login form")

    def _iter_frames(self, page):
        seen: set[int] = set()
        frames = []
        for frame in [page.main_frame, *page.frames]:
            if frame and id(frame) not in seen:
                frames.append(frame)
                seen.add(id(frame))
        return frames

    async def _wait_for_feed(self, context: BrowserContext, timeout: int = 180) -> bool:
        deadline = asyncio.get_event_loop().time() + timeout
        page = await context.new_page()
        try:
            while asyncio.get_event_loop().time() < deadline:
                try:
                    await page.goto(FEED_URL, wait_until="domcontentloaded", timeout=60000)
                except PlaywrightError:
                    await asyncio.sleep(3)
                    continue
                if await page.locator(".feed-identity-module").count():
                    return True
                if await self._has_session_cookie(context):
                    return True
                current_url = page.url.lower()
                if "checkpoint" in current_url or "challenge" in current_url:
                    return False
                if await page.locator("input#username").count():
                    return False
                await asyncio.sleep(3)
            return False
        finally:
            if not page.is_closed():
                await page.close()

    async def _has_session_cookie(self, context: BrowserContext) -> bool:
        cookies = await context.cookies()
        return any(cookie.get("name") == "li_at" for cookie in cookies)

    async def _fetch_profile_name(self, context: BrowserContext) -> str | None:
        page = await context.new_page()
        try:
            await page.goto(FEED_URL, wait_until="domcontentloaded", timeout=60000)
            return await self._extract_profile_name(page)
        except PlaywrightError:
            return None
        finally:
            if not page.is_closed():
                await page.close()

    async def _detect_checkpoint(self, page) -> bool:
        url = page.url.lower()
        if "checkpoint" in url or "challenge" in url:
            return True
        return await page.locator("iframe[src*='captcha']").count() > 0

    async def _extract_error(self, page) -> str | None:
        for selector in ERROR_SELECTORS:
            locator = page.locator(selector)
            if await locator.count():
                text = await locator.first.inner_text()
                if text:
                    return text.strip()
        return None

    async def _extract_profile_name(self, page) -> str | None:
        for selector in PROFILE_NAME_SELECTORS:
            locator = page.locator(selector)
            if await locator.count():
                text = await locator.first.inner_text()
                if text:
                    return text.strip()
        return None

    async def _refresh_session_from_credentials(self) -> bool:
        creds = self._stored_credentials()
        if not creds:
            return False

        if creds.get("login_method") == "google":
            print("LinkedIn session refresh skipped: Google login requires manual reauthentication.")
            return False

        username = (creds.get("username") or "").strip()
        password = creds.get("password") or ""
        if not username or not password:
            print("LinkedIn session refresh skipped: stored username or password missing.")
            return False

        context = self.context
        if not context:
            print("LinkedIn session refresh skipped: connector context missing.")
            return False

        print("LinkedIn session refreshing with stored credentials...")
        try:
            result = await self.authenticate(
                context=context,
                credentials={"username": username, "password": password},
            )
        except Exception as exc:  # pragma: no cover - defensive logging
            print(f"LinkedIn session refresh error: {exc}")
            return False

        if not result.success or not result.session_state:
            message = result.message or "Unknown error"
            print(f"LinkedIn session refresh failed: {message}")
            return False

        updated = dict(creds)
        updated["session_state"] = result.session_state
        if result.profile_name:
            updated["profile_name"] = result.profile_name
        context.credentials.set(self.slug, updated)
        print("LinkedIn session refresh succeeded.")
        return True

    def _coerce_storage_state(self, state: Any) -> dict | None:
        if isinstance(state, dict):
            return state
        if isinstance(state, str):
            try:
                return json.loads(state)
            except json.JSONDecodeError:
                return None
        return None

    def _session_state(self) -> dict | None:
        creds = self._stored_credentials()
        if not creds:
            return None
        state = creds.get("session_state")
        if not state:
            print("LinkedIn session: stored credentials missing session_state.")
            return None
        coerced = self._coerce_storage_state(state)
        if not coerced:
            print("LinkedIn session: could not parse session_state payload.")
        return coerced

    def _stored_credentials(self) -> dict[str, Any] | None:
        if not self.context:
            print("LinkedIn session: connector context missing.")
            return None
        creds = self.context.credentials.get(self.slug)
        if not creds:
            print("LinkedIn session: no stored credentials found.")
            return None
        return creds