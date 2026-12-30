"""Shared breadth-first traversal for HTTP and rendered HTML."""

from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from naive_backlink.link_logic import (
    LogicConfig,
    _netloc,
    _registrable_domain_or,
    _rel_list,
    allowed_candidate,
    detect_backlink_element,
    domain_extractor,
    extract_href_elements,
    input_url,
    is_probably_html_url,
    make_evidence,
    normalize_url,
    queue_candidates_from_origin,
)
from naive_backlink.models import EvidenceRecord, PageVisit
from naive_backlink.platforms import canonical_page, github_login, profile_links

log = logging.getLogger(__name__)


@dataclass
class Document:
    """A single response. Redirects are followed by the engine."""

    url: str
    html: str = ""
    redirect: str | None = None
    metadata: dict[str, str] | None = None

    @property
    def surface(self) -> str:
        """Report where link information came from."""
        if self.metadata is not None:
            return "PyPI JSON"
        return "GitHub profile" if github_login(self.url) else "HTML"

    def elements(self) -> list[Tag]:
        """Bridge metadata to the same policy and comparison code as HTML."""
        soup = BeautifulSoup(self.html, "html.parser")
        if self.metadata is not None:
            return [
                soup.new_tag("a", href=url, attrs={"field": name})
                for name, url in self.metadata.items()
            ]
        if github_login(self.url):
            return profile_links(soup)
        return extract_href_elements(soup)


@dataclass
class Candidate:
    """A URL may have been linked by several pages in the previous layer."""

    url: str
    parents: list[tuple[str, ...]] = field(default_factory=list)


class FetchError(Exception):
    """A recoverable failure for one URL."""


