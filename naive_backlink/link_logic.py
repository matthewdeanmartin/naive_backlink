# naive_backlink/link_logic.py
from __future__ import annotations

import fnmatch
import os
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from naive_backlink.models import EvidenceRecord, LinkDetails, URLContext
from naive_backlink.platforms import (
    canonical_page,
    github_login,
    project_url,
    pypi_endpoint,
)


@lru_cache(maxsize=1)
def domain_extractor():
    """Only the domains extra needs the bundled public suffix data."""
    try:
        from tldextract import TLDExtract
    except ImportError as exc:
        raise ValueError(
            "Install naive-backlink[domains] to use registrable domains"
        ) from exc
    return TLDExtract(suffix_list_urls=(), cache_dir=None)


SameDomainPolicy = Literal["follow", "no-self-domain", "no-self-domain-or-subdomain"]


EXTENSION_DENYLIST = {
    # images
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".bmp",
    ".ico",
    ".svg",
    ".avif",
    # video/audio
    ".mp4",
    ".m4v",
    ".mov",
    ".webm",
    ".ogg",
    ".ogv",
    ".mp3",
    ".wav",
    ".flac",
    ".aac",
    # docs/binaries/archives
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".tgz",
    ".bz2",
    ".xz",
    ".7z",
    ".rar",
    ".exe",
    ".msi",
    ".dmg",
    ".iso",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    # styles/scripts (rarely identity pages)
    ".css",
    ".js",
    ".mjs",
    ".map",
}

# rel values that indicate assets, not pages
NON_HTML_REL = {
    "icon",
    "shortcut icon",
    "apple-touch-icon",
    "mask-icon",
    "manifest",
    "preload",
    "prefetch",
    "dns-prefetch",
    "modulepreload",
    "stylesheet",  # we don't crawl CSS
}


ALLOWED_SCHEMES = {"http", "https"}


def _path_ext(u: str) -> str:
    try:
        p = urlparse(u)
        # strip query/fragment; use os.path splitext on the path
        _, ext = os.path.splitext(p.path.lower())
        return ext
    except ValueError:
        return ""


def is_probably_html_url(u: str) -> bool:
    """
    Heuristic: http/https AND path extension NOT in a denylist.
    Allows extensionless paths and 'clean URLs'. Blocks obvious assets (png, ico, etc.).
    """
    if not is_fetchable_url(u):
        return False
    ext = _path_ext(u)
    if ext and ext in EXTENSION_DENYLIST:
        return pypi_endpoint(u) is not None
    return True


def _rel_list(tag: Tag) -> list[str]:
    rel = tag.get("rel", None)
    if not rel:
        return []
    tokens = rel.split() if isinstance(rel, str) else rel
    return [r.strip().lower() for r in tokens if isinstance(r, str)]


def _is_asset_rel(tag: Tag) -> bool:
    rels = set(_rel_list(tag))
    # treat any intersection as asset-ish
    return any(r in NON_HTML_REL for r in rels)


def is_fetchable_url(u: str) -> bool:
    """Require a valid HTTP(S) authority without embedded credentials."""
    try:
        parts = urlparse(u)
        return (
            parts.scheme in ALLOWED_SCHEMES
            and bool(parts.hostname)
            and not any(c.isspace() for c in parts.netloc)
            and parts.username is None
            and parts.port != 0
            and chr(92) not in parts.netloc
        )
    except ValueError:
        return False


def input_url(value: str) -> str:
    """Accept bare hostnames only at the user input boundary."""
    value = value.strip()
    if value.startswith("pypi:"):
        return project_url(value[5:])
    if "://" not in value and not value.startswith("/"):
        value = "https://" + value
    if not is_fetchable_url(value):
        raise ValueError(f"Expected an HTTP(S) URL or hostname, got {value!r}")
    return canonical_page(value.split("#", 1)[0])


@dataclass(frozen=True)
class LogicConfig:
    """Policy shared by both transports."""

    max_outlinks: int
    trusted_domains: list[str]
    same_domain_policy: SameDomainPolicy = "no-self-domain"
    # Optional: if True and tldextract is installed, use registrable domain to
    # decide subdomain relationships; otherwise fall back to naive suffix match.
    use_registrable_domain: bool = False
    # Lists
    blacklist_patterns: list[str] | None = None
    whitelist_patterns: list[str] | None = None
    # Modes
    only_whitelist: bool = False


