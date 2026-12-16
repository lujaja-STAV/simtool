"""Company theme and common finish of every figure (REQ-GEN-011, GEN-015, GEN-018, GEN-019, GEN-020).

``finish(fig)`` is called once a plot is drawn, before it is saved:

* the title of the top plot is removed: the card in the application, or the heading of the PDF report, names the
  figure, so it is never repeated inside it;
* legends are taken out of the data area: under the bottom plot, or to the right of the plots above it, in as
  many columns as fit; plots that share their position (twin y axes) get a single legend;
* the company logo is added as a small, faded watermark in the bottom-right corner, below everything else.

Figures are then saved with ``bbox_inches="tight"`` so nothing is clipped.
"""
from __future__ import annotations

from functools import lru_cache

#: Watermark in the centre of each plot (REQ-GEN-024, GEN-027): at most this share of the plot width and height,
#: at most this size in inches, and clearly transparent.
WATERMARK_SHARE_W, WATERMARK_SHARE_H = 0.42, 0.34
WATERMARK_MAX_W_IN, WATERMARK_MAX_H_IN, WATERMARK_ALPHA = 3.2, 1.1, 0.10

#: Plot style «C» (REQ-GEN-025): MATLAB look with the company palette, IBM Plex Sans.
AXES = "#262626"
STYLE = {
    "font.family": ["IBM Plex Sans", "DejaVu Sans"], "font.sans-serif": ["IBM Plex Sans", "DejaVu Sans"], "font.size": 9,
    "axes.titlesize": 10, "axes.titleweight": "bold", "axes.titlelocation": "center", "axes.labelsize": 9,
    "axes.edgecolor": AXES, "axes.linewidth": 0.6, "axes.labelcolor": AXES, "axes.facecolor": "white",
    "axes.grid": True, "axes.axisbelow": True, "axes.spines.top": True, "axes.spines.right": True,
    "grid.color": AXES, "grid.alpha": 0.15, "grid.linewidth": 0.5,
    "xtick.color": AXES, "ytick.color": AXES, "xtick.labelcolor": AXES, "ytick.labelcolor": AXES,
    "xtick.direction": "in", "ytick.direction": "in", "xtick.top": True, "ytick.right": True,
    "xtick.major.size": 4, "ytick.major.size": 4, "xtick.minor.size": 2, "ytick.minor.size": 2,
    "xtick.major.width": 0.6, "ytick.major.width": 0.6, "xtick.minor.width": 0.5, "ytick.minor.width": 0.5,
    "lines.linewidth": 0.75, "axes.autolimit_mode": "round_numbers", "axes.xmargin": 0, "axes.ymargin": 0, "legend.frameon": True, "legend.edgecolor": AXES, "legend.fancybox": False,
    "legend.framealpha": 1, "legend.fontsize": 8.5, "figure.facecolor": "white", "savefig.facecolor": "white",
    "mathtext.fontset": "custom", "mathtext.rm": "IBM Plex Sans", "mathtext.it": "IBM Plex Sans:italic",
    "mathtext.bf": "IBM Plex Sans:bold", "svg.fonttype": "path",
}
_USED = False


def use():
    """Registers the bundled IBM Plex Sans with matplotlib and sets the plot style (call before drawing)."""
    global _USED
    import os

    import matplotlib
    from matplotlib import font_manager as fm
    if not _USED:
        d = os.path.join(os.path.dirname(__file__), "fonts")
        for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if f.lower().endswith(".ttf"):
                try:
                    fm.fontManager.addfont(os.path.join(d, f))
                except Exception:  # noqa: BLE001 - a missing font falls back to the default one
                    pass
        _USED = True
    matplotlib.rcParams.update(STYLE)
    fam = company_font()
    if fam:                                              # REQ-GEN-084: the company font first, the bundled one behind
        matplotlib.rcParams["font.family"] = [fam] + STYLE["font.family"]
        matplotlib.rcParams["font.sans-serif"] = [fam] + STYLE["font.sans-serif"]
        for k, v in (("mathtext.rm", fam), ("mathtext.it", f"{fam}:italic"), ("mathtext.bf", f"{fam}:bold")):
            matplotlib.rcParams[k] = v


#: data lines thinner, as in MATLAB (REQ-GEN-086): new width = LINE_SCALE · width, at least LINE_MIN (pt)
LINE_SCALE, LINE_MIN = 0.7, 0.5


