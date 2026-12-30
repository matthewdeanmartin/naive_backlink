"""Streaming HTTP transport with an optional on-disk HTML cache."""

from __future__ import annotations

import logging
from urllib.parse import urljoin

import httpx2

from naive_backlink.cache import CacheConfig, FileCache
from naive_backlink.engine import CrawlEngine, Document, FetchError
from naive_backlink.platforms import project_links, pypi_endpoint

log = logging.getLogger(__name__)


class Crawler(CrawlEngine):
    """Fetch static HTML. The shared traversal checks each redirect destination."""

    async def __aenter__(self) -> Crawler:
        settings = self.config["cache"]
        self._cache = FileCache(
            CacheConfig(
                enabled=settings["enabled"],
                directory=settings["directory"],
                expire_seconds=settings["expire_seconds"],
            )
        )
        self._client = httpx2.AsyncClient(
            follow_redirects=False,
            timeout=self.config["timeout"],
            headers={"User-Agent": self.config["user_agent"]},
        )
        return self

    async def __aexit__(self, *_exc) -> None:
        try:
            await self._client.aclose()
        finally:
            self._cache.close()

    async def fetch_once(self, url: str) -> Document | None:
        endpoint = pypi_endpoint(url)
        request_url = endpoint or url
        expected = "application/json" if endpoint else "text/html"
        limit = self.config["max_content_bytes"]
        if not self.config["cache"]["refresh"]:
            hit = self._cache.get(request_url)
            if (
                hit
                and hit.get("status") == 200
                and hit.get("final_url") == request_url
                and hit.get("content_type", "").startswith(expected)
                and hit.get("size", len(hit["text"].encode())) <= limit
            ):
                log.info("Cache hit for %s", url)
                if endpoint:
                    return Document(url, metadata=project_links(hit["text"]))
                return Document(url, hit["text"])
        try:
            async with self._client.stream("GET", request_url) as response:
                if response.has_redirect_location:
                    return Document(
                        url, redirect=urljoin(request_url, response.headers["location"])
                    )
                response.raise_for_status()
                content_type = response.headers.get("content-type", "").lower()
                if (
                    response.status_code != 200
                    or content_type.partition(";")[0].strip() != expected
                ):
                    if endpoint:
                        raise FetchError(f"Expected PyPI JSON from {endpoint}")
                    return None
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(body) + len(chunk) > limit:
                        raise FetchError(f"Content exceeds {limit} bytes")
                    body.extend(chunk)
                text = httpx2.Response(
                    200, content=bytes(body), headers={"content-type": content_type}
                ).text
        except (httpx2.HTTPError, httpx2.InvalidURL) as exc:
            raise FetchError(str(exc)) from exc
        metadata = project_links(text) if endpoint else None
        self._cache.set_html_ok(
            request_url,
            final_url=request_url,
            status=200,
            headers={"content-type": content_type},
            text=text,
            content_type=content_type,
            size=len(body),
        )
        return Document(url, "" if endpoint else text, metadata=metadata)
