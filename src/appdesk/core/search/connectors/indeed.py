"""Indeed connector with credential and Google authentication flows."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timedelta
from typing import Any, Sequence
from urllib.parse import urlencode, urljoin

import httpx
from playwright.async_api import (
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from appdesk.core.search.connectors.base import BaseConnector, ConnectorAuthResult
from appdesk.core.search.connectors.context import ConnectorContext
from appdesk.core.search.location import compose_location, infer_german_zone
from appdesk.schemas import JobListing

LOGIN_URL = "https://secure.indeed.com/account/login"
ACCOUNT_URL = "https://secure.indeed.com/account/info"
SEARCH_URL = "https://de.indeed.com/jobs"
JOB_CARD_SELECTOR = "div.job_seen_beacon"
MAX_RESULTS = 15
COMPANY_SELECTORS = (
    ".companyName",
    "span.companyName",
    "[data-testid='company-name']",
    "[data-testid='companyName']",
    "div.companyName",
)
LOCATION_SELECTORS = (
    ".companyLocation",
    "[data-testid='companyLocation']",
    "[data-testid='companyLocationLink']",
    "div.companyLocation",
    "span.companyLocation",
    "[data-testid='text-location']",
)
DESKTOP_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
ACCEPT_LANGUAGE_HEADER = "de-DE,de;q=0.9,en;q=0.8"
DEFAULT_VIEWPORT = {"width": 1280, "height": 768}
EMAIL_SELECTORS = (
    "input#login-email-input",
    "input#email-input",
    "input#email",
    "input[name='__email']",
    "input[name='email']",
    "input[name='emailOrUsername']",
    "input[name='emailOrPhone']",
    "input[name='userEmail']",
    "input[data-tn-element='auth-email-input']",
    "input[data-testid='login-email-input']",
    "input[autocomplete='username']",
    "input[type='email']",
)
EMAIL_FALLBACK = "input[type='email'], input[name*='mail'], input[placeholder*='mail'], input[placeholder*='Email']"
PASSWORD_SELECTORS = (
    "input#login-password-input",
    "input#password-input",
    "input#login-password",
    "input[name='__password']",
    "input[name='password']",
    "input[name='pass']",
    "input[data-tn-element='auth-password-input']",
    "input[data-testid='login-password-input']",
    "input[autocomplete='current-password']",
    "input[type='password']",
)
PASSWORD_FALLBACK = "input[type='password'], input[placeholder*='assword']"
CONTINUE_SELECTORS = (
    "button#signin-submit-button",
    "button[data-tn-element='email-next-button']",
    "button:has-text('Weiter')",
    "button:has-text('Continue')",
)
SUBMIT_SELECTORS = (
    "button#login-submit-button",
    "button[data-tn-element='login-submit-button']",
    "button[data-tn-element='auth-submit-button']",
    "button[data-tn-element='auth-login-button']",
    "button[data-tn-element='login-button']",
    "button[data-tn-element='signin-submit-button']",
    "button[type='submit']",
    "input[type='submit']",
    "form button[type='submit']",
    "form input[type='submit']",
    "form[method='post'] button",
    "button[data-testid='login-submit-button']",
    "button[data-testid='account-sign-in-submit-button']",
    "button[data-testid='auth-button']",
    "button[class*='signin']",
    "button[class*='SignIn']",
    "button:has-text('Anmelden')",
    "button:has-text('Sign in')",
    "button:has-text('Sign In')",
    "button:has-text('SIGN IN')",
    "[role='button']:has-text('Sign in')",
    "[role='button']:has-text('Sign In')",
    "[aria-label*='Sign in']",
    "[aria-label*='Anmelden']",
)
GOOGLE_BUTTON_SELECTORS = (
    "button[data-tn-element='google-sign-in']",
    "[data-tn-element='google-sign-in']",
    "button:has-text('Continue with Google')",
    "button:has-text('Mit Google fortfahren')",
)
MANUAL_LOGIN_TIMEOUT = 600


class IndeedConnector(BaseConnector):
    slug = "indeed"
    display_name = "Indeed"
    supports_auto_apply = True

    async def search(self, keyword: str) -> Sequence[JobListing]:
        params = {
            "q": keyword,
            "l": "",
            "fromage": "7",
            "sort": "date",
        }
        url = f"{SEARCH_URL}?{urlencode(params)}"
        listings: list[JobListing] = []
        browser = None
        browser_context = None
        storage_state = self._session_state()
        headless = self.context.headless if self.context else True
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=headless)
                context_kwargs = {
                    "locale": "de-DE",
                    "user_agent": DESKTOP_USER_AGENT,
                    "viewport": DEFAULT_VIEWPORT,
                }
                if storage_state:
                    context_kwargs["storage_state"] = storage_state
                browser_context = await browser.new_context(**context_kwargs)
                await browser_context.set_extra_http_headers({"Accept-Language": ACCEPT_LANGUAGE_HEADER})
                page = await browser_context.new_page()
                await page.goto(url, wait_until="domcontentloaded")
                await self._dismiss_overlays(page)
                if await self._is_blocked(page):
                    return listings
                await page.wait_for_selector(JOB_CARD_SELECTOR, timeout=15000)
                cards = page.locator(JOB_CARD_SELECTOR)
                count = min(await cards.count(), MAX_RESULTS)
                for idx in range(count):
                    listing = await self._parse_job_card(cards.nth(idx), url)
                    if listing:
                        listings.append(listing)
        except PlaywrightTimeoutError:
            return listings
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

    async def _parse_job_card(self, card, search_url: str) -> JobListing | None:
        title_locator = card.locator("h2.jobTitle a, a.jcs-JobTitle")
        if not await title_locator.count():
            return None
        title = (await title_locator.first.inner_text()).strip()
        href = await title_locator.first.get_attribute("href") or ""
        job_id = await card.get_attribute("data-jk") or self._extract_job_id(href)
        company = await self._extract_company(card) or "Unbekannt"
        raw_location = await self._extract_location(card)
        zone, is_german = infer_german_zone(raw_location)
        if not is_german:
            return None
        location = compose_location(raw_location, zone)
        snippet = await self._text_or_none(card.locator(".job-snippet"))
        salary = await self._text_or_none(card.locator(".salary-snippet-container"))
        posted_label = await self._text_or_none(card.locator("span.date"))
        apply_url = urljoin(SEARCH_URL, href) if href else None
        requirements = self._clean_requirements(snippet)
        posted_at = self._parse_posted_label(posted_label)

        contact_email = await self._extract_contact_email(card)
        if not contact_email and apply_url:
            contact_email = await self._fetch_email_from_url(apply_url)

        return JobListing(
            id=job_id or (apply_url or title),
            title=title,
            company=company,
            location=location,
            description=snippet,
            requirements=requirements,
            source=self.slug,
            apply_url=apply_url,
            posted_at=posted_at,
            salary=salary,
            metadata={
                "search_url": search_url,
                "jobkey": job_id or "",
                "zone": zone or "Deutschland",
                "contact_email": contact_email or "",
            },
        )

    async def _text_or_none(self, locator) -> str | None:
        if await locator.count():
            text = await locator.first.inner_text()
            return text.strip()
        return None

    async def _extract_location(self, card) -> str | None:
        for selector in LOCATION_SELECTORS:
            locator = card.locator(selector)
            if await locator.count():
                text = await locator.first.inner_text()
                if text and text.strip():
                    return text.strip()
        return None

    async def _extract_company(self, card) -> str | None:
        for selector in COMPANY_SELECTORS:
            locator = card.locator(selector)
            if await locator.count():
                text = await locator.first.inner_text()
                if text and text.strip():
                    return text.strip()
        return None

    def _clean_requirements(self, snippet: str | None) -> list[str]:
        if not snippet:
            return []
        lines: list[str] = []
        for raw in snippet.splitlines():
            cleaned = raw.strip().lstrip("•-·").strip()
            if cleaned:
                lines.append(cleaned)
        return lines

    def _parse_posted_label(self, label: str | None) -> datetime | None:
        if not label:
            return None
        lowered = label.strip().lower()
        now = datetime.utcnow()
        if any(term in lowered for term in ("gerade", "just", "today", "heute")):
            return now
        match = re.search(r"(\d+)\+?\s*(minute|minuten|stunde|stunden|tag|tagen|woche|wochen)", lowered)
        if not match:
            return None
        amount = int(match.group(1))
        unit = match.group(2)
        if unit.startswith("minute"):
            delta = timedelta(minutes=amount)
        elif unit.startswith("stunde"):
            delta = timedelta(hours=amount)
        elif unit.startswith("woche"):
            delta = timedelta(days=amount * 7)
        else:
            delta = timedelta(days=amount)
        return now - delta

    async def _extract_contact_email(self, card) -> str | None:
        # Some postings include an email in the snippet or meta tags
        text_blocks = []
        try:
            inner = await card.inner_text()
            text_blocks.append(inner)
        except PlaywrightError:
            pass
        try:
            html = await card.inner_html()
            text_blocks.append(html)
        except PlaywrightError:
            pass

        email_pattern = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
        for block in text_blocks:
            match = email_pattern.search(block or "")
            if match:
                return match.group(0).strip()
        return None

    async def _fetch_email_from_url(self, url: str) -> str | None:
        headers = {
            "User-Agent": DESKTOP_USER_AGENT,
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
        if not self.context:
            return None
        creds = self.context.credentials.get(self.slug)
        if not creds:
            return None
        state = creds.get("session_state")
        return self._coerce_storage_state(state)

    async def _dismiss_overlays(self, page) -> None:
        selectors = (
            "#onetrust-accept-btn-handler",
            "button:has-text('Akzeptieren')",
            "button:has-text('Accept all')",
            "button:has-text('Accept All')",
        )
        for selector in selectors:
            locator = page.locator(selector)
            if await locator.count():
                try:
                    await locator.first.click()
                    return
                except PlaywrightError:
                    continue

    async def _is_blocked(self, page) -> bool:
        title = (await page.title()).lower()
        if "blocked" in title:
            return True
        return await page.locator("text=unusual traffic").count() > 0

    def _extract_job_id(self, href: str | None) -> str | None:
        if not href:
            return None
        match = re.search(r"[?&]jk=([a-zA-Z0-9]+)", href)
        if match:
            return match.group(1)
        match = re.search(r"viewjob\\?jk=([a-zA-Z0-9]+)", href)
        if match:
            return match.group(1)
        return None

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
                browser = await playwright.chromium.launch(headless=context.headless)
                browser_context = await browser.new_context()
                page = await browser_context.new_page()
                await page.goto(LOGIN_URL, wait_until="domcontentloaded")
                await self._fill_field(page, EMAIL_SELECTORS, username, fallback_selector=EMAIL_FALLBACK)

                if not await self._try_fill_password(page, password):
                    # some flows show email step first
                    await self._click_first(page, CONTINUE_SELECTORS, optional=True)
                    await self._fill_field(page, PASSWORD_SELECTORS, password, fallback_selector=PASSWORD_FALLBACK)

                await self._click_first(page, SUBMIT_SELECTORS)
                await page.wait_for_load_state("networkidle")

                if await self._detect_captcha(page):
                    return ConnectorAuthResult.failed(
                        message="CAPTCHA detected. Please complete verification in browser."
                    )
                if await self._detect_mfa(page):
                    return ConnectorAuthResult.failed(
                        message="Two-factor challenge detected. Complete MFA manually and retry.",
                        needs_mfa=True,
                    )

                await page.goto(ACCOUNT_URL, wait_until="domcontentloaded")
                if await self._is_login_page(page):
                    error_message = await self._extract_error(page)
                    return ConnectorAuthResult.failed(message=error_message or "Invalid credentials")

                profile_name = await self._extract_profile_name(page)
                raw_state = await browser_context.storage_state()
                session_state = self._coerce_storage_state(raw_state)
                return ConnectorAuthResult.ok(profile_name=profile_name, session_state=session_state)
        except PlaywrightTimeoutError as exc:
            return ConnectorAuthResult.failed(message=f"Login timed out: {exc}")
        except PlaywrightError as exc:
            return ConnectorAuthResult.failed(message=f"Playwright error: {exc}")
        except Exception as exc:  # pragma: no cover - defensive
            return ConnectorAuthResult.failed(message=str(exc))

    async def authenticate_with_google(
        self,
        *,
        context: ConnectorContext,
    ) -> ConnectorAuthResult:
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=context.headless)
                browser_context = await browser.new_context()
                page = await browser_context.new_page()
                await page.goto(LOGIN_URL, wait_until="domcontentloaded")
                await self._click_first(page, GOOGLE_BUTTON_SELECTORS)

                try:
                    await page.wait_for_event("popup", timeout=10000)
                except TimeoutError:
                    pass

                probe = await browser_context.new_page()
                if not await self._wait_for_account(probe):
                    return ConnectorAuthResult.failed(
                        message="Google login not completed in time. Please finish sign-in and retry.",
                        needs_mfa=True,
                    )
                profile_name = await self._extract_profile_name(probe)
                raw_state = await browser_context.storage_state()
                session_state = self._coerce_storage_state(raw_state)
                return ConnectorAuthResult.ok(profile_name=profile_name, session_state=session_state)
        except PlaywrightTimeoutError as exc:
            return ConnectorAuthResult.failed(message=f"Login timed out: {exc}")
        except PlaywrightError as exc:
            return ConnectorAuthResult.failed(message=f"Playwright error: {exc}")
        except Exception as exc:  # pragma: no cover
            return ConnectorAuthResult.failed(message=str(exc))

    async def authenticate_manually(
        self,
        *,
        context: ConnectorContext,
    ) -> ConnectorAuthResult:
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(headless=context.headless)
                browser_context = await browser.new_context()
                login_page = await browser_context.new_page()
                await login_page.goto(LOGIN_URL, wait_until="domcontentloaded")
                await self._dismiss_overlays(login_page)
                try:
                    await login_page.bring_to_front()
                except PlaywrightError:
                    pass

                probe = await browser_context.new_page()
                try:
                    if not await self._wait_for_account(probe, timeout=MANUAL_LOGIN_TIMEOUT):
                        return ConnectorAuthResult.failed(
                            message=(
                                "Browser login not detected. Finish signing in within the opened window and retry."
                            ),
                            needs_mfa=True,
                        )
                finally:
                    if not probe.is_closed():
                        await probe.close()

                profile_page = await browser_context.new_page()
                profile_name = None
                try:
                    await profile_page.goto(ACCOUNT_URL, wait_until="domcontentloaded")
                    profile_name = await self._extract_profile_name(profile_page)
                finally:
                    if not profile_page.is_closed():
                        await profile_page.close()

                raw_state = await browser_context.storage_state()
                session_state = self._coerce_storage_state(raw_state)
                return ConnectorAuthResult.ok(profile_name=profile_name, session_state=session_state)
        except PlaywrightTimeoutError as exc:
            return ConnectorAuthResult.failed(message=f"Browser login timed out: {exc}")
        except PlaywrightError as exc:
            return ConnectorAuthResult.failed(message=f"Playwright error: {exc}")
        except Exception as exc:  # pragma: no cover
            return ConnectorAuthResult.failed(message=str(exc))

    async def _fill_field(
        self,
        page,
        selectors: Sequence[str],
        value: str,
        *,
        fallback_selector: str | None = None,
        optional: bool = False,
    ) -> bool:
        for frame in self._iter_frames(page):
            for selector in selectors:
                locator = frame.locator(selector)
                if await locator.count():
                    await locator.first.wait_for(state="visible", timeout=5000)
                    await locator.first.fill(value)
                    return True
            if fallback_selector:
                fallback = frame.locator(fallback_selector)
                if await fallback.count():
                    await fallback.first.wait_for(state="visible", timeout=5000)
                    await fallback.first.fill(value)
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
        # attempt generic keypress + form submission as fallbacks for changing DOMs
        password_fields = page.locator("input[type='password']")
        if await password_fields.count():
            try:
                await password_fields.first.focus()
                await password_fields.first.press("Enter")
                return True
            except PlaywrightError:
                pass
        try:
            await page.keyboard.press("Enter")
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
        raise PlaywrightError("Unable to find submit button on Indeed login form")

    async def _try_fill_password(self, page, password: str) -> bool:
        return await self._fill_field(
            page,
            PASSWORD_SELECTORS,
            password,
            fallback_selector=PASSWORD_FALLBACK,
            optional=True,
        )

    def _iter_frames(self, page):
        seen: set[int] = set()
        frames = []
        for frame in [page.main_frame, *page.frames]:
            if frame and id(frame) not in seen:
                frames.append(frame)
                seen.add(id(frame))
        return frames

    async def _wait_for_account(self, page, timeout: int = 180) -> bool:
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            try:
                await page.goto(ACCOUNT_URL, wait_until="domcontentloaded")
                if not await self._is_login_page(page):
                    return True
            except PlaywrightError:
                pass
            await asyncio.sleep(3)
        return False

    async def _detect_captcha(self, page) -> bool:
        captcha_frame = page.frame_locator("iframe[src*='recaptcha']")
        return await captcha_frame.count() > 0

    async def _detect_mfa(self, page) -> bool:
        return await page.locator("text=Verification code").count() > 0 or await page.locator(
            "text=Zwei-Faktor"
        ).count() > 0

    async def _is_login_page(self, page) -> bool:
        for selector in EMAIL_SELECTORS:
            if await page.locator(selector).count():
                return True
        return False

    async def _extract_error(self, page) -> str | None:
        banners = page.locator("[role='alert'], .icl-Alert, [data-testid='alert-container']")
        if await banners.count():
            text = await banners.first.inner_text()
            return text.strip()
        return None

    async def _extract_profile_name(self, page) -> str | None:
        name_locators = (
            "[data-gnav-element-name='Profile']",
            "header h1",
            "[data-testid='account-info-name']",
        )
        for selector in name_locators:
            locator = page.locator(selector)
            if await locator.count():
                text = await locator.first.inner_text()
                if text:
                    return text.strip()
        return None
