# Configuration and API

The crawler starts with [built-in defaults](../naive_backlink/config.py). It reads
`[tool.naive_backlink]` from `pyproject.toml` in the **current working directory**. Explicit CLI
flags or Python keyword arguments win. Lists in TOML replace the corresponding defaults, while
individual cache fields are merged. Invalid TOML or invalid limits raise an error.

## Example

```toml
[tool.naive_backlink]
max_hops = 2
max_outlinks = 12
timeout = 5.0
trusted = ["github.com", "*.social"]
only_whitelist = true
whitelist = ["github.com/*", "mastodon.social/@*", "*.github.io/*"]

[tool.naive_backlink.cache]
directory = "os-default"
expire_seconds = 3600
```

## Crawl settings

| Key | Default | Meaning |
| --- | --- | --- |
| `max_hops` | 3 | Inclusive link depth. 0 skips all requests, 1 checks direct candidates. Redirects have a separate budget. |
| `max_redirects` | 5 | HTTP redirects per document. Zero disallows redirects. |
| `max_outlinks` | 50 | Maximum distinct eligible candidates per page or seed list. |
| `max_global_concurrency` | 16 | Maximum concurrent HTTP tasks. Requests to the same host are serialized. Chromium works one page at a time. |
| `timeout` | 10.0 | Positive seconds per HTTP operation or browser navigation. A whole crawl can take longer. |
| `max_content_bytes` | 1048576 | Maximum decoded HTTP body size or UTF-8 size of the rendered HTML. The browser can download more before checking the DOM. |
| `user_agent` | Chrome-style string | Request header used by both backends. See the defaults linked above for its exact value. |
| `use_playwright_as_fallback` | false | Retry in Chromium when HTTP found no evidence. Requires the browser extra and a Chromium installation. |

Use `--max-hops`, `--max-outlinks`, `--timeout`, `--playwright` and `--no-playwright` for one run.
Each qualifying page can lead to another batch of requests. Start with `--max-hops 1` when exploring
a profile with a very long blogroll.

## Candidate policies

| Key | Default | Meaning |
| --- | --- | --- |
| `only_whitelist` | false | Use `whitelist` instead of `blacklist`. The CLI calls this `--only-well-known-id-sites`. |
| `whitelist` | Built-in site patterns | Allowed candidate hosts and optional paths. |
| `blacklist` | Built-in exclusions | Skip noisy pages and sites that frequently block crawlers. |
| `trusted` | [] | Annotate exact domains and their children. A leading `*.` matches children only. No score bonus. |
| `only_rel_me` | false | Require `me` among the direct backlink's rel tokens. Skip indirect exploration. |
| `same_domain_policy` | `no-self-domain-or-subdomain` | Exclude the origin host and children. `no-self-domain` excludes only that host. `follow` allows other pages there. |
| `use_registrable_domain` | false | Group requests by registrable domain and compare roots in the subdomain policy, using the offline suffix list from `naive-backlink[domains]`. Requesting this without the extra raises a configuration error. |

Write host patterns without a scheme or port. Hosts and paths are matched separately, case-insensitively.
For example, `github.com/topics/*` matches the topics page and its descendants. `*.github.io/*`
matches `alice.github.io` but excludes `github.io`. Query strings don't affect policy matching.
The [full lists](../naive_backlink/config.py) include both GitHub profile patterns and exclusions for
unrelated GitHub sections. Selecting whitelist mode replaces the exclusion rules.

The user-supplied origin is the starting point. Restrictions apply to discovered candidates, seeds
and their HTTP redirect targets. Browser subresources aren't filtered by these rules.

## HTTP cache

| Key under `[tool.naive_backlink.cache]` | Default | Meaning |
| --- | --- | --- |
| `enabled` | true | Read and write successful static HTML and PyPI JSON. |
| `directory` | `temp` | Use a disposable folder in system temporary storage, an explicit directory or `os-default` for the OS user cache. |
| `expire_seconds` | 86400 | Positive lifetime in seconds. |
| `refresh` | false | Skip reads and store newly fetched HTML when caching is enabled. |

`--refresh` enables cache writes for this run. `--no-cache` bypasses the cache entirely.
`cache clear` removes all entries in the selected cache. Use a dedicated directory.
The rendered browser pass never uses this disk cache.

The directory is shared between runs by the current user. The OS can reclaim temporary files.
Close running checks before deleting the folder manually. Cache access for a PyPI project uses its
JSON request URL. `cache inspect pypi:package-name` resolves that key for you.

## Profile and project recognition

- `pypi:your-package` and `https://pypi.org/project/your-package/` read the project's
  [JSON metadata](https://docs.pypi.org/api/json/). A versioned project URL such as
  `https://pypi.org/project/your-package/1.0/` selects that release. Only `info.project_urls`
  and `info.home_page` supply candidates. Files and prose descriptions are ignored.
  The same byte limit applies to JSON, so a large project may need a larger `max_content_bytes`.
- A GitHub account URL selects the profile recognizer. It restricts discovery and return links to
  account details and the profile README. GitHub can change its HTML. A profile with no recognized
  links is inconclusive. In known-sites mode, GitHub candidates must be account routes even if
  a broader pattern would match a repository. The public starting URL can still be a repository.

## Python

`await crawl_and_score(origin_url, **options)` returns a `Result`. All options are keyword-only.

- `progress` is an optional callback that receives activity messages on the event loop.
- `seed_urls` supplies first-hop candidates instead of fetching the origin. An empty list uses ordinary discovery.
- `trusted_overrides`, `blacklist_overrides` and `whitelist_overrides` append patterns for this call only.
- `max_hops`, `max_outlinks`, `timeout`, `only_whitelist`, `only_rel_me` and
  `use_playwright_as_fallback` override settings with the same names.
- `cache_enabled` and `refresh` override the corresponding cache switches. Omit an option or use `None`
  to inherit its setting.

`Result.origin_url` records the requested address with a scheme. `score` and `label` summarize
`evidence`. `pages` lists page visits with their URL, recognized surface, outcome and link count. `errors` contains recoverable failures from both passes. See the
[scoring guide](../README.md#what-the-score-means) for point values.

Each `EvidenceRecord` has a normalized `source.url`, `target.url`, ordered `path`, classification,
hop count, trust annotation and the observed return tag in `link`. A path records the chosen outbound
route. `surface` identifies the recognizer. PyPI metadata returns the URL in `link.href` and its
field in `link.field_name`, with empty HTML. For ordinary pages inspect `link.html` to see whether the final page linked to the origin or to the preceding
profile. Use `path` for applications. The human-readable `notes` field may change.
