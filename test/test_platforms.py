"""Project metadata and profile recognition against a closed HTTP transport."""

import asyncio
import json
import sys

import httpx2
import pytest

from naive_backlink import crawl_and_score
from naive_backlink.cache import temporary_directory
from naive_backlink.cli import main
from naive_backlink.link_logic import domain_extractor, input_url
from naive_backlink.platforms import github_login, project_links, pypi_endpoint

PROJECT = "https://pypi.org/project/my-package/"
API = "https://pypi.org/pypi/my-package/json"
PROFILE = "https://github.com/alice"
SITE = "https://alice.example"


@pytest.fixture
def pages(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    requests = []
    data = {
        API: {
            "info": {
                "project_urls": {"Profile": PROFILE, "Bad": "javascript:void(0)"},
                "home_page": PROFILE,
                "description": "https://ignore.example",
            }
        },
        PROFILE: f'<div class="vcard-details"><a href="{PROJECT}" rel="me">Package</a></div>'
        f'<a href="{SITE}">Navigation</a>',
        SITE: f'<a href="{PROJECT}">Package</a>',
    }

    def handle(req):
        url = str(req.url)
        requests.append(url)
        body = data[url]
        if isinstance(body, dict):
            return httpx2.Response(200, json=body)
        return httpx2.Response(200, text=body, headers={"content-type": "text/html"})

    client = httpx2.AsyncClient
    monkeypatch.setattr(
        httpx2,
        "AsyncClient",
        lambda **kwargs: client(transport=httpx2.MockTransport(handle), **kwargs),
    )
    return data, requests


def test_pypi_metadata_and_profile(pages, capsys):
    _, requests = pages
    result = asyncio.run(crawl_and_score("pypi:My_Package", only_whitelist=True))
    assert result.score == 85
    assert result.evidence[0].path == [PROJECT.rstrip("/"), PROFILE]
    assert result.evidence[0].surface == "GitHub profile"
    assert main(["verify", API]) == 0
    assert "PyPI JSON" in capsys.readouterr().out
    assert main(["cache", "inspect", PROJECT]) == 0
    assert json.loads(capsys.readouterr().out)["content_type"] == "application/json"
    assert requests == [API, PROFILE]


def test_metadata_can_only_be_weak(pages):
    data, requests = pages
    data[API] = {"info": {"project_urls": {"Homepage": SITE}}}
    result = asyncio.run(crawl_and_score(SITE))
    assert result.score == 25 and requests == [SITE, API]
    evidence = result.evidence[0]
    assert evidence.surface == "PyPI JSON"
    assert evidence.link.field_name == "info.project_urls.Homepage"
    assert evidence.link.html == "" and evidence.link.href == SITE
    assert not asyncio.run(crawl_and_score(SITE, only_rel_me=True)).evidence


def test_project_shapes_and_malformed_data():
    assert (
        pypi_endpoint(PROJECT + "1.0/") == "https://pypi.org/pypi/my-package/1.0/json"
    )
    assert input_url(API) == PROJECT
    assert pypi_endpoint("https://pypi.org.example/project/fake/") is None
    assert pypi_endpoint("https://pypi.org/user/bob/") is None
    with pytest.raises(ValueError):
        input_url("pypi:../other")
    assert project_links('{"info":{"project_urls":null}}') == {}
    for malformed in ("[]", "{}", '{"info":{"project_urls":"broken"}}'):
        with pytest.raises(ValueError):
            project_links(malformed)


@pytest.mark.parametrize(
    "path",
    [
        "features",
        "sponsors",
        "login",
        "alice/repo",
        "alice/repo/issues/1",
        "a--b",
        "-alice",
    ],
)
def test_github_non_profiles(path):
    assert github_login("https://github.com/" + path) is None
    assert github_login("https://example.com/alice") is None


def test_github_filters_noise_and_repo_candidates(pages):
    data, requests = pages
    data[SITE] = (
        f'<a href="{PROFILE}/repo">Repository</a><a href="{PROFILE.upper()}/">Alice</a>'
    )
    result = asyncio.run(crawl_and_score(SITE, only_whitelist=True))
    assert requests == [SITE, PROFILE]
    assert not result.evidence
    data[PROFILE] = f'<div class="profile-readme"><a href="{SITE}">My blog</a></div>'
    result = asyncio.run(crawl_and_score(SITE, only_whitelist=True, refresh=True))
    assert result.score == 25


def test_bad_project_response_not_cached(pages):
    data, requests = pages
    data[API] = "<html>Blocked</html>"
    result = asyncio.run(crawl_and_score(PROJECT))
    assert "Expected PyPI JSON" in result.errors[0]
    data[API] = {}
    assert main(["verify", PROJECT]) == 1
    assert requests == [API, API]


def test_missing_domains_extra_is_actionable(monkeypatch):
    domain_extractor.cache_clear()
    monkeypatch.setitem(sys.modules, "tldextract", None)
    with pytest.raises(ValueError, match="domains"):
        domain_extractor()


def test_cache_is_reusable_in_temp(tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    path = temporary_directory("example")
    assert path == temporary_directory("example")
    assert str(tmp_path) in path
