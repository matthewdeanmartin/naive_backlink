# naive_backlink/api.py
# The primary, programmer-facing API for the library.

from __future__ import annotations

import logging
from collections.abc import Callable

from naive_backlink.config import load_config, validate_config
from naive_backlink.crawler import Crawler as HttpxCrawler
from naive_backlink.engine import FetchError
from naive_backlink.link_logic import input_url
from naive_backlink.models import Result
from naive_backlink.scoring import calculate_score

log = logging.getLogger(__name__)


async def crawl_and_score(
    origin_url: str,
    *,
    seed_urls: list[str] | None = None,
    trusted_overrides: list[str] | None = None,
    blacklist_overrides: list[str] | None = None,
    whitelist_overrides: list[str] | None = None,
    max_hops: int | None = None,
    only_whitelist: bool | None = None,
    only_rel_me: bool | None = None,
    max_outlinks: int | None = None,
    timeout: float | None = None,
    use_playwright_as_fallback: bool | None = None,
    cache_enabled: bool | None = None,
    refresh: bool | None = None,
    progress: Callable[[str], None] | None = None,
) -> Result:
    """
    The main API function. Orchestrates the crawling and scoring process.

    Args:
        origin_url: The starting URL to verify.
        seed_urls: A pre-scraped list of candidate URLs to check.
        trusted_overrides: A list of domains to add to the trusted list.
        blacklist_overrides: A list of domains to add to the blacklist.
        whitelist_overrides: A list of domains to add to the whitelist.
        max_hops: Override the default maximum number of hops.
        only_whitelist: If True, only crawl URLs in the whitelist.
        only_rel_me: If True, only count rel="me" links as evidence.

        max_outlinks: Maximum distinct outbound candidates per page.
        timeout: Positive request timeout in seconds.
        use_playwright_as_fallback: Render pages if HTTP found no evidence.
        cache_enabled: Enable or disable HTTP cache reads and writes.
        progress: Receive activity messages on the event loop.
        refresh: Bypass cached responses and store fresh successful HTML.

    Returns:
        A Result object containing the score, label, and evidence.
    """
    origin_url = input_url(origin_url)
    config = load_config()
    for key, value in {
        "max_hops": max_hops,
        "max_outlinks": max_outlinks,
        "timeout": timeout,
        "only_whitelist": only_whitelist,
        "only_rel_me": only_rel_me,
        "use_playwright_as_fallback": use_playwright_as_fallback,
    }.items():
        if value is not None:
            config[key] = value
    if cache_enabled is not None:
        config["cache"]["enabled"] = cache_enabled
    if refresh is not None:
        config["cache"]["refresh"] = refresh
    config["trusted"].extend(trusted_overrides or [])
    config["blacklist"].extend(blacklist_overrides or [])
    config["whitelist"].extend(whitelist_overrides or [])
    validate_config(config)
    config["_progress"] = progress

    log.info("Checking %s with HTTP", origin_url)
    async with HttpxCrawler(origin_url, config, seed_urls) as crawler:
        await crawler.crawl()
        evidence, errors = crawler.get_results()
        pages = crawler.pages
    if not evidence and config["use_playwright_as_fallback"]:
        log.info("Trying Chromium after finding no HTTP evidence")
        try:
            from naive_backlink.playwright_crawler import Crawler as PlaywrightCrawler

            async with PlaywrightCrawler(origin_url, config, seed_urls) as browser:
                await browser.crawl()
                evidence, browser_errors = browser.get_results()
                errors.extend(browser_errors)
                pages.extend(browser.pages)
        except ImportError:
            errors.append(
                "Install naive-backlink[browser] and run playwright install chromium"
            )
        except FetchError as exc:
            errors.append(str(exc))

    score, label = calculate_score(evidence)
    return Result(origin_url, score, label, evidence, errors, pages)
