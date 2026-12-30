# Working on naive_backlink

Use Python 3.11–3.14 and uv. The checkout selects 3.14 for development.

```bash
uv sync --locked
uv run --locked make check
make build
```

`make check` runs lint and formatting checks, type checking, Pylint, Bandit, offline tests with
branch coverage, changelog validation and version/metadata checks. It leaves source files alone.
For the full GUI suite on a headless Linux machine, use `xvfb-run -a make check` with a Tk-enabled Python.
Run `make format` to apply Ruff fixes. `make build` creates both distributions and runs strict Twine
validation. `make publish` is a historical name for checking and building locally. It does not upload.

Without Make, use `uv run --locked pytest`, `uv run --locked ruff check .` and
`uv build --no-sources`. See the [Makefile](Makefile) for each individual check.
The core matrix runs `uv run --locked --no-dev --group test --python 3.11 pytest -q` and repeats for
3.12–3.14. Tox users can run `tox` for wheel-based tests. Reports go to `coverage.xml` and
`build/junit.xml`.

## Reproducing a crawl

- Use `httpx2.MockTransport` and a temporary working directory like [the crawler tests](test/test_crawl.py).
  Keep network requests out of the unit suite, including public suffix downloads.
- For a real JavaScript test, run `uv run playwright install chromium` followed by `make browser`.
  This starts a loopback server with a pair of fictional profiles and checks both redirect paths.
- `make live` visits real public profiles and refreshes the cache. A change to somebody's blog can
  make these checks fail. Run them separately when investigating real-world behavior.
- `uv run pre-commit install` installs the optional Git hooks. Keep the Ruff hook aligned with the lockfile.

## Where the logic lives

1. [api.py](naive_backlink/api.py) merges policy overrides, runs HTTP first and preserves its errors
   if the optional browser pass runs.
2. [engine.py](naive_backlink/engine.py) processes candidates one depth at a time. Tasks fetch concurrently
   in bounded batches. The engine records results in discovery order so a slower response doesn't change
   which route earns credit. A page must link back before it can supply another layer of candidates.
3. [crawler.py](naive_backlink/crawler.py) streams static responses and caches eligible bodies.
   [playwright_crawler.py](naive_backlink/playwright_crawler.py) renders JavaScript in one tab.
   Each transport hands document redirects back to the engine.
4. [platforms.py](naive_backlink/platforms.py) recognizes PyPI metadata and GitHub accounts.
   [link_logic.py](naive_backlink/link_logic.py) matches policies and finds backlinks.
   Comparison keys drop fragments and trailing slashes. Actual request URLs preserve the slash so
   relative links resolve against the correct directory.
5. [scoring.py](naive_backlink/scoring.py) supplies both total scores and the contributions shown by
   [the CLI](naive_backlink/cli.py). Add a regression case before changing a classification or weight.

The [desktop app](docs/desktop.md) runs the same async API on a worker thread. Use the offline
demo for screenshots. Keep the image in `docs/desktop.png` so the README and guide share one capture.

## Release process

Add user-facing notes to `[Unreleased]` in [CHANGELOG.md](CHANGELOG.md). Run `uv run kaclm validate`
and `uv run troml-dev-status validate .`. The development status check can consult PyPI and runs
separately from the offline checks.

For the initial PyPI release, select **Prepare Release** with **version** set to
`0.1.0`. Leave **allow_unpublished** unchecked. The project already has an untagged 0.1.0
changelog entry. The workflow folds the new notes into that entry and updates the release date.
Preview the version selection without creating a branch or uploading anything.

```bash
uv run kaclm release-bump --version 0.1.0 --check-pypi naive-backlink --dry-run
```

After review and merge, **Prepare Release** owns the version bump, lockfile update,
distribution checks and release PR. Merging the release PR creates a draft.
Publishing the draft creates the tag and triggers the PyPI upload. Check the version and notes first.
