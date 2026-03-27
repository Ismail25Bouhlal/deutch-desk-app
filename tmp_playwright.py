import asyncio
from playwright.async_api import async_playwright

async def main() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=False, args=["--disable-blink-features=AutomationControlled"])
        context = await browser.new_context()
        page = await context.new_page()
        await page.goto("https://de.jooble.org/SearchResult?ukw=python%20entwickler", wait_until="domcontentloaded")
        try:
            await page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        content = await page.content()
        with open("jooble_sample.html", "w", encoding="utf-8") as fh:
            fh.write(content)
        await browser.close()

asyncio.run(main())
