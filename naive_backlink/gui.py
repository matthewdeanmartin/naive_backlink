"""Tk desktop interface. All widget access stays on the main thread."""

from __future__ import annotations

import asyncio
import json
import logging
import queue
import threading
import tkinter as tk
import webbrowser
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from naive_backlink import Result, __version__, crawl_and_score
from naive_backlink.cache import CacheConfig, FileCache
from naive_backlink.config import load_config
from naive_backlink.demo import demo_result
from naive_backlink.graph import (
    COLORS,
    FONT,
    INK,
    LINE,
    MUTED,
    PAPER,
    TEAL,
    LinkMap,
    compact,
)
from naive_backlink.link_logic import input_url
from naive_backlink.scoring import contributions

WHITE = "#ffffff"
WASH = "#e2f4f0"


def label(parent, text="", size=10, color=INK, bold=False, **kwargs):
    """Consistent typography on plain Tk and ttk frames."""
    return tk.Label(
        parent,
        text=text,
        bg=kwargs.pop("bg", WHITE),
        fg=color,
        font=(FONT, size, "bold" if bold else "normal"),
        anchor="w",
        padx=0,
        pady=0,
        **kwargs,
    )


def button(parent, text, command, primary=False):
    """Use native buttons so keyboard focus and activation work without a mouse."""
    return ttk.Button(
        parent,
        text=text,
        command=command,
        style="Primary.TButton" if primary else "TButton",
    )


def scroll_text(parent, **kwargs):
    """Create a selectable read-only text area with a vertical scrollbar."""
    frame = tk.Frame(parent, bg=WHITE)
    frame.pack(fill="both", expand=True)
    area = tk.Text(
        frame,
        wrap="word",
        width=1,
        relief="flat",
        state="disabled",
        foreground=INK,
        **kwargs,
    )
    scroll = ttk.Scrollbar(frame, command=area.yview)
    area.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    area.pack(side="left", fill="both", expand=True)
    return area


class Worker:
    """An independently cancellable asyncio loop for one crawl."""

    def __init__(self):
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.cancelled = threading.Event()
        self.task: asyncio.Task | None = None

    def start(self, url, options, demo):
        """Do network work away from Tk. Queue plain Python values only."""
        threading.Thread(
            target=self._run, args=(url, options, demo), daemon=True
        ).start()

    def stop(self):
        """Stop even if the loop has not yet started."""
        self.cancelled.set()
        task = self.task
        if task and not task.done():
            try:
                task.get_loop().call_soon_threadsafe(task.cancel)
            except RuntimeError:
                return

    def _run(self, url, options, demo):
        async def work():
            self.task = asyncio.current_task()
            if self.cancelled.is_set():
                raise asyncio.CancelledError
            if demo:
                return await demo_result()
            return await crawl_and_score(
                url, **options, progress=lambda msg: self.events.put(("log", msg))
            )

        try:
            result = asyncio.run(work())
        except asyncio.CancelledError:
            self.events.put(("stop", None))
        except Exception as exc:
            self.events.put(("error", str(exc)))
        else:
            self.events.put(("done", result))