class CrawlEngine(ABC):
    """Process each depth in discovery order, independently of request timing."""

    def __init__(
        self,
        origin_url: str,
        config: dict[str, Any],
        seed_urls: list[str] | None = None,
    ):
        self.origin_url = input_url(origin_url)
        self.config = config
        self.seed_urls = [input_url(u) for u in seed_urls] if seed_urls else []
        self.policy = LogicConfig(
            max_outlinks=config["max_outlinks"],
            trusted_domains=config["trusted"],
            same_domain_policy=config["same_domain_policy"],
            use_registrable_domain=config["use_registrable_domain"],
            blacklist_patterns=config["blacklist"],
            whitelist_patterns=config["whitelist"],
            only_whitelist=config["only_whitelist"],
        )
        if self.policy.use_registrable_domain:
            domain_extractor()
        self.pages: list[PageVisit] = []
        self.origin = normalize_url(self.origin_url)
        self.aliases: dict[str, set[str]] = defaultdict(set)
        self.visited: set[str] = set()
        self.evidence: list[EvidenceRecord] = []
        self.errors: list[str] = []
        self.locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def progress(self, message: str) -> None:
        """Report progress on the caller's event loop."""
        log.info("%s", message)
        callback = self.config.get("_progress")
        if callback:
            callback(message)

    def _elements(self, page: Document) -> list[Tag]:
        elements = page.elements()
        self.pages.append(PageVisit(page.url, page.surface, "checked", len(elements)))
        self.progress(f"{page.surface}  ·  {len(elements)} links  ·  {page.url}")
        return elements

    @abstractmethod
    async def fetch_once(self, url: str) -> Document | None:
        """Fetch a single response, with automatic redirect following disabled."""

    def allowed(self, url: str) -> bool:
        """Check both the original and final origin when they differ."""
        return allowed_candidate(url, self.origin, self.policy) and (
            self.origin == normalize_url(self.origin_url)
            or allowed_candidate(url, self.origin_url, self.policy)
        )

    async def _fetch(self, url: str, *, root: bool = False) -> Document | None:
        try:
            for step in range(self.config["max_redirects"] + 1):
                if not is_probably_html_url(url) or (
                    not root and not self.allowed(url)
                ):
                    return None
                host = _netloc(url)
                if self.policy.use_registrable_domain:
                    host = _registrable_domain_or(host)
                async with self.locks[host]:
                    self.progress(f"Checking  {url}")
                    page = await self.fetch_once(url)
                if page is None:
                    self.pages.append(PageVisit(url, "HTTP", "skipped"))
                    return None
                if page.redirect is None:
                    if not root and not self.allowed(page.url):
                        return None
                    return page
                if step == self.config["max_redirects"]:
                    raise FetchError("Redirect limit exceeded")
                url = canonical_page(urljoin(url, page.redirect).split("#", 1)[0])
        except (FetchError, ValueError, TimeoutError) as exc:
            self.errors.append(f"{url}: {exc}")
            self.pages.append(PageVisit(url, "Fetch", "error"))
            self.progress(self.errors[-1])
        return None

    def _discover(
        self,
        page: Document,
        elements,
        path: tuple[str, ...],
        pending: dict[str, Candidate],
    ) -> None:
        for url in queue_candidates_from_origin(
            page.url, self.origin, elements, self.policy, (), self.visited
        ):
            if self.allowed(url):
                pending.setdefault(normalize_url(url), Candidate(url)).parents.append(
                    path
                )

    def _record(
        self, page: Document, candidate: Candidate, pending: dict[str, Candidate]
    ) -> None:
        key = normalize_url(page.url)
        if key in self.visited:
            return
        self.visited.add(key)
        elements = self._elements(page)
        tag = detect_backlink_element(
            page.url, self.origin, elements, [self.origin_url]
        )
        parent = candidate.parents[0]
        if tag is None and len(parent) > 1:
            for parent in candidate.parents:
                tag = detect_backlink_element(
                    page.url, parent[-1], elements, self.aliases[parent[-1]]
                )
                if tag is not None:
                    break
        if tag is None or (self.config["only_rel_me"] and "me" not in _rel_list(tag)):
            return
        evidence = make_evidence(
            key, self.origin, len(parent), tag, self.policy, len(self.evidence) + 1
        )
        path = (*parent, key)
        evidence.path = list(path)
        evidence.surface = page.surface
        if page.metadata is not None and evidence.link:
            evidence.link.html = ""
            evidence.link.field_name = str(tag["field"])
        self.progress(f"Backlink  ·  {page.url}")
        if len(parent) > 1:
            evidence.classification = "indirect"
            evidence.kind = "backlink"
            evidence.notes = (
                f"INDIRECT via pivot={parent[-1]} chain={' -> '.join(path)}"
            )
        self.evidence.append(evidence)
        if len(parent) < self.config["max_hops"] and not self.config["only_rel_me"]:
            self._discover(page, elements, path, pending)

    async def _first_layer(self) -> dict[str, Candidate]:
        pending: dict[str, Candidate] = {}
        self.visited.add(self.origin)
        if self.seed_urls:
            for url in self.seed_urls:
                if self.allowed(url):
                    pending[normalize_url(url)] = Candidate(url, [(self.origin,)])
                    if len(pending) >= self.policy.max_outlinks:
                        break
        else:
            page = await self._fetch(self.origin_url, root=True)
            if page:
                self.origin = normalize_url(page.url)
                self.visited.add(self.origin)
                elements = self._elements(page)
                self._discover(page, elements, (self.origin,), pending)
        return pending

    async def crawl(self) -> None:
        """The origin is hop zero. Candidate depth is inclusive."""
        if self.config["max_hops"] == 0:
            return
        pending = await self._first_layer()
        limit = self.config["max_global_concurrency"]
        while pending:
            layer = [item for key, item in pending.items() if key not in self.visited]
            pending = {}
            for start in range(0, len(layer), limit):
                batch = layer[start : start + limit]
                async with asyncio.TaskGroup() as group:
                    tasks = [group.create_task(self._fetch(item.url)) for item in batch]
                for item, task in zip(batch, tasks):
                    page = task.result()
                    if page:
                        self.aliases[normalize_url(page.url)].add(
                            normalize_url(item.url)
                        )
                        self._record(page, item, pending)
                    self.visited.add(normalize_url(item.url))

    def get_results(self) -> tuple[list[EvidenceRecord], list[str]]:
        """Expose collected evidence and recoverable errors."""
        return self.evidence, self.errors
