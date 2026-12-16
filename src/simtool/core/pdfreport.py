"""Common template of every PDF report (REQ-GEN-022).

Every report built with :class:`PdfReport` has the same cover, a table of contents with page numbers, the same
header and footer on every page («Page x of y», date of the report, simtool version) and numbered sections and
figures. A module only says what goes in it::

    rep = PdfReport("Simulation report", project, theme)
    rep.section("Summary of the cases")
    rep.table(columns, rows, "Summary of the cases", landscape=True)
    rep.section("Cases")
    rep.subsection("C-01 · All-out")
    rep.figure(fig, "Speed along the route")
    pdf_bytes = rep.build()
"""
from __future__ import annotations

import datetime as _dt
import io
import logging
import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402

from . import figstyle
from ..i18n import tr  # noqa: E402
from .pdfoutline import add_outline  # noqa: E402

A4 = (8.27, 11.69)
INK, INK2, MUTED, LINE, SOFT = "#161B22", "#444C56", "#57606A", "#D9DDE3", "#F4F5F7"
M = 0.6                    # page margin (in)
HEAD_H, FOOT_H = 0.55, 0.45
LOGO_BOX = {"small": (1.3, 0.38), "medium": (1.8, 0.52), "large": (2.4, 0.7)}
TEXT_W = A4[0] - 2 * M     # text width of a portrait page (in)
BODY_FS, BODY_LH, PARA_GAP = 9.0, 0.205, 0.1
CAP_FS, CAP_LH = 8.5, 0.165
HEAD_STEP = {1: 0.42, 2: 0.36, 3: 0.32}       # height of a heading of each level (in)


def _fmt(v):
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, float):
        if not math.isfinite(v):
            return "—"
        if v != 0 and abs(v) < 0.01:
            return f"{v:.3g}"
        return f"{v:.1f}" if abs(v) >= 10 else f"{v:.2f}"
    return "—" if v is None or v == "" else str(v)


# ------------------------------------------------------------------ figures drawn in parallel (REQ-PERF-058)
_POOL = None
_WORKERS = 0                # workers of the current pool
_IN_FLIGHT_PER_WORKER = 2   # figures sent to the pool and not finished, per worker (memory bound with ~100 figures)
_log = logging.getLogger(__name__)


def _png(fig) -> bytes:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    if not hasattr(fig.canvas, "get_renderer"):            # unpickled or closed: give it a drawing canvas
        FigureCanvasAgg(fig)
    figstyle.finish(fig)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, facecolor="white", bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    return buf.getvalue()


def _render_png(data: bytes, lang: str | None = None) -> bytes:
    """Worker: a pickled figure → PNG with the common finish, in the language of the report that sent it (a
    worker process does not see a language forced in the main process, REQ-GEN-089)."""
    import pickle
    from .. import i18n
    figstyle.use()                                       # fonts registered in the worker (bundled and company)
    if lang is None:
        return _png(pickle.loads(data))
    with i18n.forced(lang):
        return _png(pickle.loads(data))


def _pool():
    """Process pool for the figures: as many workers as cores minus one (at most 4, so that a project with many
    figures does not run out of memory); none with one core or when SIMTOOL_PDF_WORKERS=1."""
    global _POOL, _WORKERS
    import os
    n = os.environ.get("SIMTOOL_PDF_WORKERS")
    workers = int(n) if n and n.isdigit() else min(4, max(1, (os.cpu_count() or 1) - 1))
    if workers <= 1:
        return None
    if _POOL is None:
        import multiprocessing as mp
        from concurrent.futures import ProcessPoolExecutor
        try:
            _POOL = ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("spawn"))
            _WORKERS = workers
        except (OSError, ValueError):
            return None
    return _POOL


def _drop_pool():
    """Discards the pool (a worker died or it cannot take more work): it is rebuilt next time."""
    global _POOL
    pool, _POOL = _POOL, None
    if pool is not None:
        try:
            pool.shutdown(wait=False, cancel_futures=True)
        except Exception:                        # noqa: BLE001 - already broken
            pass


def render_bytes(project: dict | None) -> bytes | None:
    """The 3D picture of the vehicle that the application adds to the project it sends for a report (REQ-GEN-079):
    ``_render_png``, a PNG as base64 or as a data URL; None when there is none or it is not a PNG."""
    import base64
    raw = (project or {}).get("_render_png") if isinstance(project, dict) else None
    if not isinstance(raw, str) or not raw:
        return None
    try:
        data = base64.b64decode(raw.split(",", 1)[1] if raw.startswith("data:") else raw, validate=False)
    except (ValueError, IndexError):
        return None
    return data if data[:8] == b"\x89PNG\r\n\x1a\n" else None


