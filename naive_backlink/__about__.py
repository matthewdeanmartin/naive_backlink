"""Metadata for naive_backlink."""

__all__ = [
    "__credits__",
    "__dependencies__",
    "__description__",
    "__requires_python__",
    "__status__",
    "__title__",
    "__version__",
]

__title__ = "naive_backlink"
__version__ = "0.1.0"
__description__ = "A naive backlink checker for non-cryptographic identity linking."
__credits__ = [
    {"name": "Matthew D. Martin", "email": "matthewdeanmartin@users.noreply.github.com"}
]
__requires_python__ = ">=3.11"
__dependencies__ = [
    "httpx2>=2.0,<3",
    "beautifulsoup4",
    "lxml",
    "tldextract",
    "playwright>=1.40.0",
    "diskcache>=5.6",
    "platformdirs>=4.0",
]
__status__ = "1 -Planning"
