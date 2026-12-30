"""Optional Chromium transport. Imported only when browser fallback is requested."""

from __future__ import annotations

from playwright.async_api import Error, Route, async_playwright

from naive_backlink.engine import CrawlEngine, Document, FetchError


class Crawler(CrawlEngine):
    """Render one page at a time, returning navigation redirects to the engine."""

    _redirect: str | None = None
    _failure: str | None = None

    async def __aenter__(self) -> Crawler:
        self._playwright = await async_playwright().start()
        try:
            self._browser = await self._playwright.chromium.launch()
            self._page = await self._browser.new_page(
                user_agent=self.config["user_agent"], service_workers="block"
            )
            self._page.set_default_timeout(self.config["timeout"] * 1000)
            await self._page.route("**/*", self._intercept)
            self.config = {**self.config, "max_global_concurrency": 1}
        except Error as exc:
            await self._playwright.stop()
            raise FetchError(
                f"Cannot start Chromium. Run playwright install chromium. {exc}"
            ) from exc
        return self

    async def __aexit__(self, *_exc) -> None:
        try:
            await self._browser.close()
        finally:
            await self._playwright.stop()

    async def _intercept(self, route: Route) -> None:
        """Let the engine authorize each top-level HTTP redirect before navigation."""
        request = route.request
        if (
            not request.is_navigation_request()
            or request.frame != self._page.main_frame
        ):
            await route.continue_()
            return
        try:
            response = await route.fetch(
                max_redirects=0, timeout=self.config["timeout"] * 1000
            )
            try:
                if 300 <= response.status < 400 and "location" in response.headers:
                    self._redirect = response.headers["location"]
                    # Complete the navigation locally. Aborting races Chromium's
                    # error page against the next, policy-approved navigation.
                    await route.fulfill(status=200, content_type="text/html", body="")
                else:
                    await route.fulfill(response=response)
            finally:
                await response.dispose()
        except Error as exc:
            self._failure = str(exc)
            await route.abort()

    async def fetch_once(self, url: str) -> Document | None:
        self._redirect = None
        self._failure = None
        try:
            response = await self._page.goto(url, wait_until="domcontentloaded")
            if self._redirect is not None:
                return Document(url, redirect=self._redirect)
            if response is None or response.status >= 400:
                raise FetchError(
                    f"HTTP {response.status}" if response else "No response"
                )
            if "text/html" not in response.headers.get("content-type", "").lower():
                return None
            html = await self._page.content()
            limit = self.config["max_content_bytes"]
            if len(html.encode()) > limit:
                raise FetchError(f"Rendered content exceeds {limit} bytes")
            return Document(self._page.url, html)
        except Error as exc:
            if self._redirect is not None:
                return Document(url, redirect=self._redirect)
            raise FetchError(self._failure or str(exc)) from exc
