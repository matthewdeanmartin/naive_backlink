#!/bin/bash
set -euo pipefail

naive_backlink verify --refresh --links-file pypi_links.txt "https://pypi.org/project/troml-dev-status/"
naive_backlink verify --refresh "https://github.com/matthewdeanmartin/"
naive_backlink verify --refresh "https://keybase.io/matthewmartin" # 2 backlinks found!
naive_backlink verify --refresh "https://mastodon.social/@mistersql"
naive_backlink verify --refresh "https://blog.wakayos.com/"