def _thin_lines(fig) -> None:
    """Thin data lines of every plot, like MATLAB (REQ-GEN-086); grid, spines and reference lines stay as they are.
    Done once per figure."""
    if getattr(fig, "simtool_thin", False):
        return
    fig.simtool_thin = True
    legs = list(fig.legends) + [ax.get_legend() for ax in fig.axes if ax.get_legend() is not None]
    for ln in [x for ax in fig.axes for x in ax.get_lines()] + [x for lg in legs for x in lg.get_lines()]:
        lw = ln.get_linewidth()
        if lw > LINE_MIN:
            ln.set_linewidth(max(LINE_MIN, lw * LINE_SCALE))


_FONT_SEEN: dict = {}


def _company_font(fig) -> None:
    """Every text of the figure in the company font (REQ-GEN-084), also for figures drawn before it was uploaded or
    in another process; monospace texts keep their typeface."""
    fam = company_font()
    if not fam:
        return
    from matplotlib.text import Text
    for t in fig.findobj(Text):
        cur = t.get_fontfamily()
        if "monospace" in cur or (cur and cur[0] == fam):
            continue
        t.set_fontfamily([fam] + STYLE["font.family"])


def company_font() -> str | None:
    """Registers the files of the company font uploaded in Settings (REQ-GEN-084) and returns its family, or None.
    Files are registered once; a file that cannot be read is skipped (the bundled font is used)."""
    from matplotlib import font_manager as fm
    try:
        from ..app.branding import font_files, font_family_of
        files = font_files()
    except Exception:  # noqa: BLE001 - no user folder: the bundled font
        return None
    fam = None
    for f in files:
        key = (str(f), f.stat().st_mtime)
        if key not in _FONT_SEEN:
            try:
                fm.fontManager.addfont(str(f))
                _FONT_SEEN[key] = font_family_of(f)
            except Exception:  # noqa: BLE001
                _FONT_SEEN[key] = None
        fam = fam or _FONT_SEEN[key]
    return fam


def _matlab(ax):
    """Box, ticks inside on four sides, fine grid (also minor lines on log axes)."""
    for sp in ax.spines.values():
        sp.set_visible(True)
        sp.set_color(AXES)
        sp.set_linewidth(0.6)
    ax.set_facecolor("white")
    ax.set_axisbelow(True)
    ax.tick_params(which="both", direction="in", top=True, right=True, colors=AXES, labelcolor=AXES)
    ax.grid(True, which="major", color=AXES, alpha=0.15, linewidth=0.5)
    log = ax.get_xscale() == "log" or ax.get_yscale() == "log"
    if log:
        ax.grid(True, which="minor", color=AXES, alpha=0.07, linewidth=0.4)
    for t in [ax.title, ax._left_title, ax._right_title, ax.xaxis.label, ax.yaxis.label]:
        t.set_color(AXES)


def theme() -> dict:
    from ..app.branding import load_theme
    t, _ = load_theme()
    return t


def series() -> list[str]:
    from ..app.branding import DEFAULT_SERIES
    return list(theme().get("series") or DEFAULT_SERIES)


def apply_palette():
    """The series of every plot module take the palette of the theme, in order."""
    from ..harmonics import plotting
    from ..performance import plots
    pal = series()
    for lst in (plots.C, plotting.SERIES):
        for i in range(len(lst)):
            lst[i] = pal[i % len(pal)]


@lru_cache(maxsize=4)
def _logo_array(path: str, mtime: float):
    from matplotlib import image as mpimg
    return mpimg.imread(path)


def _logo():
    import os
    path = theme().get("logo_png")
    if not path or not os.path.isfile(path):
        return None
    try:
        return _logo_array(path, os.path.getmtime(path))
    except Exception:  # noqa: BLE001 - an unreadable logo must not break a plot
        return None


def _groups(fig):
    """Axes of the figure grouped by position (a twin axis shares the position of its parent)."""
    groups = []
    for ax in fig.axes:
        if not ax.get_visible() or getattr(ax, "_simtool_logo", False):
            continue
        pos = tuple(round(v, 3) for v in ax.get_position().bounds)
        for g in groups:
            if g[0] == pos:
                g[1].append(ax)
                break
        else:
            groups.append((pos, [ax]))
    return groups


def _legend_entries(axes):
    handles, labels, seen = [], [], set()
    for ax in axes:
        leg = ax.get_legend()
        if leg is None:
            continue
        h, lab = ax.get_legend_handles_labels()
        for hh, ll in zip(h, lab):
            if ll and not ll.startswith("_") and ll not in seen:
                seen.add(ll)
                handles.append(hh)
                labels.append(ll)
        leg.remove()
    return handles, labels