class App:
    """Explore a crawl through synchronized graph, table and inspector views."""

    def __init__(self, root: tk.Tk, url: str | None = None):
        self.root = root
        root.title("Naive Backlink")
        root.geometry(
            f"{min(1220, root.winfo_screenwidth() - 60)}x{min(764, root.winfo_screenheight() - 96)}"
        )
        root.minsize(900, 620)
        root.configure(bg=PAPER)
        self.worker: Worker | None = None
        self.result: Result | None = None
        self.demo = False
        self.url = tk.StringVar(root, value=url or "")
        self.status = tk.StringVar(
            root, value="Ready   ·   Enter a URL, a GitHub profile or pypi:package"
        )
        self.config = load_config()
        self.settings = {
            key: tk.StringVar(root, value=str(self.config[key]))
            for key in ("max_hops", "max_outlinks", "timeout")
        }
        self.flags = {
            key: tk.BooleanVar(root, value=self.config[key])
            for key in ("only_rel_me", "only_whitelist", "use_playwright_as_fallback")
        }
        self.refresh = tk.BooleanVar(root, value=self.config["cache"]["refresh"])
        self.controls: list[Any] = []
        self._styles()
        self._header()
        self._workspace()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda _: self.stop())
        root.bind("<Control-l>", lambda _: self.entry.focus_set())
        root.bind("<Control-s>", lambda _: self.export())
        self.entry.focus_set()

    def _styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=(FONT, 10), background=WHITE, foreground=INK)
        style.configure(
            "TButton",
            background=WHITE,
            foreground=INK,
            padding=(10, 7),
            bordercolor=LINE,
            lightcolor=WHITE,
            darkcolor=WHITE,
            relief="solid",
            font=(FONT, 10, "bold"),
        )
        style.map(
            "TButton",
            background=[("active", WASH)],
            foreground=[("disabled", "#91a1a9")],
        )
        style.configure(
            "Primary.TButton",
            background=TEAL,
            foreground=WHITE,
            bordercolor=TEAL,
            lightcolor=TEAL,
            darkcolor=TEAL,
            padding=(16, 10),
        )
        style.map(
            "Primary.TButton",
            background=[("active", "#005f54")],
            foreground=[("active", WHITE)],
        )
        style.configure("TEntry", fieldbackground=WHITE, bordercolor=LINE, padding=8)
        style.configure("TSpinbox", fieldbackground=WHITE, bordercolor=LINE, padding=3)
        style.configure("TNotebook", borderwidth=0, tabmargins=0)
        style.configure(
            "TNotebook.Tab",
            padding=(16, 10),
            lightcolor=WHITE,
            darkcolor=WHITE,
            bordercolor=LINE,
            foreground=MUTED,
            font=(FONT, 10, "bold"),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            padding=[("selected", (16, 10))],
            background=[("selected", WASH)],
            foreground=[("selected", TEAL)],
        )
        style.configure("Treeview", rowheight=32, fieldbackground=WHITE)
        style.map(
            "Treeview", background=[("selected", WASH)], foreground=[("selected", INK)]
        )
        style.configure("Treeview.Heading", background=PAPER, font=(FONT, 10, "bold"))

    def _header(self):
        head = tk.Frame(self.root, bg=WHITE, padx=24, pady=14)
        head.pack(fill="x")
        brand = tk.Frame(head, bg=WHITE)
        brand.pack(fill="x")
        mark = tk.Canvas(brand, width=39, height=36, bg=WHITE, highlightthickness=0)
        mark.pack(side="left")
        mark.create_line([8, 20, 26, 7, 29, 28, 8, 20], width=3, fill=TEAL)
        for x, y in ((8, 20), (26, 7), (29, 28)):
            mark.create_oval(
                x - 5, y - 5, x + 5, y + 5, fill=WHITE, outline=TEAL, width=3
            )
        label(brand, "Naive Backlink", 16, INK, True).pack(side="left", padx=(6, 10))
        label(brand, "v" + __version__, 9, MUTED).pack(side="left")
        self.save = button(brand, "Export JSON", self.export)
        self.save.pack(side="right")
        self.save.configure(state="disabled")
        cache = button(brand, "Cache", self.cache_dialog)
        cache.pack(side="right", padx=8)
        demo = button(brand, "Offline demo", lambda: self.start(True))
        demo.pack(side="right")
        row = tk.Frame(head, bg=WHITE)
        row.pack(fill="x", pady=(14, 10))
        self.run = button(row, "Check links", self.start, True)
        self.run.pack(side="right", padx=(10, 0))
        self.entry = ttk.Entry(row, textvariable=self.url, font=(FONT, 12))
        self.entry.pack(fill="x", expand=True)
        self.entry.bind("<Return>", lambda _: self.start() if not self.worker else None)
        self.controls.extend([self.entry, cache, demo])
        options = tk.Frame(head, bg=WHITE)
        options.pack(fill="x")
        for key, title, minimum, maximum in (
            ("max_hops", "Hops", 0, 12),
            ("max_outlinks", "Links / page", 1, 500),
            ("timeout", "Timeout (s)", 1, 300),
        ):
            label(options, title, 10, MUTED).pack(side="left", padx=(0, 6))
            spin = ttk.Spinbox(
                options,
                textvariable=self.settings[key],
                from_=minimum,
                to=maximum,
                width=5,
            )
            spin.pack(side="left", padx=(0, 18))
            self.controls.append(spin)
        for name, var in (
            ("Only rel=me", self.flags["only_rel_me"]),
            ("Known sites", self.flags["only_whitelist"]),
            ("Browser fallback", self.flags["use_playwright_as_fallback"]),
            ("Refresh", self.refresh),
        ):
            check = ttk.Checkbutton(options, text=name, variable=var)
            check.pack(side="left", padx=(0, 10))
            self.controls.append(check)
        tk.Frame(self.root, bg=LINE, height=1).pack(fill="x")

    def _workspace(self):
        foot = tk.Frame(self.root, bg=PAPER, padx=24, pady=10)
        foot.pack(side="bottom", fill="x")
        self.busy = ttk.Progressbar(foot, mode="indeterminate", length=140)
        label(foot, textvariable=self.status, bg=PAPER, color=MUTED).pack(
            side="left", fill="x", expand=True
        )
        work = tk.Frame(self.root, bg=PAPER)
        work.pack(fill="both", expand=True, padx=22, pady=(18, 0))
        work.rowconfigure(0, weight=1)
        work.columnconfigure(0, weight=1)
        sidebar = tk.Frame(
            work, bg=WHITE, width=324, highlightbackground=LINE, highlightthickness=1
        )
        sidebar.grid(row=0, column=1, sticky="nsew", padx=(16, 0))
        sidebar.pack_propagate(False)
        self._inspector(sidebar)
        left = tk.Frame(work, bg=WHITE, highlightbackground=LINE, highlightthickness=1)
        left.grid(row=0, column=0, sticky="nsew")
        self.tabs = ttk.Notebook(left)
        self.tabs.pack(fill="both", expand=True)
        frame, table, log = [tk.Frame(self.tabs, bg=WHITE) for _ in range(3)]
        for panel, title in (
            (frame, "Link map"),
            (table, "Evidence"),
            (log, "Activity"),
        ):
            self.tabs.add(panel, text=title)
        toolbar = tk.Frame(frame, bg=WHITE, padx=14, pady=8)
        toolbar.pack(side="bottom", fill="x")
        for kind in ("strong", "weak", "indirect"):
            label(toolbar, "●  " + kind.capitalize(), 10, COLORS[kind], True).pack(
                side="left", padx=(0, 14)
            )
        for caption, factor in (("+", 1.2), ("Reset", 0), ("−", 1 / 1.2)):
            zoom = button(toolbar, caption, lambda f=factor: self.map.scale_view(f))
            zoom.configure(width=5 if factor == 0 else 2)
            zoom.pack(side="right", padx=1)
        self.map: LinkMap = LinkMap(frame, self.select)
        self.map.pack(fill="both", expand=True)
        self.map.bind("<Down>", lambda _: self.select(self.map.selected + 1))
        self.map.bind("<Up>", lambda _: self.select(self.map.selected - 1))
        self.tree = ttk.Treeview(
            table, columns=("kind", "source", "points"), selectmode="browse"
        )
        for key, name, width in (
            ("#0", "Page", 230),
            ("kind", "Evidence", 90),
            ("source", "Source", 112),
            ("points", "Points", 60),
        ):
            self.tree.heading(key, text=name, anchor="w")
            self.tree.column(key, width=width, stretch=key == "#0")
        bar = ttk.Scrollbar(table, command=self.tree.yview)
        bar.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._from_tree)
        self.log = scroll_text(
            log, font=("Consolas", 10), bg=WHITE, padx=12, pady=10, height=5
        )

    def _inspector(self, sidebar):
        score = tk.Frame(sidebar, bg=WHITE, padx=16, pady=14)
        score.pack(fill="x")
        self.ring = tk.Canvas(
            score, bg=WHITE, width=92, height=92, highlightthickness=0
        )
        self.ring.pack(side="left", padx=(0, 14))
        label(score, "LINK SCORE", 9, MUTED, True).pack(pady=(6, 0), fill="x")
        self.rating = label(score, "Waiting", 15, INK, True)
        self.rating.pack(fill="x")
        self.count = label(score, "No checks yet", 9, MUTED)
        self.count.pack(fill="x")
        tk.Frame(sidebar, bg=LINE, height=1).pack(fill="x")
        details = tk.Frame(sidebar, bg=WHITE, padx=17, pady=14)
        details.pack(fill="both", expand=True)
        label(details, "LINK INSPECTOR", 9, MUTED, True).pack(fill="x")
        self.name = label(
            details, "Select a link", 12, INK, True, wraplength=284, justify="left"
        )
        self.name.pack(fill="x", pady=(6, 3))
        self.kind = label(details, "Explore the map or evidence list.", 10, TEAL, True)
        self.kind.pack(fill="x", pady=(0, 10))
        actions = tk.Frame(details, bg=WHITE)
        actions.pack(side="bottom", fill="x", pady=(12, 0))
        self.open_button = button(actions, "Open page", self.open_page)
        self.copy_button = button(actions, "Copy URL", self.copy)
        for action in (self.open_button, self.copy_button):
            action.pack(side="left", padx=(0, 8))
            action.configure(state="disabled")
        self.detail = scroll_text(
            details, font=(FONT, 10), bg=PAPER, padx=10, pady=8, height=2
        )
        self.detail.tag_configure(
            "heading", font=(FONT, 9, "bold"), foreground=MUTED, spacing1=4, spacing3=3
        )
        self.detail.tag_configure("code", font=("Consolas", 10), foreground=INK)
        self._score()

    def _score(self):
        self.ring.delete("all")
        self.ring.create_oval(8, 8, 84, 84, outline="#e4edef", width=8)
        value = "–"
        if self.result:
            score = self.result.score
            value = str(score)
            self.ring.create_arc(
                8,
                8,
                84,
                84,
                start=90,
                extent=-min(359.99, 3.6 * score),
                style="arc",
                outline=TEAL,
                width=8,
            )
            self.rating.configure(text=self.result.label.capitalize() + " evidence")
            self.count.configure(
                text=f"{len(self.result.evidence)} links  ·  {len(self.result.pages)} page visits"
            )
        else:
            self.rating.configure(text="Waiting")
            self.count.configure(text="No checks yet")
        self.ring.create_text(46, 45, text=value, fill=INK, font=(FONT, 19, "bold"))

    def _write(self, widget, text, clear=False):
        widget.configure(state="normal")
        if clear:
            widget.delete("1.0", "end")
        widget.insert("end", text)
        widget.configure(state="disabled")
        widget.see("end")

    def _from_tree(self, _event):
        picked = self.tree.selection()
        if picked and int(picked[0]) != self.map.selected:
            self.select(int(picked[0]))

    def select(self, index: int):
        """Keep the map, evidence tree and exact return-link inspector in sync."""
        if not self.result or not 0 <= index < len(self.result.evidence):
            return
        self.map.selected = index
        self.map.draw()
        self.tree.selection_set(str(index))
        self.tree.see(str(index))
        ev = self.result.evidence[index]
        kind = ev.classification or "weak"
        self.name.configure(text=compact(ev.target.url)[:70])
        self.kind.configure(
            text=f"{kind.capitalize()}   ·   +{self.credits[index]} points   ·   {ev.surface}",
            fg=COLORS[kind],
        )
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", "PATH\n", "heading")
        self.detail.insert("end", "\n→ ".join(map(compact, ev.path)) + "\n\n")
        if ev.link:
            self.detail.insert("end", "RETURN LINK\n", "heading")
            self.detail.insert(
                "end", ev.link.html or f"{ev.link.field_name}\n{ev.link.href}", "code"
            )
        if not self.credits[index]:
            self.detail.insert("end", "\n\nAlready at the score cap.")
        self.detail.configure(state="disabled")
        self.open_button.configure(state="disabled" if self.demo else "normal")
        self.copy_button.configure(state="normal")

    def _clear(self):
        self.result = None
        self._score()
        self.map.records = []
        self.map.selected = -1
        self.map.message = "Looking for links…"
        self.map.scale_view(0)
        self.tree.delete(*self.tree.get_children())
        self._write(self.log, "", True)
        self._write(self.detail, "", True)
        self.name.configure(text="Checking…")
        self.kind.configure(text="See Activity for progress.", fg=TEAL)
        for action in (self.copy_button, self.open_button, self.save):
            action.configure(state="disabled")

    def show(self, result: Result):
        """Populate every view from the same serializable API result."""
        self.result = result
        self._score()
        self.credits = []
        parents: dict[str, str] = {}
        for i, (ev, credit) in enumerate(contributions(result.evidence)):
            self.credits.append(credit)
            parents[ev.target.url] = self.tree.insert(
                parents.get(ev.path[-2], ""),
                "end",
                iid=str(i),
                open=True,
                text=compact(ev.target.url),
                values=(ev.classification, ev.surface, f"+{credit}"),
            )
        self.map.records = result.evidence
        self.map.focus_set()
        if result.evidence:
            self.select(0)
        else:
            self.map.message = (
                "No backlinks found."
                if not result.errors
                else "No evidence. See Activity for errors."
            )
            self.map.draw()
            self.name.configure(text="No evidence")
            self.kind.configure(text="Review the Activity tab.")
        if self.demo:
            for page in result.pages:
                self._write(self.log, f"{page.surface}  ·  {page.url}\n")
        for error in result.errors:
            self._write(self.log, error + "\n")
        prefix = (
            "Offline demo   ·   Fictional profiles" if self.demo else "Check complete"
        )
        hint = (
            "Select a link to inspect its evidence."
            if result.evidence
            else "Open Activity to review the crawl."
        )
        self.status.set(f"{prefix}   ·   {len(result.errors)} errors   ·   {hint}")
        self.save.configure(state="normal")

    def start(self, demo=False):
        """Start a live check or run the entirely local example."""
        if self.worker:
            return
        try:
            url = "" if demo else input_url(self.url.get())
            options: dict[str, Any] = {
                name: var.get() for name, var in self.flags.items()
            }
            if not demo:
                for name, variable in self.settings.items():
                    options[name] = (
                        float(variable.get())
                        if name == "timeout"
                        else int(variable.get())
                    )
                if self.refresh.get():
                    options.update(cache_enabled=True, refresh=True)
                elif self.config["cache"]["refresh"]:
                    options.update(refresh=False)
        except ValueError as exc:
            self.status.set(str(exc))
            return
        if self.demo and not demo and self.result and url == self.result.origin_url:
            self.status.set(
                "Replace Alice’s demo address with your own site to run a live check."
            )
            self.entry.select_range(0, "end")
            return
        self.demo = demo
        self._clear()
        self.tabs.select(0)
        self.status.set("Checking links…   ·   Esc to stop")
        for widget in self.controls:
            widget.configure(state="disabled")
        self.run.configure(text="Stop", command=self.stop)
        self.busy.pack(side="right")
        self.busy.start()
        self.worker = Worker()
        self.worker.start(url, options, demo)
        self.root.after(30, self._poll)

    def _poll(self):
        if not self.worker:
            return
        for _ in range(100):
            try:
                kind, payload = self.worker.events.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self._write(self.log, payload + "\n")
                continue
            self.worker = None
            self.busy.stop()
            self.busy.pack_forget()
            for widget in self.controls:
                widget.configure(state="normal")
            self.run.configure(text="Check links", command=self.start)
            if kind == "done":
                if self.demo:
                    self.url.set(payload.origin_url)
                self.show(payload)
            else:
                self.map.message = (
                    "Stopped." if kind == "stop" else "Check failed. See Activity."
                )
                self.map.draw()
                self.status.set(payload or self.map.message)
                self.name.configure(text=self.map.message)
                if payload:
                    self._write(self.log, payload + "\n")
            return
        self.root.after(35, self._poll)

    def stop(self):
        """Request cancellation on the worker's own loop."""
        if self.worker:
            self.worker.stop()

    def close(self):
        """Release Tk resources without blocking on a remote host."""
        self.stop()
        self.root.destroy()

    def copy(self):
        """Copy the selected address."""
        if self.result and self.map.selected >= 0:
            self.root.clipboard_clear()
            self.root.clipboard_append(
                self.result.evidence[self.map.selected].target.url
            )
            self.status.set("URL copied.")

    def open_page(self):
        """Open a live result only on explicit request."""
        if not self.demo and self.result and self.map.selected >= 0:
            webbrowser.open(self.result.evidence[self.map.selected].target.url)

    def export(self):
        """Save the same JSON representation as the crawl command."""
        if self.result:
            dest = filedialog.asksaveasfilename(
                parent=self.root,
                defaultextension=".json",
                filetypes=[("JSON", "*.json")],
            )
            if dest:
                try:
                    Path(dest).write_text(
                        json.dumps(asdict(self.result), indent=2) + "\n",
                        encoding="utf-8",
                    )
                    self.status.set(f"Saved {dest}")
                except OSError as exc:
                    self.status.set(str(exc))

    def cache_dialog(self):
        """Show cache location and size before offering to clear it."""
        try:
            with closing(
                FileCache(CacheConfig(directory=self.config["cache"]["directory"]))
            ) as cache:
                stats = cache.stats()
                text = f"{stats['items']} entries   ·   {int(stats['bytes']) / 1024:.0f} KiB\n{stats['directory']}\n\nClear this disposable cache?"
                if messagebox.askyesno(
                    "HTTP cache", text, parent=self.root, default="no"
                ):
                    cache.clear_all()
                    self.status.set("Cache cleared.")
        except OSError as exc:
            self.status.set(str(exc))


def launch(url: str | None = None, demo: bool = False) -> int:
    """Open an optional desktop window without importing Tk on CLI-only systems."""
    try:
        root = tk.Tk()
        app = App(root, url)
        if demo:
            app.start(True)
        root.mainloop()
    except (tk.TclError, ValueError, OSError) as exc:
        logging.error("Cannot start desktop app: %s", exc)
        return 1
    return 0