def render_png(project: dict | None):
    """The picture of :func:`render_bytes` as an image array for matplotlib, or None."""
    import io
    data = render_bytes(project)
    if data is None:
        return None
    try:
        return plt.imread(io.BytesIO(data), format="png")
    except Exception:                                    # noqa: BLE001  a broken picture leaves the cover as before
        return None


class PdfReport:
    def __init__(self, title: str, project: dict, theme: dict | None = None, description: str = "",
                 author: str | None = None, revision: str | None = None, draft: bool = False):
        from .. import __version__
        from .project import FORMAT_VERSION
        figstyle.use()                             # REQ-GEN-084: the company font, if one was uploaded
        from .. import i18n
        self._lang = i18n.current()                # REQ-GEN-089: the language of this report, also in the workers
        self.title = tr(title)                     # REQ-GEN-089: in the language of the reports
        self.project = project or {}
        self.theme = theme or figstyle.theme()
        p = self.project.get("project") or {}
        self.meta = {
            "project": p.get("name") or tr("Untitled project"),
            "vehicle": (self.project.get("vehicle") or {}).get("name") or "",
            "author": author if author is not None else (p.get("author") or ""),
            "company": self.theme.get("company") or "",
            "date": _dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "version": __version__,
            "format": FORMAT_VERSION,
            "description": tr(description) or p.get("description") or "",
            "revision": revision,                  # code of the report revision (REQ-PERF-048), on the cover and every footer
        }
        self.draft = bool(draft)                   # preview (REQ-PERF-069): «DRAFT» on every page, no revision
        self.render = render_png(self.project)     # REQ-GEN-079: 3D picture of the vehicle for the cover
        c = self.theme.get("colors") or {}
        self.primary, self.accent = c.get("primary", "#0B3F75"), c.get("accent", "#A8AD00")
        self.items: list[dict] = []
        self._sec = 0
        self._sub = 0
        self._fig = 0
        self._tab = 0
        self._in_flight: list = []                 # futures of the figures still being drawn in the pool

    # ------------------------------------------------------------------ content
    def section(self, title: str):
        self._sec += 1
        self._sub = 0
        self.items.append({"kind": "heading", "level": 1, "num": f"{self._sec}", "title": tr(title)})

    def subsection(self, title: str, new_page: bool = False):
        """A subsection heading. ``new_page``: the subsection starts at the top of a new page (e.g. each case of the
        results or of the thermal validation, REQ-PERF-099, REQ-THERM-053); right after its section title it stays
        on the page where the section starts."""
        self._sub += 1
        self._subsub = 0
        self.items.append({"kind": "heading", "level": 2, "num": f"{self._sec}.{self._sub}", "title": tr(title),
                           "new_page": bool(new_page)})

    def subsubsection(self, title: str):
        """A third-level heading (e.g. the parts of a case, REQ-PERF-100): in the bookmarks, not in the contents."""
        self._subsub = getattr(self, "_subsub", 0) + 1
        self.items.append({"kind": "heading", "level": 3, "num": f"{self._sec}.{self._sub}.{self._subsub}",
                           "title": tr(title)})

    def figure(self, fig, caption: str):
        """Adds a matplotlib figure (finished with the common style) on its own page. The figure is drawn in a pool
        of processes, on several cores (REQ-PERF-058), and collected when the report is built."""
        self._fig += 1
        item = {"kind": "figure", "caption": f"{tr('Figure')} {self._fig} — {tr(caption)}"}
        pool = _pool()
        if pool is not None:
            try:
                import pickle
                item["data"] = pickle.dumps(fig)  # kept to draw it here if the pool fails (see _collect)
                plt.close(fig)
                self._wait_room()
                item["future"] = pool.submit(_render_png, item["data"], self._lang)
                item["pool"] = pool
                self._in_flight.append(item["future"])
                self.items.append(item)
                return
            except Exception:                    # noqa: BLE001 - not picklable or broken pool: drawn here
                _drop_pool()
        from matplotlib import image as mpimg
        png = _render_png(item.pop("data")) if "data" in item else _png(fig)
        item["img"] = mpimg.imread(io.BytesIO(png), format="png")
        self.items.append(item)

    def _wait_room(self):
        """Limits the figures in flight (at most 2 per worker): above the limit, waits until one finishes before
        sending the next, so that the pickled figures do not pile up in the pool."""
        from concurrent.futures import FIRST_COMPLETED, wait
        limit = max(1, _IN_FLIGHT_PER_WORKER * (_WORKERS or 1))
        self._in_flight = [f for f in self._in_flight if not f.done()]
        while len(self._in_flight) >= limit:
            done, _ = wait(self._in_flight, return_when=FIRST_COMPLETED)
            self._in_flight = [f for f in self._in_flight if f not in done]

    def _collect(self):
        """Images of the figures drawn in parallel. If the pool fails (a worker died, BrokenProcessPool or any other
        error), the pool is discarded and that figure and the pending ones are drawn here, in the main process."""
        from matplotlib import image as mpimg
        broken, failed, redrawn = None, set(), 0
        for it in self.items:
            fut, pool = it.pop("future", None), it.pop("pool", None)
            if fut is None:
                continue
            png = None
            if id(pool) not in failed:
                try:
                    png = fut.result()
                except Exception as exc:          # noqa: BLE001 - a worker died: the pool is rebuilt next time
                    broken = exc
                    failed.add(id(pool))
                    if pool is _POOL:
                        _drop_pool()
            elif fut.done() and not fut.cancelled() and fut.exception() is None:
                png = fut.result()                # finished before the pool broke
            if png is None:
                fut.cancel()
                png = _render_png(it["data"], self._lang)
                redrawn += 1
            it.pop("data", None)
            it["img"] = mpimg.imread(io.BytesIO(png), format="png")
        self._in_flight = []
        if redrawn:
            _log.warning("PDF report «%s»: the pool of processes failed (%s); %d figure(s) redrawn in the main "
                         "process", self.title, broken, redrawn)

    def image(self, png: bytes, caption: str, landscape: bool = True):
        """A raster image (e.g. a diagram drawn by the application, REQ-PERF-030) as a numbered figure on its own
        page, landscape by default, fitted to the page."""
        from matplotlib import image as mpimg
        self._fig += 1
        self.items.append({"kind": "figure", "img": mpimg.imread(io.BytesIO(png), format="png"),
                           "caption": f"{tr('Figure')} {self._fig} — {tr(caption)}", "landscape": landscape, "own_page": True})

    def table(self, columns: list[str], rows: list[list], caption: str, landscape: bool = False,
              status_col: int | list | None = None, transposed: bool = False, sign_col: int | list | None = None,
              red_cells=None):
        """A table. Alignment and typeface are decided per column: numeric columns right-aligned in monospace, text
        columns left-aligned (REQ-GEN-031). ``transposed``: one row per parameter and one column per item; the
        first column is left-aligned and the item columns have equal widths, centred. ``sign_col``: columns of signed
        differences, green when ≤ 0 (on time or early) and red when > 0 (late), as on the results page. ``red_cells``:
        (row, column) pairs drawn in red (e.g. temperatures above their limit, REQ-THERM-026)."""
        self._tab += 1
        sc = status_col if isinstance(status_col, (list, tuple, set)) else ([] if status_col is None else [status_col])
        sg = sign_col if isinstance(sign_col, (list, tuple, set)) else ([] if sign_col is None else [sign_col])
        self.items.append({"kind": "table", "columns": columns, "rows": rows, "landscape": landscape,
                           "caption": f"{tr('Table')} {self._tab} — {tr(caption)}", "status_cols": set(sc),
                           "sign_cols": set(sg), "transposed": transposed, "red": set(map(tuple, red_cells or ()))})

    def text(self, paragraphs: list[str] | str):
        """Body text as paragraphs; the template wraps and justifies them (REQ-GEN-032). Never break lines by hand."""
        if isinstance(paragraphs, str):
            paragraphs = [paragraphs]
        self.items.append({"kind": "text", "paragraphs": [tr(p) for p in paragraphs if p and str(p).strip()]})

    # ------------------------------------------------------------------ layout
    def _fig_h(self, img, avail_w=A4[0] - 2 * M, landscape=False):
        page_h = A4[0] if landscape else A4[1]
        return min(avail_w * img.shape[0] / img.shape[1], page_h - HEAD_H - FOOT_H - 1.6)

    def _pages(self):
        """Splits the content into pages (flow layout). Headings stay with what follows them; a main section starts a
        new page; figures, text and tables share a page while they fit; long tables continue on the next pages with
        their header repeated; landscape tables get their own landscape pages."""
        top = A4[1] - HEAD_H - 0.35
        cap = top - FOOT_H - 0.25
        pages, pending = [], []

        def heads_h(hs):
            return sum(HEAD_STEP[x["level"]] for x in hs)

        def open_page(landscape=False):
            pages.append({"blocks": [], "landscape": landscape, "used": 0.0})
            return pages[-1]

        for it in self.items:
            if it["kind"] == "heading":
                pending.append(it)
                continue
            new_section = any(x["level"] == 1 or x.get("new_page") for x in pending)
            last = pages[-1] if pages else None
            if it["kind"] == "table":
                land = it["landscape"]
                width = (A4[1] if land else A4[0]) - 2 * M
                lay = self._table_layout(it, width)
                pg_cap = (A4[0] - HEAD_H - 0.35 - FOOT_H - 0.25) if land else cap
                cap_n = len(_wrap_lines(it["caption"] + " (continued, 10/10)", width, CAP_FS, italic=True))
                fixed = 0.17 + CAP_LH * cap_n + lay["hdr_h"] + 0.3
                rows, hs = list(range(len(lay["rows"]))), lay["row_h"]
                part = 0
                chunks = []
                while True:
                    whole = heads_h(pending) + fixed + sum(hs)
                    if (last is None or new_section or last["landscape"] != land or part > 0 or
                            last["used"] + heads_h(pending) + fixed + (hs[0] if hs else 0) > pg_cap or
                            (last["used"] + whole > pg_cap and whole <= pg_cap)):     # a table that fits one page
                        #                                                            is not split

                        if not (part == 0 and last is not None and not last["blocks"]):
                            last = open_page(land)
                    room = pg_cap - last["used"] - heads_h(pending) - fixed
                    take, acc = 0, 0.0
                    while take < len(rows) and acc + hs[rows[take]] <= room:
                        acc += hs[rows[take]]
                        take += 1
                    take = max(take, 1) if rows else 0
                    sel, rows = rows[:take], rows[take:]
                    chunks.append((last, pending, sel, acc))
                    last["used"] += heads_h(pending) + fixed + sum(hs[k] for k in sel)
                    pending, new_section = [], False
                    part += 1
                    if not rows:
                        break
                for k, (pg, heads, sel, _) in enumerate(chunks):
                    cont = " " + tr(f"(continued, {k + 1}/{len(chunks)})") if k else ""
                    pg["blocks"].append((heads, {**it, "layout": lay, "sel": sel, "caption": it["caption"] + cont}))
                continue
            if it["kind"] == "figure" and it.get("own_page"):
                land = it.get("landscape", False)
                width = (A4[1] if land else A4[0]) - 2 * M
                it["cap_lines"] = _wrap_lines(it["caption"], width, CAP_FS, italic=True)
                last = open_page(land)
                last["blocks"].append((pending, it))
                last["used"] = cap + 1                     # nothing else on this page
                pending = []
                continue
            if it["kind"] == "text":
                it["layout"] = [_wrap_lines(p, TEXT_W, BODY_FS) for p in it["paragraphs"]]
                body = _text_h(it["layout"])
            else:
                it["cap_lines"] = _wrap_lines(it["caption"], TEXT_W, CAP_FS, italic=True)
                body = self._fig_h(it["img"]) + 0.38 + CAP_LH * len(it["cap_lines"])
            need = heads_h(pending) + body
            if last is None or new_section or last["landscape"] or last["used"] + need > cap:
                last = open_page()
            last["blocks"].append((pending, it))
            last["used"] += need
            pending = []
        if pending:
            pages.append({"blocks": [(pending, None)], "landscape": False, "used": 0})
        return pages

    def _table_layout(self, it, avail):
        """Column widths, font size, alignment per column and wrapped cells (REQ-GEN-031)."""
        cols = [tr(str(c)) for c in it["columns"]]
        src = [[_fmt(v) for v in r] for r in it["rows"]]      # English: the status colours look at these
        rows = [[tr(c) for c in r] for r in src]
        nc = len(cols)
        fs = 6.5 if nc > 14 else 7 if nc > 10 else 7.5
        num_col = [bool(rows) and j > 0 if it.get("transposed") else
                   bool(rows) and all(_is_num(r[j]) or r[j] == "—" for r in rows) and any(_is_num(r[j]) for r in rows)
                   for j in range(nc)]
        if it.get("transposed"):
            num_col = [False] * nc
        mono = [num_col[j] for j in range(nc)]
        meas = lambda t, j: _width(t, fs, mono=mono[j])  # noqa: E731
        if it.get("transposed") and nc > 1:
            first = max([_width(w_, fs) for r in rows for w_ in r[0].split()] + [_width(str(cols[0]), fs, bold=True)])
            need0 = max([meas(r[0], 0) for r in rows] + [first]) + 0.16
            w0 = min(max(need0, 1.2), avail * 0.42)
            widths = [w0] + [(avail - w0) / (nc - 1)] * (nc - 1)
        else:
            # natural width of each column (longest cell, at most ~3 in) and minimum width (longest word)
            nat = [min(max([meas(r[j], j) for r in rows] + [_width(str(cols[j]), fs - 0.5, bold=True) * 0.7, 0.35]),
                       3.0) + 0.14 for j in range(nc)]
            mins = [max([_width(w_, fs, mono=mono[j]) for r in rows for w_ in (r[j].split() or [""])] +
                        [_width(w_, fs - 0.5, bold=True) for w_ in str(cols[j]).split()] + [0.3]) + 0.14
                    for j in range(nc)]
            nat = [max(n, m) for n, m in zip(nat, mins)]   # a heading never breaks inside a word (longer in ES/VA)
            widths = _fit_widths(nat, mins, avail, grow=[not n for n in num_col])
        align = ["center" if it.get("transposed") and j > 0 else "right" if num_col[j] else "left" for j in range(nc)]
        cells = [[_wrap_text(v, cw - 0.12, fs, mono=mono[j]) for j, (v, cw) in enumerate(zip(r, widths))] for r in rows]
        line_h = fs * 0.0185
        row_h = [0.24 + line_h * (max(c.count("\n") for c in r) if r else 0) for r in cells]
        heads = [_wrap_text(str(c), cw - 0.12, fs - 0.5, bold=True) for c, cw in zip(cols, widths)]
        hdr_h = max(0.42, 0.18 + line_h * (1 + max(h.count("\n") for h in heads)))
        return {"widths": widths, "fs": fs, "rows": cells, "raw": src, "row_h": row_h, "heads": heads,
                "num_col": num_col, "mono": mono, "align": align, "hdr_h": hdr_h, "avail": avail}

    def build(self) -> bytes:
        self._collect()
        figstyle.use()
        pages = self._pages()
        heads_all = [(h, i) for i, pg in enumerate(pages) for heads, _ in pg["blocks"] for h in heads]
        toc = [(h, i) for h, i in heads_all if h["level"] <= 2]       # level 3 only in the bookmarks
        toc_per_page = 34
        n_toc = max(1, math.ceil(len(toc) / toc_per_page))
        first = 1 + n_toc + 1
        total = 1 + n_toc + len(pages)
        buf = io.BytesIO()
        self._links = []
        with PdfPages(buf) as pdf:
            info = pdf.infodict()
            info["Title"] = f"{self.title} — {self.meta['project']}"
            info["Author"] = self.meta["author"] or self.meta["company"] or "simtool"
            info["Creator"] = f"simtool {self.meta['version']}"
            self._save(pdf, self._cover())
            for k in range(n_toc):
                entries = toc[k * toc_per_page:(k + 1) * toc_per_page]
                self._save(pdf, self._toc([(h, first + i) for h, i in entries], k == 0, 2 + k), 2 + k, total)
            for i, pg in enumerate(pages):
                self._save(pdf, self._content(pg), first + i, total)
        # bookmarks of every section and subsection, and clickable contents (REQ-GEN-034)
        marks = [(h["level"], f"{h['num']}  {h['title']}", first + i) for h, i in heads_all]
        return add_outline(buf.getvalue(), marks, self._links)

    # ------------------------------------------------------------------ pages
    def _new(self, landscape=False):
        fig = plt.figure(figsize=A4[::-1] if landscape else A4)
        fig.patch.set_facecolor("white")
        return fig

    def _save(self, pdf, fig, page=None, total=None):
        if page is not None:
            self._chrome(fig, page, total)
        if self.draft:
            fig.text(0.5, 0.5, tr("DRAFT"), fontsize=120, weight="bold", color=self.primary, alpha=0.07, rotation=45,
                     ha="center", va="center", zorder=100)
        pdf.savefig(fig)
        plt.close(fig)

    def _chrome(self, fig, page, total):
        w, h = fig.get_size_inches()
        fig.text(M / w, 1 - 0.32 / h, self.title, fontsize=8.5, color=INK, weight="bold", va="center")
        fig.text(M / w, 1 - 0.48 / h, self.meta["project"], fontsize=7.5, color=MUTED, va="center")
        fig.add_artist(plt.Line2D([M / w, 1 - M / w], [1 - HEAD_H / h] * 2, color=LINE, lw=0.8))
        figstyle.logo_box(fig, w - M, h - HEAD_H + 0.1, 1.1, 0.3)
        fig.add_artist(plt.Line2D([M / w, 1 - M / w], [FOOT_H / h] * 2, color=LINE, lw=0.8))
        left = " · ".join(x for x in (self.meta["company"], f"simtool {self.meta['version']}",
                                      f"{tr('Rev.')} {self.meta['revision']}" if self.meta.get("revision") else "",
                                      tr("Draft, not a revision") if self.draft else "") if x)
        fig.text(M / w, 0.24 / h, left, fontsize=7, color=MUTED, va="center")
        fig.text(0.5, 0.24 / h, self.meta["date"], fontsize=7, color=MUTED, va="center", ha="center")
        fig.text(1 - M / w, 0.24 / h, tr(f"Page {page} of {total}"), fontsize=7, color=INK2, va="center", ha="right")

    def _cover(self):
        fig = self._new()
        w, h = fig.get_size_inches()
        size = LOGO_BOX.get(self.theme.get("logo_size", "medium"), LOGO_BOX["medium"])
        drawn = figstyle.logo_box(fig, M, h - M - size[1], size[0], size[1], anchor="left")
        if not drawn and self.meta["company"]:
            fig.text(M / w, 1 - (M + 0.3) / h, self.meta["company"], fontsize=14, weight="bold", color=self.primary)
        y = h - 3.3
        fig.add_artist(plt.Rectangle((M / w, y / h + 0.9 / h), 0.9 / w, 0.06 / h, color=self.accent, lw=0))
        fig.text(M / w, (y + 0.45) / h, self.title, fontsize=26, weight="bold", color=self.primary, va="bottom")
        fig.text(M / w, (y + 0.05) / h, self.meta["project"], fontsize=15, color=INK, va="bottom")
        if self.meta["description"]:
            fig.text(M / w, (y - 0.3) / h, self.meta["description"][:140], fontsize=9.5, color=INK2, va="top", wrap=True)
        rows = ([("Revision", self.meta["revision"])] if self.meta.get("revision") else []) + \
            [("Project", self.meta["project"]), ("Vehicle", self.meta["vehicle"]), ("Company", self.meta["company"]),
                ("Author", self.meta["author"]), ("Date of the report", self.meta["date"]),
                ("Software", f"simtool {self.meta['version']}"), ("Project file format", str(self.meta["format"]))]
        y0 = h - 6.0
        for k, (lab, val) in enumerate(rows):
            yy = (y0 - k * 0.34) / h
            fig.text(M / w, yy, tr(lab), fontsize=9, color=MUTED, va="center")
            fig.text((M + 2.0) / w, yy, val or "—", fontsize=10, color=INK, va="center")
            fig.add_artist(plt.Line2D([M / w, 1 - M / w], [yy - 0.17 / h] * 2, color=LINE, lw=0.6))
        if self.render is not None:                      # REQ-GEN-079: the vehicle under the table
            top, bottom = y0 - len(rows) * 0.34 - 0.15, 0.95
            ih, iw = self.render.shape[:2]
            bw, bh = w - 2 * M, max(0.5, top - bottom)
            k = min(bw / iw, bh / ih)
            dw, dh = iw * k, ih * k
            ax = fig.add_axes([(M + (bw - dw) / 2) / w, (bottom + (bh - dh) / 2) / h, dw / w, dh / h])
            ax.imshow(self.render, interpolation="antialiased")
            ax.set_axis_off()
        fig.add_artist(plt.Rectangle((0, 0), 1, 0.7 / h, color=self.primary, lw=0))
        fig.text(M / w, 0.35 / h, tr("simtool · Electrical modelling of railway vehicles"), fontsize=8.5, color="white",
                 va="center")
        fig.text(1 - M / w, 0.35 / h, tr(f"Generated {self.meta['date']}"), fontsize=8.5, color="white", va="center",
                 ha="right")
        return fig

    def _toc(self, entries, first, page_no=None):
        fig = self._new()
        w, h = fig.get_size_inches()
        top = h - HEAD_H - 0.45
        if first:
            fig.text(M / w, top / h, tr("Contents"), fontsize=17, weight="bold", color=self.primary, va="top")
        y = top - 0.65
        for head, page in entries:
            ind = 0 if head["level"] == 1 else 0.35
            fs = 10.5 if head["level"] == 1 else 9.5
            wt = "bold" if head["level"] == 1 else "normal"
            fig.text((M + ind) / w, y / h, f"{head['num']}   {head['title']}", fontsize=fs, weight=wt, color=INK,
                     va="center")
            fig.text(1 - M / w, y / h, str(page), fontsize=fs, color=INK2, va="center", ha="right")
            fig.add_artist(plt.Line2D([(M + ind) / w, 1 - M / w], [(y - 0.13) / h] * 2, color="#EDEFF2", lw=0.5))
            if page_no is not None:                       # the whole row jumps to its page
                self._links.append((page_no, ((M + ind) * 72, (y - 0.13) * 72, (w - M) * 72, (y + 0.14) * 72), page))
            y -= 0.27
        return fig

    def _content(self, pg):
        fig = self._new(landscape=pg["landscape"])
        w, h = fig.get_size_inches()
        y = h - HEAD_H - 0.35
        for heads, it in pg["blocks"]:
            for head in heads:
                fs = {1: 15, 2: 12}.get(head["level"], 10.5)
                fig.text(M / w, y / h, f"{head['num']}  {head['title']}", fontsize=fs, weight="bold",
                         color=self.primary if head["level"] == 1 else INK, va="top")
                y -= HEAD_STEP[head["level"]]
            if it is None:
                continue
            if it["kind"] == "figure":
                img = it["img"]
                fh = self._fig_h(img, w - 2 * M, pg["landscape"])
                fw = fh * img.shape[1] / img.shape[0]
                ax = fig.add_axes([M / w, (y - 0.1 - fh) / h, fw / w, fh / h])
                ax.imshow(img, interpolation="none")      # embedded with its own pixels, not resampled
                ax.axis("off")
                fig.text(M / w, (y - 0.22 - fh) / h, "\n".join(" ".join(c) for c in it["cap_lines"]), fontsize=CAP_FS, color=INK2, va="top",
                         style="italic", linespacing=1.3)
                y -= fh + 0.38 + CAP_LH * len(it["cap_lines"])
            elif it["kind"] == "table":
                y = self._draw_table(fig, it, y)
            elif it["kind"] == "text":
                y = self._draw_text(fig, it["layout"], y, w - 2 * M if pg["landscape"] else TEXT_W)
        return fig

    def _draw_text(self, fig, paras, y, width):
        """Justified paragraphs: words spread to the text width, the last line of each paragraph left-aligned."""
        w, h = fig.get_size_inches()
        y -= 0.08
        for lines in paras:
            for k, words in enumerate(lines):
                yy = (y - BODY_LH * 0.75) / h
                last = k == len(lines) - 1
                if last or len(words) < 2:
                    fig.text(M / w, yy, " ".join(words), fontsize=BODY_FS, color=INK, va="baseline")
                else:
                    ws = [_width(x, BODY_FS) for x in words]
                    gap = (width - sum(ws)) / (len(words) - 1)
                    x = M
                    for wd, ww in zip(words, ws):
                        fig.text(x / w, yy, wd, fontsize=BODY_FS, color=INK, va="baseline")
                        x += ww + gap
                y -= BODY_LH
            y -= PARA_GAP
        return y - 0.12

    def _draw_table(self, fig, it, y):
        w, h = fig.get_size_inches()
        lay = it["layout"]
        widths, fs, avail, hdr_h, align = lay["widths"], lay["fs"], lay["avail"], lay["hdr_h"], lay["align"]
        cap = _wrap_lines(it["caption"], avail, CAP_FS, italic=True)
        fig.text(M / w, (y - 0.05) / h, "\n".join(" ".join(c) for c in cap), fontsize=CAP_FS, color=INK2, va="top",
                 style="italic", linespacing=1.3)
        yy = y - 0.17 - CAP_LH * len(cap)
        x0, x1 = M / w, (M + avail) / w
        hline = lambda yv, c, lw: fig.add_artist(plt.Line2D([x0, x1], [yv / h] * 2, color=c, lw=lw))  # noqa: E731
        hline(yy, INK, 1.0)                  # REQ-GEN-085: rules only, no fills
        hline(yy - hdr_h, INK, 0.6)
        head_col = INK

        def xpos(x, cw, a):
            return (x + cw - 0.06) if a == "right" else (x + cw / 2) if a == "center" else (x + 0.06)
        x = M
        for c, cw, a in zip(lay["heads"], widths, align):
            fig.text(xpos(x, cw, a) / w, (yy - hdr_h / 2) / h, c, fontsize=fs - 0.5, color=head_col, weight="bold",
                     va="center", ha=a, multialignment=a, linespacing=1.15)
            x += cw
        yy -= hdr_h
        for n, k in enumerate(it["sel"]):
            r, raw, rh = lay["rows"][k], lay["raw"][k], lay["row_h"][k]
            x = M
            for j, (v, cw) in enumerate(zip(r, widths)):
                color = INK
                if j in it.get("status_cols", ()):
                    color = "#1A7F37" if raw[j] in ("Pass", "Yes") else "#B42318" if raw[j] in ("Fail", "No") else INK
                elif j in it.get("sign_cols", ()):
                    color = _sign_color(raw[j])
                if (k, j) in it.get("red", ()):
                    color = "#B42318"
                multi = "\n" in v
                fig.text(xpos(x, cw, align[j]) / w, (yy - (0.06 if multi else 0.12)) / h, v, fontsize=fs, color=color,
                         va="top" if multi else "center", ha=align[j], multialignment=align[j],
                         family="monospace" if lay["mono"][j] else None, linespacing=1.15)
                x += cw
            yy -= rh
        hline(yy, INK, 1.0)
        return yy - 0.3


