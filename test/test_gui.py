"""Run real Tk widgets where a display is available, and the demo everywhere."""

import asyncio
import json
import time

import pytest

from naive_backlink import Result
from naive_backlink.cli import main
from naive_backlink.demo import ALICE, GITHUB, demo_result


def test_demo_is_self_contained():
    result = asyncio.run(demo_result())
    assert result.score == 91
    assert not result.errors
    assert len(result.evidence) == 6
    assert result.evidence[0].surface == "GitHub profile"
    assert result.evidence[3].surface == "PyPI JSON"


@pytest.fixture(scope="module")
def desktop():
    """Create one Tcl interpreter per process, as in the actual app."""
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tk or display unavailable: {str(exc).splitlines()[0]}")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def app(desktop, monkeypatch, tmp_path):
    from naive_backlink.gui import App

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    errors = []
    desktop.report_callback_exception = lambda typ, error, tb: errors.append(error)
    ui = App(desktop)
    yield ui
    ui.stop()
    for child in desktop.winfo_children():
        child.destroy()
    assert not errors


def wait(ui):
    deadline = time.monotonic() + 6
    while ui.worker and time.monotonic() < deadline:
        ui.root.update()
        time.sleep(0.012)
    ui.root.update()
    assert not ui.worker


def test_demo_and_navigation(app, monkeypatch, tmp_path):
    app.start(True)
    wait(app)
    assert app.url.get() == ALICE
    assert app.tree.item("0", "text") == "github.com/alice-demo"
    assert GITHUB in app.result.evidence[0].path
    assert app.tree.parent("3") == "0"
    app.tree.selection_set("3")
    app.root.update()
    assert app.map.selected == 3
    assert "info.project_urls.Author" in app.detail.get("1.0", "end")
    assert app.open_button.instate(["disabled"])
    app.map.scale_view(1.2)
    assert app.map.zoom > 1
    app.map.scale_view(0)
    app.select(1)
    assert app.tree.selection() == ("1",)
    dest = tmp_path / "report.json"
    monkeypatch.setattr(
        "naive_backlink.gui.filedialog.asksaveasfilename", lambda **kw: str(dest)
    )
    app.export()
    assert json.loads(dest.read_text())["score"] == 91
    app.start()
    assert not app.worker
    monkeypatch.setattr(
        "naive_backlink.gui.messagebox.askyesno", lambda *args, **kw: True
    )
    app.cache_dialog()
    assert "cleared" in app.status.get()


def test_user_input_and_failures(app, monkeypatch):
    app.start()
    assert not app.worker

    async def check(url, **kw):
        kw["progress"]("contacting website")
        assert kw["refresh"] and kw["only_rel_me"]
        return Result(url, 0, "low", errors=["offline"])

    monkeypatch.setattr("naive_backlink.gui.crawl_and_score", check)
    app.refresh.set(True)
    app.flags["only_rel_me"].set(True)
    app.url.set("pypi:example")
    app.start()
    wait(app)
    assert app.result.origin_url == "https://pypi.org/project/example/"
    assert "offline" in app.log.get("1.0", "end")
    assert "contacting website" in app.log.get("1.0", "end")

    async def fail(*args, **kw):
        raise ValueError("Wrong timeout")

    monkeypatch.setattr("naive_backlink.gui.crawl_and_score", fail)
    app.start()
    wait(app)
    assert app.status.get() == "Wrong timeout"


def test_stop(app, monkeypatch):
    async def slow(*args, **kw):
        await asyncio.sleep(60)

    monkeypatch.setattr("naive_backlink.gui.crawl_and_score", slow)
    app.url.set("a.example")
    app.start()
    app.stop()
    wait(app)
    assert "Stopped" in app.status.get()
    assert app.entry.instate(["!disabled"])


def test_cli_launches_gui(monkeypatch):
    pytest.importorskip("tkinter")
    calls = []
    monkeypatch.setattr("naive_backlink.gui.launch", lambda *a: calls.append(a) or 0)
    assert main(["gui", "--demo"]) == 0
    assert calls == [(None, True)]
