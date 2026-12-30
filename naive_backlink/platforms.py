"""Recognize project and account pages without giving them extra points."""

from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup, Tag

_NAME = r"[a-zA-Z0-9](?:[a-zA-Z0-9._-]*[a-zA-Z0-9])?"
_VERSION = r"[a-zA-Z0-9][a-zA-Z0-9!+._-]*"
_PROJECT = re.compile(rf"/project/({_NAME})(?:/({_VERSION}))?/?")
_JSON = re.compile(rf"/pypi/({_NAME})(?:/({_VERSION}))?/json/?")
_RESERVED = frozenset(
    """
    about account apps collections contact customer-stories dashboard enterprise
    events explore features gist home issues join login logout marketplace new
    notifications organizations orgs partners pricing pulls readme resources
    search security sessions settings signup site solutions sponsors stars
    team topics trending users
""".split()
)


def project_url(name: str, version: str | None = None) -> str:
    """Use the public project page as the identity, even for JSON inputs."""
    if not re.fullmatch(_NAME, name):
        raise ValueError("Use pypi: followed by a project name")
    slug = re.sub(r"[-_.]+", "-", name).lower()
    return f"https://pypi.org/project/{slug}/" + (f"{version}/" if version else "")


def canonical_page(url: str) -> str:
    """Normalize PyPI spellings and profile aliases without merging repository URLs."""
    parts = urlsplit(url)
    if parts.netloc.lower() in {"pypi.org", "www.pypi.org"}:
        match = _PROJECT.fullmatch(parts.path) or _JSON.fullmatch(parts.path)
        if match:
            return project_url(*match.groups())
    if parts.netloc.lower() in {"github.com", "www.github.com"}:
        login = github_login(url)
        if login:
            return f"https://github.com/{login}"
    return url


def pypi_endpoint(url: str) -> str | None:
    """Select the project or pinned-release JSON endpoint."""
    page = urlsplit(canonical_page(url))
    if page.netloc != "pypi.org":
        return None
    match = _PROJECT.fullmatch(page.path)
    if not match:
        return None
    return (
        "https://pypi.org/pypi/"
        + "/".join(part for part in match.groups() if part)
        + "/json"
    )


def project_links(text: str) -> dict[str, str]:
    """Only use explicit URL fields. Descriptions and distribution files are untrusted noise."""
    payload = json.loads(text)
    info = payload.get("info") if isinstance(payload, dict) else None
    if not isinstance(info, dict):
        raise ValueError("PyPI JSON has no project info object")
    urls = info.get("project_urls") or {}
    if not isinstance(urls, dict):
        raise ValueError("Invalid PyPI project_urls")
    fields = {f"info.project_urls.{label}": url for label, url in urls.items()}
    fields["info.home_page"] = info.get("home_page")
    return {
        label: url.strip()
        for label, url in fields.items()
        if isinstance(url, str)
        and url.strip().lower().startswith(("http://", "https://"))
    }


def github_login(url: str) -> str | None:
    """A one-segment account route is a profile candidate, including organizations."""
    parsed = urlsplit(url)
    if parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        return None
    matched = re.fullmatch(
        r"/([a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?)/?", parsed.path
    )
    if not matched:
        return None
    name = matched[1].lower()
    return name if name not in _RESERVED and "--" not in name else None


def profile_links(soup: BeautifulSoup) -> list[Tag]:
    """Limit GitHub account evidence to profile fields, social links, bio and profile README."""
    return list(
        soup.select(
            '.vcard-details a[href], [itemprop="url"][href], [itemprop="url"] a[href], '
            ".user-profile-bio a[href], .profile-readme a[href], "
            '[data-test-selector="profile-readme"] a[href], [itemprop="sameAs"][href], '
            '[itemprop="sameAs"] a[href], .js-profile-editable-replace a[rel~="me"][href], '
            'link[rel~="me"][href]'
        )
    )
