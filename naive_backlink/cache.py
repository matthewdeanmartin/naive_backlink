# naive_backlink/cache.py
"""
File-backed HTTP response cache.

- Storage: diskcache.Cache (robust, fast, cross-platform).
- Location: dedicated temporary directory, OS user cache or explicit path.
- Scope: successful HTML and PyPI JSON responses.
"""

from __future__ import annotations

import dataclasses
import logging
import os
import stat
import tempfile
from pathlib import Path
from typing import Any

import diskcache
from platformdirs import user_cache_dir as _user_cache_dir

log = logging.getLogger(__name__)


def temporary_directory(app_name: str) -> str:
    """Reuse a private cache between runs. Refuse links or shared POSIX directories."""
    uid = getattr(os, "getuid", lambda: None)()
    name = app_name if uid is None else f"{app_name}-{uid}"
    path = Path(tempfile.gettempdir()) / name
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise OSError(f"Unsafe temporary cache path: {path}")
    if os.name != "nt" and (info.st_uid != uid or info.st_mode & 0o077):
        raise OSError(f"Temporary cache must be private: {path}")
    return str(path)


@dataclasses.dataclass
class CacheConfig:
    enabled: bool = True
    # Either a concrete directory path, or special marker "os-default"
    # for an OS-specific global cache location.
    directory: str = "temp"
    expire_seconds: int = 24 * 3600  # 1 day
    store_errors: bool = False


class FileCache:
    """
    Thin wrapper over diskcache with a tiny, explicit key/value contract.
    Keys: normalized URL strings.
    Values: dict with: final_url, status, headers (lowercased keys), text, content_type.
    """

    def __init__(self, cfg: CacheConfig, app_name: str = "naive_backlink"):
        self.cfg = cfg

        if not cfg.enabled:
            log.debug("Caching not enabled")
            self._cache = None
            self.app_name = app_name
            return

        self._cache = None
        self.app_name = app_name
        self.create_cache_object()

    def create_cache_object(self):
        if self._cache is not None and self._cache.directory:
            return
        directory = self.cfg.directory
        if directory == "temp":
            directory = temporary_directory(self.app_name)
        elif directory == "os-default":
            directory = _user_cache_dir(self.app_name, appauthor=False)

        log.debug("Cache at %s", directory)
        self._cache = diskcache.Cache(directory)
        if self._cache is None:
            raise Exception("create failed.")
        if not self._cache.directory:
            raise Exception("create failed.")

    def close(self) -> None:
        if self._cache is not None:
            self._cache.close()

    # ---- Introspection helpers ---------------------------------------------

    @property
    def directory(self) -> str | None:
        """Returns the absolute cache directory path if available."""
        if self._cache is None or not self._cache.directory:
            return None
        return str(self._cache.directory)

    def _dir_size_bytes(self) -> int:
        d = self.directory
        if not d:
            return 0
        total = 0
        path = Path(d)
        if not path.exists():
            return 0
        for p in path.rglob("*"):
            # skip broken links just in case
            try:
                if p.is_file():
                    total += p.stat().st_size
            except OSError:
                continue
        return total

    def stats(self) -> dict[str, int | str]:
        """
        Returns a simple stats dict:
            - items: number of keys in cache
            - bytes: on-disk size in bytes (recursive directory walk)
            - directory: absolute directory path
        """
        if self._cache is None or not self._cache.directory:
            return {"items": 0, "bytes": 0, "directory": ""}

        try:
            items = len(self._cache)
        except Exception:
            # very defensive: if length fails, return 0
            items = 0

        return {
            "items": items,
            "bytes": self._dir_size_bytes(),
            "directory": os.path.abspath(self.directory or ""),
        }

    def clear_all(self) -> None:
        """Clears all cache contents."""
        if self._cache is None or not self._cache.directory:
            log.debug("Cache disabled")
            return
        self._cache.clear()

    # ---- Public API ---------------------------------------------------------

    def get(self, url: str) -> dict[str, Any] | None:

        if self._cache is None or not self._cache.directory:
            log.debug("Cache disabled")
            return None
        return self._cache.get(url)  # respects internal expirations

    def set_html_ok(
        self,
        url: str,
        *,
        final_url: str,
        status: int,
        headers: dict[str, str],
        text: str,
        content_type: str,
        size: int | None = None,
    ) -> None:
        if self._cache is None or not self._cache.directory:
            log.debug("Cache disabled, no self._cache")
            return
        if status != 200 and not self.cfg.store_errors:
            log.warning(f"Not caching error, got {status}")
            return
        self._cache.set(
            url,
            {
                "final_url": final_url,
                "status": status,
                "headers": {k.lower(): v for k, v in (headers or {}).items()},
                "text": text,
                "size": size if size is not None else len(text.encode()),
                "content_type": (
                    content_type.lower() if isinstance(content_type, str) else ""
                ),
            },
            expire=self.cfg.expire_seconds,
        )
