"""Connector for Ausbildung.de listings and logins."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime
from typing import Any, Sequence

import httpx
from bs4 import BeautifulSoup
from playwright.async_api import (
    BrowserContext,
    Error as PlaywrightError,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from appdesk.core.search.connectors.base import BaseConnector, ConnectorAuthResult
from appdesk.core.search.connectors.context import ConnectorContext
from appdesk.core.search.location import compose_location, infer_german_zone
from appdesk.schemas import JobListing

HOME_URL = "https://www.ausbildung.de/"
SEARCH_URL = "https://www.ausbildung.de/suche/"
JOB_URL_TEMPLATE = "https://www.ausbildung.de/stellen/{slug}/"
DASHBOARD_URL = "https://www.ausbildung.de/dashboard/"
ACCEPT_LANGUAGE_HEADER = "de-DE,de;q=0.9,en;q=0.7"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
HTTP_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": ACCEPT_LANGUAGE_HEADER,
    "Referer": SEARCH_URL,
}
SCRIPT_PATTERN = re.compile(r'self\.__next_f\.push\(\[1,"(.*)"\]\)', re.DOTALL)
JSON_START_MARKER = '{"searchType"'
MAX_RESULTS = 20
LOGIN_MODAL_SELECTOR = "#modal-login"
LOGIN_TRIGGER_SELECTORS = (
    "#navigation__login-link",
    ".navigation__login-text",
    "a.js-open_login_modal",
    "a.js-open_register_modal",
)
LOGIN_SWITCH_SELECTOR = "a.js-open_login_modal"
EMAIL_INPUT_SELECTORS = (
    "input[name='signin[email]']",
    "#email_login_modal",
    f"{LOGIN_MODAL_SELECTOR} input[type='email']",
    ".modal__email",
)
PASSWORD_INPUT_SELECTORS = (
    "input[name='signin[password]']",
    f"{LOGIN_MODAL_SELECTOR} input[type='password']",
    "input.modal__password",
    "input[type='password']",
)
SUBMIT_SELECTORS = (
    ".js-modal__submit--login",
    f"{LOGIN_MODAL_SELECTOR} button[type='submit']",
    f"{LOGIN_MODAL_SELECTOR} input[type='submit']",
    "button:has-text('Login')",
)
GOOGLE_LOGIN_SELECTOR = "a[href*='google_oauth2']"
COOKIE_ACCEPT_SELECTORS = (
    "#cookie-preferences-button-accept",
    "#onetrust-accept-btn-handler",
    "button:has-text('Akzeptieren')",
    "button:has-text('Alle akzeptieren')",
)
LOGGED_IN_INDICATOR = ".navigation__login--loggedin"
LOGGED_OUT_SELECTOR = ".navigation__login--loggedout"
ACK_CHECKBOX_SELECTOR = "input.modal__ackbar"
PROFILE_NAME_SELECTORS = (
    f"{LOGGED_IN_INDICATOR} .navigation__login-text",
    "#navigation__login-link",
    ".navigation__login-text",
)
LOGIN_ERROR_SELECTORS = (
    ".login__error .modal__general",
    ".modal__general",
    "[data-error]",
)
DEFAULT_VIEWPORT = {"width": 1280, "height": 768}
CHROMIUM_LAUNCH_ARGS = ["--disable-blink-features=AutomationControlled"]
MANUAL_LOGIN_TIMEOUT = 600


class AusbildungConnector(BaseConnector):
    slug = "ausbildung"
    display_name = "Ausbildung.de"

    async def search(self, keyword: str) -> Sequence[JobListing]:
        query = keyword.strip()
        if not query:
            return []

        html = await self._fetch_search_page(query)
        if not html:
            return []

        payload = self._extract_search_payload(html)
        if not payload:
            print("Ausbildung search: could not parse embedded payload.")
            return []

        hits = (
            payload.get("searchResults", {})
            .get("hits", {})
            .get("primary", [])
        )

        listings: list[JobListing] = []
        for hit in hits[:MAX_RESULTS]:
            listing = self._build_listing(hit, query)
            if listing:
                listings.append(listing)

        print(f"Ausbildung search returned {len(listings)} result(s).")
        return listings

    async def _fetch_search_page(self, keyword: str) -> str | None:
        params = {"q": keyword}
        try:
            async with httpx.AsyncClient(headers=HTTP_HEADERS, timeout=30.0) as client:
                response = await client.get(SEARCH_URL, params=params)
                response.raise_for_status()
                return response.text
        except httpx.HTTPError as exc:
            print(f"Ausbildung search HTTP error: {exc}")
            return None

    def _extract_search_payload(self, html: str) -> dict[str, Any] | None:
        soup = BeautifulSoup(html, "html.parser")
        for script in soup.find_all("script"):
            content = script.string or script.text
            if not content or "searchResults" not in content:
                continue
            match = SCRIPT_PATTERN.search(content)
            if not match:
                continue
            encoded = match.group(1)
            try:
                decoded = json.loads(f'"{encoded}"')
            except json.JSONDecodeError:
                continue

            start = decoded.find(JSON_START_MARKER)
            if start == -1:
                continue

            payload = self._extract_balanced_json(decoded, start)
            if not payload:
                continue
            try:
                return json.loads(payload)
            except json.JSONDecodeError:
                continue
        return None

    def _extract_balanced_json(self, text: str, start: int) -> str | None:
        brace = 0
        idx = start
        while idx < len(text):
            char = text[idx]
            if char == "{":
                brace += 1
            elif char == "}":
                brace -= 1
                if brace == 0:
                    return text[start : idx + 1]
            idx += 1
        return None

    def _build_listing(self, hit: dict[str, Any], keyword: str) -> JobListing | None:
        vacancy = hit.get("vacancyData") or {}
        cluster = hit.get("jobPostingClusterData") or {}
        title = vacancy.get("title")
        slug = vacancy.get("slug")
        if not title or not slug:
            return None

        company = vacancy.get("corporationName") or vacancy.get("subsidiaryName")
        raw_location = vacancy.get("location")
        zone, is_german = infer_german_zone(raw_location)
        if raw_location and not is_german:
            return None
        location = compose_location(raw_location, zone)
        posted_at = self._parse_iso(cluster.get("createdAt"))

        description_parts = []
        profession = vacancy.get("professionTitle")
        apprenticeship = vacancy.get("apprenticeshipType")
        if profession:
            description_parts.append(profession)
        if apprenticeship:
            description_parts.append(apprenticeship.replace("-", " "))
        description = " · ".join(description_parts) or None

        apply_url = JOB_URL_TEMPLATE.format(slug=slug)
        vacancy_id = vacancy.get("vacancyPublicId") or slug
        contact_email = self._extract_contact_email(vacancy, cluster)
        if not contact_email:
            contact_email = self._fetch_contact_email_from_page(apply_url)
        metadata = {
            "vacancy_id": vacancy.get("vacancyPublicId", ""),
            "subsidiary": vacancy.get("subsidiaryName", ""),
            "application": vacancy.get("applicationOptions", ""),
            "keyword": keyword,
            "contact_email": contact_email or "",
        }
        metadata = {k: v for k, v in metadata.items() if v}

        return JobListing(
            id=vacancy_id,
            title=title,
            company=company or "Unbekannt",
            location=location,
            description=description,
            requirements=[],
            source=self.slug,
            apply_url=apply_url,
            posted_at=posted_at,
            salary=None,
            metadata=metadata,
        )

    def _extract_contact_email(self, vacancy: dict[str, Any], cluster: dict[str, Any]) -> str | None:
        candidates = [vacancy, cluster]
        for payload in candidates:
            for key, value in payload.items():
                if not isinstance(value, str):
                    continue
                if "@" in value and "email" in key.lower():
                    return value.strip()
        # generic scan for any email-like string
        for payload in candidates:
            for key, value in payload.items():
                if not isinstance(value, str):
                    continue
                if "@" in value and "." in value:
                    return value.strip()
        return None

    def _fetch_contact_email_from_page(self, url: str) -> str | None:
        try:
            resp = httpx.get(url, headers=HTTP_HEADERS, timeout=10.0)
            resp.raise_for_status()
            email_pattern = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.IGNORECASE)
            match = email_pattern.search(resp.text)
            if match:
                return match.group(0).strip()
        except httpx.HTTPError:
            return None
        return None

    def _parse_iso(self, iso_value: str | None) -> datetime | None:
        if not iso_value:
            return None
        try:
            cleaned = iso_value.replace("Z", "+00:00")
            return datetime.fromisoformat(cleaned)
        except ValueError:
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
            return ConnectorAuthResult.failed(message="Email and password are required")

        browser = None
        browser_context = None
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    headless=context.headless,
                    args=CHROMIUM_LAUNCH_ARGS,
                )
                browser_context = await browser.new_context(
                    viewport=DEFAULT_VIEWPORT,
                    locale="de-DE",
                    user_agent=USER_AGENT,
                )
                await browser_context.set_extra_http_headers({"Accept-Language": ACCEPT_LANGUAGE_HEADER})

                page = await browser_context.new_page()
                await page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
                await self._accept_cookies(page)
                if not await self._open_login_form(page):
                    return ConnectorAuthResult.failed(message="Could not open Ausbildung login form")
                if not await self._fill_input(page, EMAIL_INPUT_SELECTORS, username):
                    return ConnectorAuthResult.failed(message="Could not locate email field")
                if not await self._fill_input(page, PASSWORD_INPUT_SELECTORS, password):
                    return ConnectorAuthResult.failed(message="Could not locate password field")
                await self._acknowledge_terms(page)
                if not await self._click_selector(page, SUBMIT_SELECTORS):
                    if not await self._submit_login_form(page):
                        return ConnectorAuthResult.failed(message="Could not submit Ausbildung login form")

                success = await self._wait_for_login_success(browser_context, timeout=90)
                if not success:
                    error = await self._extract_login_error(page)
                    return ConnectorAuthResult.failed(message=error or "Invalid Ausbildung credentials")

                profile_name = await self._fetch_profile_name(browser_context) or username
                raw_state = await browser_context.storage_state()
                session_state = self._coerce_storage_state(raw_state)
                return ConnectorAuthResult.ok(profile_name=profile_name, session_state=session_state)
        except PlaywrightTimeoutError as exc:
            return ConnectorAuthResult.failed(message=f"Login timed out: {exc}")
        except PlaywrightError as exc:
            return ConnectorAuthResult.failed(message=f"Playwright error: {exc}")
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

    async def authenticate_with_google(
        self,
        *,
        context: ConnectorContext,
    ) -> ConnectorAuthResult:
        browser = None
        browser_context = None
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    headless=context.headless,
                    args=CHROMIUM_LAUNCH_ARGS,
                )
                browser_context = await browser.new_context(
                    viewport=DEFAULT_VIEWPORT,
                    locale="de-DE",
                    user_agent=USER_AGENT,
                )
                await browser_context.set_extra_http_headers({"Accept-Language": ACCEPT_LANGUAGE_HEADER})

                page = await browser_context.new_page()
                await page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
                await self._accept_cookies(page)
                if not await self._open_login_form(page):
                    return ConnectorAuthResult.failed(message="Could not open Ausbildung login form")
                if not await self._click_selector(page, (GOOGLE_LOGIN_SELECTOR,)):
                    return ConnectorAuthResult.failed(message="Google login is not available right now")

                try:
                    await page.wait_for_event("popup", timeout=15000)
                except PlaywrightError:
                    # Google flow may reuse same tab.
                    pass

                success = await self._wait_for_login_success(browser_context, timeout=240)
                if not success:
                    return ConnectorAuthResult.failed(
                        message=(
                            "Complete the Google window sign-in and confirm any prompts, then retry the connection."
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

    async def authenticate_manually(
        self,
        *,
        context: ConnectorContext,
    ) -> ConnectorAuthResult:
        browser = None
        browser_context = None
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    headless=context.headless,
                    args=CHROMIUM_LAUNCH_ARGS,
                )
                browser_context = await browser.new_context(
                    viewport=DEFAULT_VIEWPORT,
                    locale="de-DE",
                    user_agent=USER_AGENT,
                )
                await browser_context.set_extra_http_headers({"Accept-Language": ACCEPT_LANGUAGE_HEADER})

                page = await browser_context.new_page()
                await page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
                await self._accept_cookies(page)
                try:
                    await self._open_login_form(page)
                except PlaywrightError:
                    pass
                try:
                    await page.bring_to_front()
                except PlaywrightError:
                    pass

                success = await self._wait_for_login_success(
                    browser_context,
                    timeout=MANUAL_LOGIN_TIMEOUT,
                )
                if not success:
                    return ConnectorAuthResult.failed(
                        message=(
                            "Browser login not detected. Finish authentication in the opened window and retry."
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

    async def _accept_cookies(self, page) -> None:
        for selector in COOKIE_ACCEPT_SELECTORS:
            try:
                locator = page.locator(selector)
                if await locator.count():
                    await locator.first.click()
                    await page.wait_for_timeout(300)
                    return
            except PlaywrightError:
                continue

    async def _open_login_form(self, page) -> bool:
        clicked = False
        try:
            await page.wait_for_load_state("networkidle", timeout=20000)
        except PlaywrightError:
            pass
        for selector in LOGIN_TRIGGER_SELECTORS:
            try:
                locator = page.locator(selector)
                if await locator.count():
                    await locator.first.click()
                    await page.wait_for_timeout(300)
                    clicked = True
                    break
            except PlaywrightError:
                continue
        if not clicked:
            try:
                await page.evaluate(
                    "() => {\n"
                    "  const navLink = document.querySelector('#navigation__login-link');\n"
                    "  if (navLink) navLink.click();\n"
                    "  const trigger = document.querySelector('.js-open_login_modal') || document.querySelector('.js-open_register_modal');\n"
                    "  if (trigger) trigger.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));\n"
                    "}"
                )
                await page.wait_for_timeout(300)
            except PlaywrightError:
                pass
        try:
            switch = page.locator(LOGIN_SWITCH_SELECTOR)
            if await switch.count():
                await switch.first.click()
        except PlaywrightError:
            pass
        try:
            await page.wait_for_selector(LOGIN_MODAL_SELECTOR, state="visible", timeout=20000)
            return True
        except PlaywrightTimeoutError:
            return False

    async def _fill_input(self, page, selectors: Sequence[str], value: str) -> bool:
        for selector in selectors:
            locator = page.locator(selector)
            if not await locator.count():
                continue
            try:
                await locator.first.fill(value)
                return True
            except PlaywrightError:
                continue
        return False

    async def _click_selector(self, page, selectors: Sequence[str]) -> bool:
        for selector in selectors:
            try:
                locator = page.locator(selector)
                if not await locator.count():
                    continue
                handle = locator.first
                try:
                    await handle.scroll_into_view_if_needed()
                except PlaywrightError:
                    pass
                try:
                    await handle.wait_for(state="visible", timeout=5000)
                except PlaywrightTimeoutError:
                    pass
                await handle.click()
                return True
            except PlaywrightError:
                continue
        return False

    async def _submit_login_form(self, page) -> bool:
        try:
            submitted = await page.evaluate(
                "selector => {\n"
                "  const modal = document.querySelector(selector);\n"
                "  if (!modal) return false;\n"
                "  const triggers = modal.querySelectorAll(\"button[type=\\\"submit\\\"], input[type=\\\"submit\\\"], .js-modal__submit--login\");\n"
                "  if (triggers.length) {\n"
                "    triggers[0].click();\n"
                "    return true;\n"
                "  }\n"
                "  const form = modal.querySelector('form');\n"
                "  if (form) {\n"
                "    if (typeof form.requestSubmit === 'function') {\n"
                "      form.requestSubmit();\n"
                "    } else {\n"
                "      form.submit();\n"
                "    }\n"
                "    return true;\n"
                "  }\n"
                "  return false;\n"
                "}",
                LOGIN_MODAL_SELECTOR,
            )
            if submitted:
                await page.wait_for_timeout(200)
                return True
        except PlaywrightError:
            pass
        try:
            await page.keyboard.press("Enter")
            await page.wait_for_timeout(200)
            return True
        except PlaywrightError:
            return False

    async def _acknowledge_terms(self, page) -> None:
        try:
            checkbox = page.locator(ACK_CHECKBOX_SELECTOR)
            if not await checkbox.count():
                return
            try:
                if await checkbox.first.is_checked():
                    return
            except PlaywrightError:
                pass
            await page.evaluate(
                "selector => {\n"
                "  const node = document.querySelector(selector);\n"
                "  if (node) { node.checked = true; node.dispatchEvent(new Event('change', { bubbles: true })); }\n"
                "}",
                ACK_CHECKBOX_SELECTOR,
            )
        except PlaywrightError:
            pass

    async def _wait_for_login_success(self, context: BrowserContext, *, timeout: int) -> bool:
        page = context.pages[0] if context.pages else await context.new_page()
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            try:
                if await page.locator(LOGGED_IN_INDICATOR).count():
                    return True
                logged_out = page.locator(LOGGED_OUT_SELECTOR)
                if await logged_out.count() == 0 and not await page.locator(LOGIN_MODAL_SELECTOR).count():
                    return True
            except PlaywrightError:
                pass
            error = await self._extract_login_error(page)
            if error:
                return False
            await asyncio.sleep(1.5)
        return False

    async def _extract_login_error(self, page) -> str | None:
        for selector in LOGIN_ERROR_SELECTORS:
            try:
                locator = page.locator(selector)
                if await locator.count():
                    text = await locator.first.inner_text()
                    if text:
                        cleaned = text.strip()
                        if cleaned:
                            return cleaned
            except PlaywrightError:
                continue
        return None

    async def _fetch_profile_name(self, context: BrowserContext) -> str | None:
        page = await context.new_page()
        try:
            await page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
            return await self._extract_profile_name(page)
        except PlaywrightError:
            return None
        finally:
            if not page.is_closed():
                await page.close()

    async def _extract_profile_name(self, page) -> str | None:
        for selector in PROFILE_NAME_SELECTORS:
            try:
                locator = page.locator(selector)
                if await locator.count():
                    text = await locator.first.inner_text()
                    if text:
                        cleaned = text.strip()
                        if cleaned:
                            return cleaned
            except PlaywrightError:
                continue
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
