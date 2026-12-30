# Exploring backlinks on the desktop

Run `uv run naive_backlink gui --demo` in the checkout or `naive_backlink gui --demo` after installation.
The offline demo uses fictional pages and real scoring. Alice and Bob have agreed to cooperate for
the duration of this screenshot.

![The offline demo shows Alice's three direct profiles, three indirect links and the GitHub return link in the inspector.](desktop.png)

## Read the map

Start at the dark origin node. The first column of profiles shows pages that link back. The dotted
connections lead to indirect evidence. Select a profile to see the path, its point contribution and
the actual return link. For PyPI, the inspector shows the field name and URL instead of HTML.

- **Link map** lets you drag the background, zoom with **+** and **−**, or **Reset** the view.
  Use the arrow keys while the map has focus to step through records.
- **Evidence** groups records by path. Expand a profile to see the pages reached through it.
  Selecting a row updates the inspector. Return to the map to see that node highlighted.
- **Activity** shows the sites checked, recognized sources and fetch failures. An unreachable page
  is different from a page with no return link.
- **Copy URL** copies the selected page. **Open page** uses your default browser for live results.
  It is disabled in the demo so a fictional username cannot send you to a real person's account.

The demo scores 91. Three direct `rel="me"` links share a maximum of 85 points.
Three indirect links add two points apiece. Select the second strong link to see why it earns zero
additional points. The full evidence stays in the report.

## Try a live check

1. Replace the demo address with a domain, a profile such as `github.com/matthewdeanmartin`,
   or a package such as `pypi:troml-dev-status`. **Ctrl+L** focuses the address field.
2. Set **Hops** to 1 for direct candidates only. **Links / page** limits fan-out.
   **Timeout** applies to individual requests. **Known sites** restricts candidates to the
   configured whitelist. **Only rel=me** requires a direct return link marked `me`.
3. Press **Enter** or **Check links**. Switch to **Activity** while the check runs.
   **Stop** or **Esc** cancels the crawl. The next check starts a fresh report.
4. Select **Export JSON** or press **Ctrl+S** to save evidence, visits and errors. Review the
   report before sharing it. Page URLs, including query strings, can contain private details.

**Refresh** bypasses old cache entries and saves fresh responses. **Cache** shows the current
folder, entry count and size. You can clear it there. The default folder lives in temporary storage.
Existing working-directory caches are left alone.

**Browser fallback** needs the optional browser extra and Chromium. It retries a check that found no
evidence via HTTP. The [configuration guide](configuration.md) explains the limits and defaults.

## No window?

The desktop app requires a Python installation with Tk and a graphical display. Run
`python -m tkinter` with the same interpreter to check your installation. On a headless host,
use `naive_backlink verify` or `naive_backlink crawl`. Neither imports Tk.