def _sign_color(v) -> str:
    """Green for a difference ≤ 0 (on time or early), red for > 0 (late); text without a sign stays black."""
    t = str(v).strip()
    if not t or t in ("—", "-"):
        return INK
    if t.startswith("+"):
        return "#B42318"
    if t.startswith(("-", "±", "−")) or t.strip("0:. ") == "":
        return "#1A7F37"
    try:
        return "#B42318" if float(t) > 0 else "#1A7F37"
    except ValueError:
        return INK


def _is_num(s: str) -> bool:
    try:
        float(s.replace(",", ""))
        return True
    except ValueError:
        return False


_TP = None
_WCACHE: dict = {}


def _width(s: str, fs: float, mono: bool = False, bold: bool = False, italic: bool = False) -> float:
    """Width of a text in inches with the fonts of the reports."""
    key = (s, fs, mono, bold, italic, str(matplotlib.rcParams["font.family"]))
    if key not in _WCACHE:
        global _TP
        from matplotlib.font_manager import FontProperties
        from matplotlib.textpath import TextToPath
        if _TP is None:
            _TP = TextToPath()
        figstyle.use()
        prop = FontProperties(family="monospace" if mono else matplotlib.rcParams["font.family"], size=fs,
                              weight="bold" if bold else "normal", style="italic" if italic else "normal")
        _WCACHE[key] = _TP.get_text_width_height_descent(s, prop, ismath=False)[0] / 72 if s else 0.0
    return _WCACHE[key]


