"""Configuration precedence is defaults, project TOML, then explicit overrides."""

from __future__ import annotations

import math
import tomllib
from copy import deepcopy
from pathlib import Path
from typing import Any

# This is the list of "well-known ID sites" for whitelist mode.
# By default, it's just a few examples. Users can override this
# in their pyproject.toml.
DEFAULT_WHITELIST = [
    "github.com/*",
    "*.github.io/*",
    "gitlab.com/*",
    "*.gitlab.io/*",
    "keybase.io/*",
    "linkedin.com/in/*",
    "twitter.com/*",
    "x.com/*",
    "facebook.com/*",
    "mastodon.social/*",
    "*.m.wikipedia.org/*",
    "*.wikipedia.org/*",
]

# This is the baseline configuration dictionary.
DEFAULT_CONFIG: dict[str, Any] = {
    "use_playwright_as_fallback": False,
    "max_hops": 3,
    "max_global_concurrency": 16,
    "max_redirects": 5,
    "max_outlinks": 50,
    "timeout": 10.0,
    "max_content_bytes": 1_048_576,  # 1 MiB
    "user_agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/108.0.0.0 Safari/537.36"
    ),
    # --- Policy & Mode Settings ---
    "only_whitelist": False,  # If True, ONLY crawl URLs matching the whitelist
    "only_rel_me": False,  # If True, ONLY create evidence for rel="me" links
    "trusted": [],  # Annotates evidence without changing scores
    "whitelist": DEFAULT_WHITELIST,  # Patterns for --only-well-known-id-sites
    # 🔒 Wildcard denylist (fnmatch). Case-insensitive match on host and host+path.
    # This is the default mode (blacklist).
    "blacklist": [
        # Everything under joinmastodon.org (and all its subdomains)
        "joinmastodon.org/*",
        "*.joinmastodon.org/*",
        # GitHub “attractive nuisances” (keep real user/org pages)
        "github.com/sponsors/*",
        "github.com/trending/*",
        "github.com/readme/*",
        "github.com/topics/*",
        "github.com/collections/*",
        "github.com/partners/*",
        "github.com/solutions",
        "github.com/solutions/*",
        "github.com/site",
        "github.com/site/*",
        "github.com/features",
        "github.com/features/*",
        "github.com/enterprise",
        "github.com/enterprise/*",
        "github.com/resources",
        "github.com/resources/*",
        "github.com/marketplace",
        "skills.github.com",
        "*.stackoverflow.co/*",
        "stackoverflow.co",
        "stackoverflow.co/*",
        "stackoverflow.blog*",
        "github.githubassets.com",
        "api.stackexchange.com",
        "data.stackexchange.com",
        "stackoverflow.com/users/signup*",
        # noise?
        "*.forem.com",
        # Sites with strong anti-bot / API blocks
        "twitter.com/*",
        "x.com/*",
        "www.linkedin.com/*",  # HTTP 999, worth reporting but not crawling
        "linkedin.com/*",  # HTTP 999, worth reporting but not crawling
        "reddit.com/*",  # Anti-bot
    ],
    "same_domain_policy": "no-self-domain-or-subdomain",
    "use_registrable_domain": False,
    "cache": {
        "enabled": True,
        "directory": "temp",
        "expire_seconds": 24 * 3600,  # 1 day
        "refresh": False,
    },
}


def validate_config(config: dict[str, Any]) -> None:
    """Reject invalid settings before opening a cache or making requests."""
    for key in (
        "max_hops",
        "max_outlinks",
        "max_redirects",
        "max_global_concurrency",
        "max_content_bytes",
    ):
        minimum = 0 if key in ("max_hops", "max_redirects") else 1
        if type(config[key]) is not int or config[key] < minimum:
            raise ValueError(f"{key} must be an integer >= {minimum}")
    timeout = config["timeout"]
    if type(timeout) not in (float, int) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be positive and finite")
    if config["same_domain_policy"] not in (
        "follow",
        "no-self-domain",
        "no-self-domain-or-subdomain",
    ):
        raise ValueError("Unknown same_domain_policy")
    for key in ("trusted", "whitelist", "blacklist"):
        if not isinstance(config[key], list) or not all(
            isinstance(item, str) for item in config[key]
        ):
            raise ValueError(f"{key} must be a list of strings")
    cache = config["cache"]
    if type(cache["expire_seconds"]) is not int or cache["expire_seconds"] <= 0:
        raise ValueError("cache.expire_seconds must be a positive integer")
    if not isinstance(cache["directory"], str) or not cache["directory"].strip():
        raise ValueError("Specify a cache directory")
    for key, default in DEFAULT_CONFIG.items():
        if isinstance(default, bool) and not isinstance(config[key], bool):
            raise ValueError(f"{key} must be a boolean")
    for key in ("enabled", "refresh"):
        if not isinstance(cache[key], bool):
            raise ValueError(f"cache.{key} must be a boolean")


def load_config(pyproject_path: Path | None = None) -> dict[str, Any]:
    """Read settings in the working directory. Lists in TOML replace defaults."""
    config = deepcopy(DEFAULT_CONFIG)
    path = pyproject_path or Path.cwd() / "pyproject.toml"
    if path.is_file():
        with path.open("rb") as stream:
            settings = tomllib.load(stream).get("tool", {}).get("naive_backlink", {})
        if not isinstance(settings, dict) or not isinstance(
            settings.get("cache", {}), dict
        ):
            raise ValueError("naive_backlink and cache must be TOML tables")
        config["cache"].update(settings.pop("cache", {}))
        config.update(settings)
    validate_config(config)
    return config
