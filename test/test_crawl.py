"""Run the real HTTP, CLI and cache paths without talking to public websites."""

import asyncio
import json
import sys
from pathlib import Path

import httpx2
import pytest
from hypothesis import given
from hypothesis import strategies as st

from naive_backlink import crawl_and_score
from naive_backlink.cli import main
from naive_backlink.config import load_config
from naive_backlink.link_logic import LogicConfig, is_whitelisted

A, B, C, D = [f"https://{name}.example" for name in "abcd"]


def link(url, rel=""):
    return f'<a href="{url}" rel="{rel}">me, probably</a>'


def redirect(url):
    return httpx2.Response(302, headers={"Location": url})


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    pages = {}
    requests = []

    def handle(request):
        url = str(request.url)
        requests.append(url)
        body = pages[url]
        if isinstance(body, Exception):
            raise body
        if isinstance(body, httpx2.Response):
            return body
        return httpx2.Response(200, headers={"Content-Type": "text/html"}, text=body)

    client = httpx2.AsyncClient
    monkeypatch.setattr(
        httpx2,
        "AsyncClient",
        lambda **kw: client(transport=httpx2.MockTransport(handle), **kw),
    )
    return pages, requests


def run(**kw):
    return asyncio.run(crawl_and_score("a.example", **kw))


def configure(settings):
    Path("pyproject.toml").write_text(
        "[tool.naive_backlink]\n" + settings, encoding="utf8"
    )


@pytest.mark.parametrize("strict", [True, False])
def test_strongest_match_wins_at_inclusive_depth(web, strict):
    pages, requests = web
    pages.update(
        {
            A: link(B) + link(B + "#x"),
            B: link(A) + f'<link rel="nofollow ME" href="{A}/">' + link(C),
        }
    )
    result = run(max_hops=1, only_rel_me=strict)
    assert (result.score, result.label) == (85, "high")
    assert result.evidence[0].link.nofollow
    assert requests == [A, B]


def test_indirect_evidence_is_not_direct(web):
    pages, requests = web
    pages.update(
        {A: link(B), B: link(A) + link(C), C: link(A, "me") + link(D), D: link(C)}
    )
    result = run()
    assert [ev.path for ev in result.evidence] == [[A, B], [A, B, C], [A, B, C, D]]
    assert result.score == 29
    assert [ev.classification for ev in result.evidence] == [
        "weak",
        "indirect",
        "indirect",
    ]
    assert run(max_hops=2).score == 27
    assert not run(only_rel_me=True).evidence
    assert requests == [A, B, C, D]


def test_multiple_parents_and_shortest_route(web):
    pages, _ = web
    pages.update(
        {
            A: link(B) + link(C),
            B: link(A) + link(C) + link(D),
            C: link(A) + link(D),
            D: link(C),
        }
    )
    result = run()
    assert [ev.path for ev in result.evidence] == [[A, B], [A, C], [A, C, D]]
    assert result.score == 52


def test_redirects_deduplicate_and_preserve_relative_base(web):
    pages, _ = web
    pages.update(
        {
            A: redirect(A + "/home/"),
            A + "/home/": link(B) + link(C + "/user/"),
            B: redirect(C + "/user/"),
            C + "/user/": link(A) + "<a href='blog'>blog</a>",
            C + "/user/blog": link(C + "/user/"),
        }
    )
    result = run()
    assert [ev.path for ev in result.evidence] == [
        [A + "/home", C + "/user"],
        [A + "/home", C + "/user", C + "/user/blog"],
    ]
    assert result.score == 27
    assert run().score == 27


def test_policy_on_seed_and_redirect_target(web):
    pages, requests = web
    pages.update({B: redirect(C), D: link(A, "me")})
    result = run(
        seed_urls=[B, C, D, A],
        only_whitelist=True,
        whitelist_overrides=["b.example", "d.example"],
    )
    assert result.score == 85
    assert requests == [B, D]
    assert run(seed_urls=[B, C], blacklist_overrides=["c.example"]).score == 0
    assert C not in requests


def test_invalid_links_and_limits(web):
    pages, requests = web
    pages.update({A: link("http://[broken") + link(B) + link(C), B: redirect(D)})
    configure("max_redirects=0")
    assert not run(max_hops=0).evidence
    result = run(max_outlinks=1)
    assert requests == [A, B]
    assert "Redirect limit" in result.errors[0]


