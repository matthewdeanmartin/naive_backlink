"""A small, entirely fictional web. No network, browser or cache required."""

from copy import deepcopy

from naive_backlink.config import DEFAULT_CONFIG
from naive_backlink.engine import CrawlEngine, Document
from naive_backlink.models import Result
from naive_backlink.scoring import calculate_score

ALICE = "https://alice.example"
GITHUB = "https://github.com/alice-demo"
SOCIAL = "https://mastodon.social/@alice-demo"
BLOG = "https://dev.to/alice-demo"
PACKAGE = "https://pypi.org/project/spyglass-demo/"
BOB = "https://bob.example"
NOTES = "https://notes.example"


def _link(url: str, rel: str = "") -> str:
    return f'<a href="{url}" rel="{rel}">{url.split("//")[1]}</a>'


class DemoCrawler(CrawlEngine):
    """Use the real recognizers, traversal and scoring on local documents."""

    async def fetch_once(self, url: str) -> Document:
        pages = {
            ALICE: _link(GITHUB) + _link(SOCIAL) + _link(BLOG),
            GITHUB: f'<div class="vcard-details">{_link(ALICE, "me nofollow")}</div>'
            f'<div class="profile-readme">{_link(PACKAGE)}</div>',
            SOCIAL: _link(ALICE, "me") + _link(BOB),
            BLOG: _link(ALICE, "me ugc") + _link(NOTES),
            BOB: _link(SOCIAL),
            NOTES: _link(BLOG),
        }
        if url == PACKAGE:
            return Document(url, metadata={"info.project_urls.Author": GITHUB})
        return Document(url, pages[url])


async def demo_result() -> Result:
    """Alice and Bob share a link. Their employers remain a mystery."""
    crawler = DemoCrawler(ALICE, deepcopy(DEFAULT_CONFIG))
    await crawler.crawl()
    score, label = calculate_score(crawler.evidence)
    return Result(ALICE, score, label, crawler.evidence, crawler.errors, crawler.pages)
