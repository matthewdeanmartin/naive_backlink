#!/usr/bin/env bash
# Opt-in checks. Public profiles and anti-bot policies change.
set -euo pipefail
naive_backlink --verbose verify --refresh https://pypi.org/project/troml-dev-status/
naive_backlink --verbose verify --refresh https://pypi.org/project/attrs/
