# naive_backlink

[Product page](https://matthewdeanmartin.github.io/naive_backlink/) · [Configuration](https://github.com/matthewdeanmartin/naive_backlink/blob/main/docs/configuration.md) · [Contributing](https://github.com/matthewdeanmartin/naive_backlink/blob/main/CONTRIBUTING.md)

Uncoordinated, accidental identity and trust. Because Alice and Bob are foreign state actors and this is better than
nothing.

My blog links to my GitHub profile. Does my GitHub profile link back? And did I go to the trouble of putting
`rel="me"` on that link, or did I just add myself to my own blogroll?

Naive Backlink collects the links, shows the path it followed and gives the evidence a score. It started as a
Python library for a larger tool. You can also run it from a terminal or explore the link map on your desktop.

## Try the desktop app

From a checkout, run `uv run naive_backlink gui --demo`. After installation, use
`naive_backlink gui` for a live check or `naive_backlink gui --demo` to meet Alice and Bob offline.

![Naive Backlink's desktop app showing the offline profile map and evidence inspector](https://raw.githubusercontent.com/matthewdeanmartin/naive_backlink/main/docs/desktop.png)

Click a profile to inspect its return link and score. Switch to **Evidence** for the expandable tree,
**Activity** for crawl progress, or **Export JSON** to save the report.
See the [desktop guide](https://github.com/matthewdeanmartin/naive_backlink/blob/main/docs/desktop.md)
for keyboard shortcuts and troubleshooting. The GUI needs Tk support in Python. The CLI works without it.

## Installation

Requires Python 3.11 or later. For the command line, use `pipx install naive-backlink`.
For the library, run `python -m pip install naive-backlink` in a virtual environment.

To compare registrable domains such as `example.co.uk` across subdomains, install
`python -m pip install "naive-backlink[domains]"` and set `use_registrable_domain = true`.
Ordinary hostname comparisons work out of the box.

For JavaScript-heavy profiles, install the optional browser support in that environment.

```bash
python -m pip install "naive-backlink[browser]"
python -m playwright install chromium
```

With pipx, use `pipx install --include-deps "naive-backlink[browser]"` and then
`playwright install chromium`. The browser runs only when you request fallback and HTTP finds no evidence.

## Usage

Replace `blog.example` with your site. Bare hostnames use HTTPS. Supply `http://` explicitly if you need it.

```bash
naive_backlink verify pypi:troml-dev-status --max-hops 1
naive_backlink verify github.com/matthewdeanmartin --max-hops 1
naive_backlink verify blog.example --explain
naive_backlink verify blog.example --only-well-known-id-sites --only-rel-me
naive_backlink verify blog.example --max-hops 1 --max-outlinks 10 --timeout 5
naive_backlink verify blog.example --playwright --refresh
naive_backlink crawl blog.example --json report.json
naive_backlink crawl blog.example --json -
```

Both commands accept `--links-file profiles.txt`. Put one candidate URL per line in a UTF-8 file.
This **replaces the origin fetch**. You're vouching for the outbound links in that file. The crawler still
checks each candidate against your policy and looks for the return link.

Use `-v` before the command for diagnostics on stderr. Both commands also work via `python -m naive_backlink`.

### Start from a package or profile

`pypi:package-name`, a PyPI project page and its JSON endpoint all use the
[PyPI JSON API](https://docs.pypi.org/api/json/) to find declared project URLs and the home page.
The public project page remains the backlink target. A project URL by itself doesn't establish
reciprocity. As a return link, a metadata field earns at most weak direct credit.

For GitHub accounts, the checker looks in profile fields, social links, the bio and the profile README.
Navigation links don't count. Repository pages still work as ordinary HTML in the default mode.
Known-sites mode accepts GitHub profile candidates and skips repositories and reserved routes.
Neither a GitHub handle nor a PyPI project name proves who owns the other account.

### Example run

Suppose my blog links to a profile, that profile links back with `rel="me"` and also links to a second profile
which returns the favor.

```text
Verifying backlinks for: https://blog.example...

Score: 87 (high)

--- Evidence Found ---
- [STRONG  ] on: https://social.example/alice  (+85)
- [INDIRECT] on: https://code.example/alice  (+2)
Strong +85 once, weak +25 twice, indirect +2 five times. Total capped at 100.

--- Link Graph ---
https://blog.example
  -> https://social.example/alice  [direct]
  -> https://social.example/alice -> https://code.example/alice  [indirect]
```

### From Python

```python
import asyncio
from naive_backlink import crawl_and_score

async def main():
    result = await crawl_and_score("blog.example", max_hops=2, cache_enabled=False)
    print(result.score, result.label)
    for record in result.evidence:
        print(record.classification, record.path)
    for error in result.errors:
        print(error)

asyncio.run(main())
```

Already in an async application? Just `await crawl_and_score(...)`. See the
[API and configuration reference](https://github.com/matthewdeanmartin/naive_backlink/blob/main/docs/configuration.md)
for overrides and defaults.

## What the score means

| Evidence | What we actually saw | Points |
| --- | --- | --- |
| Strong | A first-hop candidate links back with `rel="me"` | 85 once |
| Weak | A first-hop candidate links back without `me` | 25 each, up to 50 |
| Indirect | A later candidate links to its verified parent or to the origin | 2 each, up to 10 |

Add the points and cap the result at 100. Below 50 is low, 50–79 is medium and 80 or more is high.
`--explain` credits records in discovery order until the caps are reached. The numeric score measures
link evidence. **85 does not mean an 85% chance that two accounts belong to the same person.**

Most people didn't set up their online presence so it would validate with this tool. Few sites host public
profiles, fewer let you post links and fewer still let you set a `rel` attribute. An ordinary link might just
mean two colleagues like each other's work.

Use `--only-rel-me` for direct return links explicitly marked `me`. The outbound link can be plain.
`--only-well-known-id-sites` restricts candidate URLs to configured patterns. It's still possible to link
to a repository on a profile site. The checker doesn't know who controls every page.

### Exit codes

| Code | Meaning for `verify` and `crawl` |
| --- | --- |
| 0 | At least one piece of evidence. Check `errors` for partial failures. |
| 1 | Invalid input, file error, or a crawl with errors and no evidence. |
| 2 | Command-line syntax error. Also used for a `cache inspect` miss. |
| 100 | Completed without evidence or reported errors. |

`crawl` still writes its JSON report when a completed crawl returns 1 or 100. If you pipe JSON into another
program, check the exit code as well as the report.

### Cache and troubleshooting

Static HTML and PyPI JSON are cached for up to one day in a disposable folder under the system
temporary directory. Run `naive_backlink cache stats` for the exact location. You can delete that
folder when the app is closed. Older `.naive_backlink_cache` folders remain untouched.
Use `--refresh` after fixing your profile or `--no-cache` to skip reads and writes.

```bash
naive_backlink cache stats
naive_backlink cache inspect https://blog.example/
naive_backlink cache clear
```

Inspect the exact request URL, including its trailing slash. A redirect's destination may have the cached body.
Use `cache --dir PATH stats` or `cache --os-default stats` to select a different cache.

- **Nothing found?** Check the spelling, scheme and path. Some profiles require a login or block crawlers.
  Try `--playwright` for client-rendered content. It won't supply credentials.
- **Surprising score?** Inspect `path`, `link.html` or `link.field_name` in JSON. Multiple names for the same redirected page
  count once. Query strings can still identify different pages.
- **Running a service?** A crawl follows URLs supplied by other people. Use an isolated environment with
  appropriate network restrictions. Browser pages can run scripts and load additional resources. Keep
  cached HTML and reports private if the pages contain sensitive data.

## Hypothetical trust attacks

- Alice wants you to install her package. She creates three accounts, cross-links them and earns a lovely
  score. Five minutes of work. You might learn more by reading what she put on those profiles.
- Same attack, except Alice waits five years. Now all the accounts are old. Very reassuring.
- Bob links his package to celebrity John Doe. John Doe is unaware of this arrangement. Bob finds a blog
  with open comments and posts some links. Restricting the candidate sites and requiring `rel="me"` can
  reduce this sort of noise.
- The best lie might be the simplest. The publisher was lazy and couldn't be bothered to link to anything,
  just like many other perfectly good packages.

## Prior art

- [mf2py](https://github.com/microformats/mf2py) parses microformats from HTML. Works if people actually used microformats.
- [Sherlock](https://github.com/sherlock-project/sherlock) doesn't claim people with the same username are the
  same person, but you know you were suspecting it.