def finish(fig, keep_title: bool = False, logo: bool = True):
    """Common finish of a figure (see the module docstring). Returns the figure."""
    from ..i18n import translate_figure
    translate_figure(fig)                              # REQ-GEN-089: in the language of the reports and plots
    _company_font(fig)
    groups = _groups(fig)
    if not groups:
        return fig
    for _, axes in groups:
        for ax in axes:
            _matlab(ax)
    top = max(groups, key=lambda g: g[0][1] + g[0][3])
    if not (keep_title or getattr(fig, "simtool_keep_titles", False)):     # panels with their own titles
        for ax in top[1]:
            for loc in ("left", "center", "right"):
                ax.set_title("", loc=loc)
        if getattr(fig, "_suptitle", None) is not None:
            fig._suptitle.set_text("")
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    inv = fig.transFigure.inverted()
    bottom = min(groups, key=lambda g: g[0][1])
    w_px = fig.get_size_inches()[0] * fig.dpi
    for pos, axes in groups:
        handles, labels = _legend_entries(axes)
        if not labels:
            continue
        bb = None
        for ax in axes:
            b = ax.get_tightbbox(renderer)
            bb = b if bb is None else type(b).union([bb, b])
        bb = bb.transformed(inv)
        fs = 8
        if _legend_inside(fig, axes, handles, labels, fs, renderer):
            continue
        col_w = max(len(s) for s in labels) * fs * 0.6 + 34
        if axes is bottom[1] or len(groups) == 1:
            ncol = max(1, min(len(labels), int(w_px * 0.92 // col_w)))
            fig.legend(handles, labels, loc="upper left", bbox_to_anchor=(bb.x0, bb.y0 - 0.012),
                       bbox_transform=fig.transFigure, ncol=ncol, frameon=True, edgecolor=AXES, fancybox=False,
                       framealpha=1, fontsize=fs, handlelength=1.8, columnspacing=1.6, borderaxespad=0)
        else:
            fig.legend(handles, labels, loc="upper left", bbox_to_anchor=(bb.x1 + 0.012, bb.y1),
                       bbox_transform=fig.transFigure, ncol=1, frameon=True, edgecolor=AXES, fancybox=False,
                       framealpha=1, fontsize=fs, borderaxespad=0)
    if logo:
        for _, axes in groups:
            watermark_axes(axes[0])
    _thin_lines(fig)
    _company_font(fig)
    return fig


#: A legend goes inside the plot (MATLAB style, REQ-GEN-026) if it covers at most this share of the data points and
#: of the plot area; otherwise it is placed outside, below the plot.
LEGEND_MAX_POINTS, LEGEND_MAX_AREA = 0.015, 0.30


def _data_points(axes):
    import numpy as np
    pts = []
    for ax in axes:
        for ln in ax.get_lines():
            if not ln.get_visible() or (ln.get_label() or "").startswith("_child"):
                continue
            xy = ln.get_xydata()
            if len(xy):
                xy = np.asarray(xy, float)
                xy = xy[np.isfinite(xy).all(axis=1)]
                if len(xy) > 4000:
                    xy = xy[:: len(xy) // 4000 + 1]
                pts.append(ax.transData.transform(xy))
        for coll in ax.collections:
            try:
                for path in coll.get_paths():
                    v = path.vertices
                    if len(v):
                        pts.append(coll.get_transform().transform(v))
            except Exception:  # noqa: BLE001
                pass
        for patch in ax.patches:
            try:
                bb = patch.get_window_extent()
                pts.append(np.array([[bb.x0, bb.y0], [bb.x1, bb.y1], [bb.x0, bb.y1], [bb.x1, bb.y0],
                                     [(bb.x0 + bb.x1) / 2, (bb.y0 + bb.y1) / 2]]))
            except Exception:  # noqa: BLE001
                pass
    return np.vstack(pts) if pts else np.zeros((0, 2))


def _legend_inside(fig, axes, handles, labels, fs, renderer) -> bool:
    """Legend inside the plot at the place that covers the least data (matplotlib «best»); kept only if it covers
    almost no data. Returns False when it has to go outside."""
    ax = axes[0]
    leg = ax.legend(handles, labels, loc="best", frameon=True, edgecolor=AXES, fancybox=False, framealpha=0.92,
                    fontsize=fs, handlelength=1.8, borderaxespad=0.6, ncol=1 if len(labels) <= 6 else 2)
    leg.set_zorder(5)
    fig.canvas.draw()
    lb = leg.get_window_extent(renderer)
    ab = ax.get_window_extent(renderer)
    pts = _data_points(axes)
    inside_ax = ((pts[:, 0] >= ab.x0) & (pts[:, 0] <= ab.x1) & (pts[:, 1] >= ab.y0) & (pts[:, 1] <= ab.y1)) if len(pts) else []
    n = max(int(sum(inside_ax)), 1) if len(pts) else 1
    covered = ((pts[:, 0] >= lb.x0) & (pts[:, 0] <= lb.x1) & (pts[:, 1] >= lb.y0) & (pts[:, 1] <= lb.y1)).sum() if len(pts) else 0
    area = (lb.width * lb.height) / max(ab.width * ab.height, 1)
    if covered / n <= LEGEND_MAX_POINTS and area <= LEGEND_MAX_AREA:
        return True
    leg.remove()
    return False


def watermark_axes(ax):
    """Company logo behind the data, in the centre of the plot area, large and faint (REQ-GEN-024, GEN-027): every
    plot and every subplot carries it, so any screenshot or copy of a plot, even a cropped one, still shows it."""
    img = _logo()
    if img is None:
        return ax
    from matplotlib.offsetbox import AnnotationBbox, OffsetImage
    fig = ax.figure
    bb = ax.get_window_extent()
    w_ax, h_ax = bb.width / fig.dpi, bb.height / fig.dpi
    ratio = img.shape[1] / max(img.shape[0], 1)
    lh = min(WATERMARK_MAX_H_IN, WATERMARK_MAX_W_IN / ratio, WATERMARK_SHARE_H * h_ax, WATERMARK_SHARE_W * w_ax / ratio)
    zoom = lh * fig.dpi / img.shape[0]
    ab = AnnotationBbox(OffsetImage(img, zoom=zoom, alpha=WATERMARK_ALPHA), (0.5, 0.5), xycoords="axes fraction",
                        box_alignment=(0.5, 0.5), frameon=False, pad=0, zorder=0.4)
    ab.set_clip_on(False)
    ax.add_artist(ab)
    return ax


def watermark(fig):
    """Company logo, small and faded, in the bottom-right corner below everything drawn (REQ-GEN-015)."""
    img = _logo()
    if img is None:
        return fig
    fig.canvas.draw()
    full = fig.get_tightbbox(fig.canvas.get_renderer())          # inches, legends included
    w_in, h_in = fig.get_size_inches()
    ratio = img.shape[1] / max(img.shape[0], 1)
    lh = min(WATERMARK_MAX_H_IN, WATERMARK_MAX_W_IN / ratio)
    lw = lh * ratio
    pad = 0.05
    x1 = min(full.x1, w_in) - pad
    y0 = min(full.y0, 0.0) - lh - pad
    ax = fig.add_axes([(x1 - lw) / w_in, y0 / h_in, lw / w_in, lh / h_in], zorder=10)
    ax._simtool_logo = True
    ax.imshow(img, alpha=WATERMARK_ALPHA)
    ax.axis("off")
    return fig


def stamp_logo(fig, height_in: float = 0.32, pad_in: float = 0.08):
    """Logo at a fixed size in the top-right corner (PDF cover and page headers only, not on plots)."""
    img = _logo()
    if img is None:
        return fig
    w_in, h_in = fig.get_size_inches()
    ratio = img.shape[1] / max(img.shape[0], 1)
    max_w = 1.8 * height_in / 0.32 if height_in > 0.32 else 1.2
    hh = min(height_in, max_w / ratio)
    ww = hh * ratio
    ax = fig.add_axes([1 - (ww + pad_in) / w_in, 1 - (hh + pad_in) / h_in, ww / w_in, hh / h_in], zorder=10)
    ax._simtool_logo = True
    ax.imshow(img)
    ax.axis("off")
    return fig


def logo_box(fig, x_in: float, y_in: float, max_w_in: float, max_h_in: float, anchor: str = "right"):
    """Logo fitted inside a box (inches from the bottom-left corner of the figure); returns the drawn width."""
    img = _logo()
    if img is None:
        return 0.0
    w_in, h_in = fig.get_size_inches()
    ratio = img.shape[1] / max(img.shape[0], 1)
    hh = min(max_h_in, max_w_in / ratio)
    ww = hh * ratio
    x = x_in - ww if anchor == "right" else x_in
    ax = fig.add_axes([x / w_in, y_in / h_in, ww / w_in, hh / h_in], zorder=10)
    ax._simtool_logo = True
    ax.imshow(img)
    ax.axis("off")
    return ww
