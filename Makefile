# Run with "uv run --locked make check" or use make directly.
RUN := uv run --locked
SOURCES := naive_backlink test scripts example.py

.PHONY: check test lint mypy pylint bandit format pre-commit check_changelog build publish live browser metadata
check: lint mypy pylint bandit test check_changelog metadata

test:
	$(RUN) pytest -q --cov=naive_backlink --cov-branch --cov-report=term --cov-report=xml --cov-fail-under=80 --junitxml=build/junit.xml

lint:
	$(RUN) ruff check .
	$(RUN) ruff format --check $(SOURCES)

mypy:
	$(RUN) mypy naive_backlink --ignore-missing-imports --check-untyped-defs

pylint:
	$(RUN) pylint naive_backlink --fail-under 9.2

bandit:
	$(RUN) bandit naive_backlink -r --quiet

format:
	$(RUN) ruff check --fix $(SOURCES)
	$(RUN) ruff format $(SOURCES)

pre-commit:
	$(RUN) pre-commit run --all-files

check_changelog:
	$(RUN) kaclm validate

metadata:
	$(RUN) jiggle_version check
	$(RUN) metametameta sync-check

build:
	uv build --no-sources
	$(RUN) twine check --strict dist/*

# As before, this target only builds local artifacts.
publish: check build

# Optional checks outside the deterministic build.
live:
	$(RUN) bash scripts/test.sh

browser:
	$(RUN) python -m scripts.browser_smoke