def _match_url_against_patterns(u: str, patterns: list[str]) -> bool:
    """Match the hostname separately so a wildcard never consumes a URL path."""
    parsed = urlparse(normalize_url(u))
    host = (parsed.hostname or "").rstrip(".")
    path = parsed.path.lower().lstrip("/")
    for pattern in patterns:
        domain, sep, glob = pattern.lower().strip().partition("/")
        if host and fnmatch.fnmatchcase(host, domain):
            if not sep or any(
                fnmatch.fnmatchcase(item, glob) for item in (path, path + "/")
            ):
                return True
    return False


def is_blacklisted(u: str, cfg: LogicConfig) -> bool:
    """Uses the generic matcher against the blacklist."""
    return _match_url_against_patterns(u, cfg.blacklist_patterns or [])


def is_whitelisted(u: str, cfg: LogicConfig) -> bool:
    """Uses the generic matcher against the whitelist."""
    return _match_url_against_patterns(u, cfg.whitelist_patterns or [])


# ---------- URL helpers ----------


def normalize_url(url: str) -> str:
    """
    Normalize scheme/netloc to lowercase, drop fragment, and trim trailing slash.
    - Trim trailing "/" for *any* path, including root ("/").
    - Robust to malformed URLs (returns input on failure).
    """
    try:
        p = urlparse(url)
        # Normalize path:
        # - if root "/", make it empty
        # - else strip a single trailing "/" (but leave "/" inside the path)
        if p.path == "/":
            path = ""
        elif p.path.endswith("/") and len(p.path) > 1:
            path = p.path[:-1]
        else:
            path = p.path

        return p._replace(
            scheme=(p.scheme or "").lower(),
            netloc=(p.netloc or "").lower(),
            path=path,
            fragment="",
        ).geturl()
    except ValueError:
        return url


def _netloc(host_url: str) -> str:
    return (urlparse(host_url).hostname or "").rstrip(".")


def _registrable_domain_or(host: str, fallback_to_host: bool = True) -> str:
    """
    Returns eTLD+1 if tldextract is available and host looks valid.
    Falls back to host (minus a leading 'www.') if not.
    """
    try:
        ext = domain_extractor()(host)
        if ext.domain and ext.suffix:
            return f"{ext.domain}.{ext.suffix}".lower()
    except ValueError:
        pass  # no qa # nosec
    if fallback_to_host:
        return host.removeprefix("www.")
    return host


def _is_same_domain_blocked(candidate: str, origin: str, cfg: LogicConfig) -> bool:
    """
    Decide whether to block candidate based on same-domain policy.
    """
    if cfg.same_domain_policy == "follow":
        return False

    cand = candidate
    orig = origin

    if cfg.same_domain_policy == "no-self-domain":
        return cand == orig

    # "no-self-domain-or-subdomain"
    if cfg.use_registrable_domain:
        c_root = _registrable_domain_or(cand)
        o_root = _registrable_domain_or(orig)
        # block if registrable roots match
        return c_root == o_root
    else:
        # naive: block exact host or any child subdomain of origin host
        return cand == orig or cand.endswith("." + orig)


# ---------- Link extraction & filtering ----------


def extract_href_elements(soup: BeautifulSoup) -> list[Tag]:
    """
    Return all elements with href among the set {<a>, <link>}.
    This supports Mastodon and other sites that expose identity via <link>.
    """
    anchors = soup.find_all("a", href=True)
    links = soup.find_all("link", href=True)
    # Maintain document order as best-effort by concatenation; strict order
    # isn’t required for correctness (we only need presence).
    return list(anchors) + list(links)


def allowed_candidate(url: str, origin_url: str, cfg: LogicConfig) -> bool:
    """Apply the same policies to seeds, discovered links and redirect targets."""
    if not is_probably_html_url(url) or normalize_url(url) == normalize_url(origin_url):
        return False
    if _is_same_domain_blocked(_netloc(url), _netloc(origin_url), cfg):
        return False
    if cfg.only_whitelist:
        if _netloc(url) in ("github.com", "www.github.com") and not github_login(url):
            return False
        return is_whitelisted(url, cfg)
    return not is_blacklisted(url, cfg)


