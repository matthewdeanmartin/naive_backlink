# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

- Added for new features.
- Changed for changes in existing functionality.
- Deprecated for soon-to-be removed features.
- Removed for now removed features.
- Fixed for any bug fixes.
- Security in case of vulnerabilities.

## [Unreleased]

### Added

- Explore backlinks in a Tk desktop app with a selectable map, evidence tree, activity log, cancellation, cache controls and JSON export. Try Alice and Bob's offline demo with `naive_backlink gui --demo`.
- Read PyPI project and release URLs from JSON, including `pypi:package-name` inputs. Inspect the original metadata field for return links.
- Recognize GitHub account pages and check profile fields, social links, bio and profile README while skipping navigation.
- Report page visits and source types in JSON and expose a progress callback in Python.
- Explain each link's contribution with `verify --explain` and inspect the full URL path in each evidence record.
- Accept bare hostnames over HTTPS and stream JSON with `crawl --json -`.
- Control hop depth, outlinks, timeouts and browser fallback from the CLI or Python API.
- Inspect cache usage with `cache stats`, remove entries with `cache clear` and choose `--refresh` or `--no-cache` per run.
- Add offline crawler and CLI regression tests, a local Chromium smoke test and a Python 3.11–3.14 core test matrix.

### Changed

- Move the default cache to disposable temporary storage. Preserve explicit directories and leave existing caches untouched.
- Make public suffix handling optional via `naive-backlink[domains]`. Basic hostname checks require no extra.
- Use HTTPX2 for static pages. Install `naive-backlink[browser]` and Chromium to enable optional Playwright fallback.
- Share traversal rules between transports. Only direct candidates earn strong or weak points. Longer paths earn indirect points. Scoring weights are unchanged.
- Return 0 from `verify` and `crawl` for evidence, 100 for a clean miss and 1 for errors without evidence. JSON reports include partial failures.
- Keep live website checks separate from the required build, raise the coverage floor to 80% and refresh development dependencies.
- Expand the CLI, Python, configuration and scoring guides. Alice and Bob remain under suspicion.

### Fixed

- Prefer a later `rel="me"` backlink over an ordinary link to the same page.
- Apply candidate policy to seeds and redirects, match domain boundaries and count each final URL once.
- Honor the inclusive hop limit, redirect cap and HTML byte limit. Preserve trailing slashes for relative link resolution.
- Read project settings with Python's built-in TOML parser and preserve configured flags unless explicitly overridden.
- Preserve HTTP errors during browser fallback and close cache connections after use.
- Include the README in distribution metadata and correct the development status classifier.

## [0.1.0] - 2025-10-14

### Added

- Check reciprocal links with a Python library and command-line tool. Report direct and indirect evidence and a score.