def _wrap_lines(s: str, width_in: float, fs: float, mono: bool = False, bold: bool = False,
                italic: bool = False) -> list[list[str]]:
    """Greedy wrapping on measured widths; a word longer than the width is cut. Returns the words of each line."""
    space = _width("a a", fs, mono, bold, italic) - _width("aa", fs, mono, bold, italic)
    lines, cur, cw = [], [], 0.0
    for wd in str(s).split():
        ww = _width(wd, fs, mono, bold, italic)
        while ww > width_in and len(wd) > 1:                       # cut very long words (paths, ids)
            n = max(1, int(len(wd) * width_in / ww) - 1)
            if cur:
                lines.append(cur)
                cur, cw = [], 0.0
            lines.append([wd[:n]])
            wd = wd[n:]
            ww = _width(wd, fs, mono, bold, italic)
        if cur and cw + space + ww > width_in:
            lines.append(cur)
            cur, cw = [], 0.0
        cw += (space if cur else 0) + ww
        cur.append(wd)
    if cur or not lines:
        lines.append(cur)
    return lines


def _wrap_text(s: str, width_in: float, fs: float, **kw) -> str:
    if _width(s, fs, **kw) <= width_in:
        return s
    return "\n".join(" ".join(x) for x in _wrap_lines(s, width_in, fs, **kw))


def _text_h(paras) -> float:
    return 0.2 + sum(BODY_LH * len(p) + PARA_GAP for p in paras)


def _fit_widths(nat: list[float], mins: list[float], avail: float, grow: list[bool] | None = None) -> list[float]:
    """Natural widths if they fit (the spare width goes to the text columns, so numbers stay next to their
    labels); otherwise shrink the wide columns (never below their longest word)."""
    if sum(nat) <= avail:
        extra = avail - sum(nat)
        g = grow if grow and any(grow) else [True] * len(nat)
        tot = sum(x for x, k in zip(nat, g) if k)
        return [x + (extra * x / tot if k else 0) for x, k in zip(nat, g)]
    mins = [min(m, n) for m, n in zip(mins, nat)]
    if sum(mins) >= avail:
        return [m * avail / sum(mins) for m in mins]
    lo, hi = 0.0, max(nat)
    for _ in range(40):                                          # common cap so that Σ max(min, min(nat, cap)) = avail
        cap = (lo + hi) / 2
        tot = sum(max(m, min(n, cap)) for m, n in zip(mins, nat))
        lo, hi = (cap, hi) if tot < avail else (lo, cap)
    return [max(m, min(n, lo)) for m, n in zip(mins, nat)]