def resolve_href(base: str, el: Tag) -> str | None:
    """One malformed link should not lose an entire page."""
    href = el.get("href")
    if not isinstance(href, str) or not href or _is_asset_rel(el):
        return None
    try:
        resolved = urljoin(base, href).split("#", 1)[0]
    except ValueError:
        return None
    return canonical_page(resolved) if is_fetchable_url(resolved) else None


def queue_candidates_from_origin(
    current_url: str,
    origin_url: str,
    elements: Iterable[Tag],
    cfg: LogicConfig,
    already_queued: Iterable[str],
    visited: Iterable[str],
) -> list[str]:
    """Use normalized keys for deduplication, preserving slashes for requests."""
    out: list[str] = []
    known = set(already_queued) | set(visited)
    for el in elements:
        resolved = resolve_href(current_url, el)
        if not resolved or not allowed_candidate(resolved, origin_url, cfg):
            continue
        key = normalize_url(resolved)
        if key not in known:
            known.add(key)
            out.append(resolved)
            if len(out) >= cfg.max_outlinks:
                break
    return out


def queue_candidates_from_pivot(
    current_url: str,
    pivot_url: str,
    origin_url: str,
    elements: Iterable[Tag],
    cfg: LogicConfig,
    already_queued: Iterable[str],
    visited: Iterable[str],
) -> list[str]:
    """Policy is relative to the original page, including at later hops."""
    return queue_candidates_from_origin(
        current_url,
        origin_url,
        elements,
        cfg,
        already_queued,
        set(visited) | {normalize_url(pivot_url)},
    )


def detect_backlink_element(
    current_url: str,
    origin_url: str,
    elements: Iterable[Tag],
    aliases: Iterable[str] = (),
) -> Tag | None:
    """Prefer a rel=me link to any plain link, regardless of document order."""
    targets = {normalize_url(origin_url), *map(normalize_url, aliases)}
    weak = None
    for el in elements:
        resolved = resolve_href(current_url, el)
        if resolved and normalize_url(resolved) in targets:
            if "me" in _rel_list(el):
                return el
            if weak is None:
                weak = el
    return weak


def classify_backlink(
    tag: Tag, source_url: str, cfg: LogicConfig
) -> tuple[str, str, bool]:
    """
    Returns (kind, classification, trusted_surface).
    - classification: 'strong' iff rel~="me" (works for both <a> and <link>)
    - kind: 'rel-me' when strong, otherwise 'backlink'
    - trusted_surface: exact domain or a child domain
    """
    rel = _rel_list(tag)
    is_strong = "me" in rel
    kind = "rel-me" if is_strong else "backlink"
    classification = "strong" if is_strong else "weak"

    source_domain = _netloc(source_url)
    trusted_surface = any(
        source_domain.endswith("." + domain.removeprefix("*."))
        or source_domain == domain
        for entry in cfg.trusted_domains
        if (domain := entry.lower().strip().rstrip("."))
    )
    return kind, classification, trusted_surface


def make_evidence(
    source_url: str,
    origin_url: str,
    hops: int,
    tag: Tag,
    cfg: LogicConfig,
    ordinal: int,
) -> EvidenceRecord:
    kind, classification, trusted_surface = classify_backlink(tag, source_url, cfg)
    rel_vals = _rel_list(tag)
    return EvidenceRecord(
        id=f"e-backlink-{ordinal}",
        kind=kind,  # type: ignore[arg-type]
        source=URLContext(url=normalize_url(origin_url), context="origin-page"),
        target=URLContext(url=normalize_url(source_url), context="candidate-page"),
        link=LinkDetails(
            html=str(tag),
            href=str(tag.get("href", "")),
            rel=rel_vals,
            nofollow=(
                "nofollow" in rel_vals
            ),  # applies if present on either <a> or <link>
        ),
        classification=classification,  # type: ignore[arg-type]
        hops=hops,
        trusted_surface=trusted_surface,
        path=[normalize_url(origin_url), normalize_url(source_url)],
    )
