"""Exercise the optional transport without depending on a browser download."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from naive_backlink.config import load_config
from naive_backlink.engine import FetchError

browser = pytest.importorskip("naive_backlink.playwright_crawler")


@pytest.fixture
def page(monkeypatch):
    manager = MagicMock()
    driver = AsyncMock()
    manager.start = AsyncMock(return_value=driver)
    monkeypatch.setattr(browser, "async_playwright", lambda: manager)
    tab = driver.chromium.launch.return_value.new_page.return_value
    tab.set_default_timeout = MagicMock()
    tab.url = "https://b.example/"
    tab.goto.return_value.status = 200
    tab.goto.return_value.headers = {"content-type": "text/html"}
    tab.content.return_value = '<a href="https://a.example" rel="me">A</a>'
    return tab


def test_render_and_limits(page):
    async def check():
        async with browser.Crawler(
            "a.example", load_config(), ["b.example"]
        ) as crawler:
            await crawler.crawl()
            assert crawler.evidence[0].classification == "strong"
            assert crawler.config["max_global_concurrency"] == 1
            page.goto.return_value.status = 500
            with pytest.raises(FetchError, match="500"):
                await crawler.fetch_once(page.url)
            page.goto.return_value.status = 200
            page.goto.return_value.headers = {"content-type": "image/png"}
            assert await crawler.fetch_once(page.url) is None
            page.goto.return_value.headers = {"content-type": "text/html"}
            crawler.config["max_content_bytes"] = 1
            with pytest.raises(FetchError, match="exceeds"):
                await crawler.fetch_once(page.url)

    asyncio.run(check())


def test_intercept_navigation(page):
    async def check():
        async with browser.Crawler("a.example", load_config()) as crawler:
            route = AsyncMock()
            route.request = MagicMock()
            route.request.frame = page.main_frame
            route.request.is_navigation_request.return_value = False
            await crawler._intercept(route)
            route.continue_.assert_awaited_once()
            route.request.is_navigation_request.return_value = True
            response = route.fetch.return_value
            response.status = 200
            await crawler._intercept(route)
            route.fulfill.assert_awaited_once()
            response.status = 302
            response.headers = {"location": "https://elsewhere.example/"}

            async def navigate(*args, **kwargs):
                await crawler._intercept(route)
                return response

            page.goto.side_effect = navigate
            assert (await crawler.fetch_once(page.url)).redirect == response.headers[
                "location"
            ]
            route.abort.assert_not_awaited()

    asyncio.run(check())
