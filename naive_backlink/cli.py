"""Command-line entry points for people, scripts and the occasional foreign state actor."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections.abc import Sequence
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from typing import IO

from naive_backlink import __version__, crawl_and_score
from naive_backlink.cache import CacheConfig, FileCache
from naive_backlink.config import load_config
from naive_backlink.link_logic import input_url
from naive_backlink.platforms import pypi_endpoint
from naive_backlink.ui import render_result

log = logging.getLogger(__name__)


def _load_seed_urls(path: str | None) -> list[str] | None:
    if not path:
        return None
    lines = Path(path).read_text(encoding="utf-8-sig").splitlines()
    seeds = [line.strip() for line in lines if line.strip()]
    if not seeds:
        raise ValueError("The links file contains no URLs")
    return seeds


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="naive_backlink", description="Look for reciprocal links between profiles."
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Log crawl progress to stderr."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    gui = commands.add_parser("gui", help="Open the Tk desktop app.")
    gui.add_argument("url", nargs="?", help="Prefill the origin address.")
    gui.add_argument(
        "--demo", action="store_true", help="Load Alice and Bob's offline example."
    )
    verify = commands.add_parser(
        "verify", help="Print a score and the supporting evidence."
    )
    verify.add_argument(
        "--explain", action="store_true", help="Show the points credited to each link."
    )
    crawl = commands.add_parser("crawl", help="Write a JSON evidence report.")
    crawl.add_argument(
        "--json", metavar="FILE", required=True, help="Output path, or - for stdout."
    )
    for sub in (verify, crawl):
        sub.add_argument("url", help="Origin URL, hostname (HTTPS), or pypi:package.")
        sub.add_argument(
            "--links-file",
            help="Use candidates from a UTF-8 file instead of fetching the origin.",
        )
        sub.add_argument(
            "--max-hops", type=int, help="Maximum link depth, including this depth."
        )
        sub.add_argument(
            "--max-outlinks", type=int, help="Maximum candidates per page."
        )
        sub.add_argument("--timeout", type=float, help="Request timeout in seconds.")
        sub.add_argument(
            "--only-well-known-id-sites",
            action=argparse.BooleanOptionalAction,
            default=None,
            help="Use the configured whitelist for candidates.",
        )
        sub.add_argument(
            "--only-rel-me",
            action=argparse.BooleanOptionalAction,
            default=None,
            help="Count only direct rel=me backlinks.",
        )
        sub.add_argument(
            "--playwright",
            action=argparse.BooleanOptionalAction,
            default=None,
            help="Retry with Chromium if HTTP finds no evidence.",
        )
        cache_mode = sub.add_mutually_exclusive_group()
        cache_mode.add_argument(
            "--no-cache",
            action="store_true",
            help="Bypass all HTTP cache reads and writes.",
        )
        cache_mode.add_argument(
            "--refresh",
            action="store_true",
            help="Fetch fresh HTML and update the cache.",
        )

    cache = commands.add_parser("cache", help="Manage cached HTTP responses.")
    location = cache.add_mutually_exclusive_group()
    location.add_argument("--dir", help="Use this cache directory.")
    location.add_argument(
        "--os-default", action="store_true", help="Use the OS user cache directory."
    )
    actions = cache.add_subparsers(dest="action", required=True)
    actions.add_parser("stats", help="Show entry count, bytes and location.")
    actions.add_parser("clear", help="Remove all entries in the selected cache.")
    actions.add_parser("inspect", help="Show a stored response.").add_argument("url")
    return parser


def _cache_command(args: argparse.Namespace, stdout: IO[str]) -> int:
    directory = args.dir or (
        "os-default" if args.os_default else load_config()["cache"]["directory"]
    )
    with closing(FileCache(CacheConfig(directory=directory))) as cache:
        if args.action == "clear":
            cache.clear_all()
            print(f"Cache cleared at {cache.directory}", file=stdout)
            return 0
        if args.action == "stats":
            data = cache.stats()
        else:
            address = input_url(args.url)
            entry = cache.get(pypi_endpoint(address) or address)
            if entry is None:
                print("Cache miss", file=stdout)
                return 2
            data = entry
        print(json.dumps(data, indent=2), file=stdout)
    return 0


async def async_main(
    argv: Sequence[str] | None = None, stdout: IO[str] | None = None
) -> int:
    """Keep diagnostics off stdout so a JSON stream can be piped."""
    return await _execute(_parser().parse_args(argv), stdout or sys.stdout)


async def _execute(args: argparse.Namespace, stdout: IO[str]) -> int:
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s: %(message)s",
    )
    try:
        if args.command == "gui":
            raise ValueError(
                "Launch the desktop app with main() outside the event loop"
            )
        if args.command == "cache":
            return _cache_command(args, stdout)
        result = await crawl_and_score(
            args.url,
            seed_urls=_load_seed_urls(args.links_file),
            only_whitelist=args.only_well_known_id_sites,
            only_rel_me=args.only_rel_me,
            max_hops=args.max_hops,
            max_outlinks=args.max_outlinks,
            timeout=args.timeout,
            use_playwright_as_fallback=args.playwright,
            cache_enabled=False if args.no_cache else True if args.refresh else None,
            refresh=True if args.refresh else None,
        )
        if args.command == "verify":
            render_result(result, file=stdout, explain=args.explain)
        else:
            report = json.dumps(asdict(result), indent=2)
            if args.json == "-":
                print(report, file=stdout)
            else:
                path = Path(args.json)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(report + "\n", encoding="utf-8")
                print(f"Full evidence report written to {path}", file=stdout)
        if result.evidence:
            return 0
        return 1 if result.errors else 100
    except (OSError, ValueError) as exc:
        log.error("%s", exc)
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    """Run the asynchronous command from a regular shell."""
    args = _parser().parse_args(argv)
    if args.command == "gui":
        try:
            from naive_backlink.gui import launch
        except ImportError:
            log.error(
                "Tk is unavailable. Install Tk support for this Python interpreter."
            )
            return 1
        return launch(args.url, args.demo)
    return asyncio.run(_execute(args, sys.stdout))
