"""A selectable tree of observed paths, drawn with native Tk primitives."""

from __future__ import annotations

import sys
import tkinter as tk
from collections import defaultdict
from collections.abc import Callable
from tkinter.font import Font
from urllib.parse import urlsplit

from naive_backlink.models import EvidenceRecord

INK = "#172e39"
MUTED = "#536b77"
TEAL = "#007768"
PURPLE = "#7450b3"
AMBER = "#a05814"
LINE = "#d6e0e2"
PAPER = "#f6f9fa"
COLORS = {"strong": TEAL, "weak": AMBER, "indirect": PURPLE, "origin": INK}
FONT = "Segoe UI" if sys.platform == "win32" else "Helvetica"


def layout(records: list[EvidenceRecord]) -> dict[str, tuple[int, float]]:
    """Assign one row per leaf and center parents over their children."""
    if not records:
        return {}
    children: dict[str, list[str]] = defaultdict(list)
    for item in records:
        children[item.path[-2]].append(item.target.url)
    positions: dict[str, tuple[int, float]] = {}
    leaf = 0
    todo = [(records[0].path[0], 0, False)]
    while todo:
        url, depth, done = todo.pop()
        nodes = children.get(url, [])
        if not nodes:
            positions[url] = (depth, float(leaf))
            leaf += 1
        elif done:
            positions[url] = (
                depth,
                (positions[nodes[0]][1] + positions[nodes[-1]][1]) / 2,
            )
        else:
            todo.append((url, depth, True))
            todo.extend((node, depth + 1, False) for node in reversed(nodes))
    return positions


def compact(url: str) -> str:
    """Keep account names visible beside their host."""
    parts = urlsplit(url)
    return parts.netloc + parts.path.rstrip("/")


class LinkMap(tk.Canvas):
    """Select a node, drag the background to pan, or change zoom with the toolbar."""

    def __init__(self, parent, select: Callable[[int], None]):
        super().__init__(
            parent, background=PAPER, highlightthickness=0, width=400, height=280
        )
        self.select = select
        self.records: list[EvidenceRecord] = []
        self.selected = -1
        self.zoom = 1.0
        self.message = "Enter a site or try the offline demo."
        self.bind("<Configure>", lambda _: self.draw())
        self.bind("<ButtonPress-1>", lambda e: self.scan_mark(e.x, e.y))
        self.bind("<B1-Motion>", lambda e: self.scan_dragto(e.x, e.y, gain=1))
        self.bind(
            "<MouseWheel>",
            lambda e: self.yview_scroll(-1 if e.delta > 0 else 1, "units"),
        )

    def scale_view(self, factor: float) -> None:
        """Reset to fit with zero or adjust the current zoom level."""
        self.zoom = min(1.75, max(0.65, self.zoom * factor)) if factor else 1.0
        self.draw()
        if not factor:
            self.xview_moveto(0)
            self.yview_moveto(0)

    def draw(self) -> None:
        """Draw the entire selected result, with scrollable overflow for deep graphs."""
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        positions = layout(self.records)
        if not positions:
            self.configure(scrollregion=(0, 0, width, height))
            self.create_text(
                width / 2, height / 2, text=self.message, font=(FONT, 12), fill=MUTED
            )
            return
        cols = max(p[0] for p in positions.values()) + 1
        rows = int(max(p[1] for p in positions.values())) + 1
        z = self.zoom * min(1, max(0.76, (width - 40) / (cols * 244 - 56)))
        if len(positions) > 90:
            z = max(z, 0.85)
        span = max(width, (cols * 244 - 56) * z + 40)
        tall = max(height, rows * 102 * z + 50)
        self.configure(scrollregion=(0, 0, span, tall))
        dx = min((span - 188 * z - 40) / (cols - 1), 288 * z)
        dy = min((tall - 120 * z) / max(rows - 1, 1), 152 * z)
        centers = {
            url: (
                span / 2 + (col - (cols - 1) / 2) * dx,
                tall / 2 + (row - (rows - 1) / 2) * dy,
            )
            for url, (col, row) in positions.items()
        }
        for gx in range(14, min(int(span), width), 24):
            for gy in range(14, min(int(tall), height), 24):
                self.create_line(gx, gy, gx + 2, gy, fill="#dfe7e9", width=2)
        for item in self.records:
            x, y = centers[item.path[-2]]
            a, b = centers[item.target.url]
            tint = COLORS[item.classification or "origin"]
            self.create_line(
                [x + 94 * z, y, (x + a) / 2, y, (x + a) / 2, b, a - 94 * z, b],
                smooth=True,
                fill=tint,
                width=2,
                dash=(5, 4) if item.hops > 1 else (),
            )
            self.create_oval(
                a - 94 * z - 4, b - 4, a - 94 * z + 4, b + 4, fill=tint, outline=""
            )
        root = self.records[0].path[0]
        self._node(root, centers[root], z, -1, "origin")
        for i, item in enumerate(self.records):
            self._node(
                item.target.url,
                centers[item.target.url],
                z,
                i,
                item.classification or "weak",
            )

    def _node(self, url, center, z, index, kind):
        x, y = center
        left, right = x - 94 * z, x + 94 * z
        top, bottom = y - 43 * z, y + 43 * z
        key = f"node-{index}"
        color = COLORS[kind]
        origin = index < 0
        active = index == self.selected and not origin

        def box(pad, fill):
            x0, t, r, b = left - pad, top - pad, right + pad, bottom + pad
            d = 12 * z
            self.create_polygon(
                x0 + d,
                t,
                r - d,
                t,
                r,
                t,
                r,
                t + d,
                r,
                b - d,
                r,
                b,
                r - d,
                b,
                x0 + d,
                b,
                x0,
                b,
                x0,
                b - d,
                x0,
                t + d,
                x0,
                t,
                smooth=True,
                fill=fill,
                tags=key,
            )

        if active:
            box(5, "#c6eae4" if kind == "strong" else "#ded8ef")
        box(2 if active else 1, color if active or origin else "#c4d4d8")
        box(0, color if origin else "white")
        fg = "white" if origin else INK
        text = "Origin" if origin else kind.capitalize()
        self.create_oval(
            left + 14 * z,
            y - 27 * z,
            left + 22 * z,
            y - 19 * z,
            fill="#7ae2d2" if origin else color,
            outline="",
            tags=key,
        )
        self.create_text(
            left + 29 * z,
            y - 24 * z,
            anchor="w",
            text=text.upper(),
            fill="#a6eee2" if origin else color,
            font=(FONT, -max(9, int(11 * z)), "bold"),
            tags=key,
        )
        parts = urlsplit(url)
        for value, offset, size, weight, shade in (
            (parts.netloc, 0, 15, "bold", fg),
            (
                parts.path.rstrip("/") or "/",
                22,
                13,
                "normal",
                "#c0dadd" if origin else MUTED,
            ),
        ):
            face = (FONT, -max(9, int(size * z)), weight)
            font = Font(self, font=face)
            if font.measure(value) > 159 * z:
                value = value[:35]
                while value and font.measure(value + "…") > 159 * z:
                    value = value[:-1]
                value += "…"
            self.create_text(
                left + 14 * z,
                y + offset * z,
                anchor="w",
                text=value,
                fill=shade,
                font=face,
                tags=key,
            )
        if not origin:
            self.tag_bind(key, "<Button-1>", lambda _: self.select(index))
            self.tag_bind(key, "<Enter>", lambda _: self.configure(cursor="hand2"))
            self.tag_bind(key, "<Leave>", lambda _: self.configure(cursor=""))