def test_size_cap_in_bytes_applies_to_cache_and_network(web):
    pages, requests = web
    pages.update({A: link(B), B: link(A) + "é" * 50})
    assert run().score == 25
    configure("max_content_bytes=100")
    result = run()
    assert result.score == 0 and "100 bytes" in result.errors[0]
    assert requests == [A, B, B]


def test_non_html_and_http_errors(web):
    pages, _ = web
    pages.update(
        {
            A: link(B) + link(C) + link(D),
            B: httpx2.Response(200, json={}),
            C: httpx2.ConnectError("offline"),
            D: httpx2.Response(503),
        }
    )
    result = run()
    assert len(result.errors) == 2 and not result.evidence
    assert main(["verify", A]) == 1


def test_fallback_preserves_errors(web, monkeypatch):
    pages, _ = web
    pages[A] = httpx2.Response(503)
    monkeypatch.setitem(sys.modules, "naive_backlink.playwright_crawler", None)
    result = run(use_playwright_as_fallback=True)
    assert len(result.errors) == 2
    assert "503" in result.errors[0] and "[browser]" in result.errors[1]


def test_trusted_boundaries_and_no_leaking_overrides(web):
    pages, _ = web
    pages.update({B: link(A), C: link(A), D: link(A)})
    result = run(
        seed_urls=[B, C, D], trusted_overrides=["b.example", "c.exam", "*.example.org"]
    )
    assert [e.trusted_surface for e in result.evidence] == [True, False, False]
    assert not run(seed_urls=[B]).evidence[0].trusted_surface


@given(st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=20))
def test_wildcards_require_domain_boundary(prefix):
    cfg = LogicConfig(10, [], whitelist_patterns=["*.github.io/*"])
    assert not is_whitelisted(f"https://{prefix}github.io/a", cfg)
    assert is_whitelisted(f"https://{prefix}.github.io/a", cfg)


@pytest.mark.parametrize(
    "setting",
    [
        "timeout=0",
        "max_hops=-1",
        "max_global_concurrency=0",
        "only_rel_me=1",
        "trusted=2",
        "cache=1",
        "cache.enabled=3",
        "cache.directory=''",
        "cache.expire_seconds=-3",
        "same_domain_policy='typo'",
    ],
)
def test_bad_config_rejected(web, setting):
    configure(setting)
    with pytest.raises(ValueError):
        load_config()


def test_cli_precedence_explain_and_json(web, capsys):
    pages, _ = web
    configure("only_rel_me=true\nonly_whitelist=true\nwhitelist=['b.example']")
    pages.update({A: link(B), B: link(A) + link(C), C: link(B)})
    assert main(["verify", A]) == 100
    assert "No backlinks" in capsys.readouterr().out
    args = ["--no-only-rel-me", "--no-only-well-known-id-sites"]
    assert main(["verify", A, "--explain", *args]) == 0
    out = capsys.readouterr().out
    assert "(+25)" in out and "(+2)" in out and "[indirect]" in out
    assert main(["crawl", A, "--json", "-", *args]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["evidence"][1]["path"] == [A, B, C]
    assert main(["crawl", A, "--json", "dir/result.json"]) == 100
    assert json.loads(Path("dir/result.json").read_text())["score"] == 0


def test_cli_cache_commands(web, capsys):
    pages, requests = web
    configure('cache.directory="custom"')
    pages.update({A: link(B), B: link(A)})
    assert main(["verify", A, "--no-cache"]) == 0
    assert not Path("custom").exists()
    assert main(["verify", A]) == 0
    pages[B] = "gone"
    assert main(["verify", A]) == 0
    assert main(["verify", A, "--refresh"]) == 100
    assert requests == [A, B] * 3
    capsys.readouterr()
    assert main(["cache", "stats"]) == 0
    assert json.loads(capsys.readouterr().out)["items"] == 2
    assert main(["cache", "inspect", B]) == 0
    assert json.loads(capsys.readouterr().out)["text"] == "gone"
    assert main(["cache", "--dir", "custom", "clear"]) == 0
    assert main(["cache", "inspect", B]) == 2


def test_cli_inputs_and_seeds(web):
    pages, requests = web
    pages[B] = link(A)
    args = ["verify", A, "--links-file", "profiles.txt"]
    assert main(args) == 1
    Path("profiles.txt").write_text("\n")
    assert main(args) == 1
    Path("profiles.txt").write_text("b.example\n")
    assert main(args) == 0
    assert requests == [B]
    assert main(["verify", "file:///tmp"]) == 1
    assert main(["verify", A, "--timeout", "-1"]) == 1
