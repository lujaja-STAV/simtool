"""Languages of the interface and of the reports (REQ-GEN-089).

English is the source language: every text of the application is written in English and translated, when it is
shown, through one catalogue per language (``es.json``, ``va.json`` next to this file). A catalogue maps the English
text to its translation. Keys with ``{}`` are templates: ``"Key results of {}"`` matches «Key results of C-01»; each
captured part is translated again (so «Figure {} — {}» translates the caption inside it) and put in the value at the
``{}`` (in order) or at ``{0}``, ``{1}``… A text missing from the catalogue stays in English.

The interface translates itself in the browser (``static/js/i18n.js``) with the same catalogues and the same rules;
the reports (PDF, Excel, PowerPoint) and every matplotlib figure use :func:`tr`, in the language chosen for the
reports and plots. The choice is kept in the user folder (``branding/language.json``), never in the project.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

LANGS = {"en": "English", "es": "Español", "va": "Valencià"}
DEFAULT = "en"
_DIR = Path(__file__).resolve().parent
_LETTERS = re.compile(r"[A-Za-z]{2}")
_WS = re.compile(r"\s+")


def norm(s: str) -> str:
    """The form a text is looked up in: whitespace collapsed, no spaces at the ends."""
    return _WS.sub(" ", s).strip()


class Catalog:
    """Exact texts and templates of one language."""

    def __init__(self, entries: dict[str, str]):
        self.exact: dict[str, str] = {}
        self.by_template: dict[str, str] = {}             # template → its translation, for fmt()
        tpl = []
        for k, v in entries.items():
            if not isinstance(v, str) or not v:
                continue
            k = norm(k)
            if "{}" in k:
                self.by_template[k] = v
                parts = k.split("{}")
                lit = max(parts, key=len)
                rx = re.compile("".join(re.escape(p) + ("(.+?)" if i < len(parts) - 1 else "")
                                        for i, p in enumerate(parts)), re.S)
                tpl.append((len(k) - 2 * (len(parts) - 1), lit, rx, v, "{}{}" in k))
            else:
                self.exact[k] = v
        tpl.sort(key=lambda t: -t[0])                    # the most specific template first
        self.templates = tpl
        self._cache: dict[str, str] = {}

    def __call__(self, s, depth: int = 0):
        if not isinstance(s, str) or not _LETTERS.search(s):
            return s
        hit = self._cache.get(s)
        if hit is not None:
            return hit
        out = self._one(s, depth)
        if len(self._cache) < 50000:
            self._cache[s] = out
        return out

    def _one(self, s: str, depth: int) -> str:
        if "\n" in s:                                    # several lines: each one on its own
            return "\n".join(self(line, depth) for line in s.split("\n"))
        core = norm(s)
        if not core:
            return s
        lead = s[:len(s) - len(s.lstrip())]
        trail = s[len(s.rstrip()):]
        v = self.exact.get(core)
        if v is None and depth < 4:
            v = self._templates(core, depth, dotted=True)
        if v is None and " · " in core:                  # «a · b · c»: each part on its own
            v = " · ".join(self(part, depth) for part in core.split(" · "))
        if v is None and depth < 4:
            v = self._templates(core, depth, dotted=False)
        return s if v is None else lead + v + trail

    def _templates(self, core: str, depth: int, dotted: bool):
        """The first template that fits; ``dotted`` tries only those whose text holds «·» (and no «{}{}», which
        cuts a text at random: «a · b» split part by part does better)."""
        if dotted and "·" not in core:
            return None
        for _, lit, rx, val, adjacent in self.templates:
            if ("·" in lit) != dotted or (dotted and adjacent) or (lit and lit not in core):
                continue
            m = rx.fullmatch(core)
            if m:
                try:
                    return val.format(*(self(g, depth + 1) for g in m.groups()))
                except (IndexError, KeyError, ValueError):
                    continue
        return None


@lru_cache(maxsize=None)
def catalog(lang: str) -> Catalog | None:
    """The catalogue of ``lang`` (``None`` for English or an unknown language)."""
    if lang not in LANGS or lang == DEFAULT:
        return None
    f = _DIR / f"{lang}.json"
    try:
        return Catalog(json.loads(f.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def raw(lang: str) -> dict:
    """The catalogue file of ``lang`` as a dictionary (sent to the interface)."""
    if lang not in LANGS or lang == DEFAULT:
        return {}
    try:
        return json.loads((_DIR / f"{lang}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# ------------------------------------------------------------------ the choice of the user (user folder)
def _file() -> Path:
    from ..app.branding import settings_dir
    return settings_dir() / "language.json"


_SEEN: dict = {"key": None, "value": None}   # file read last: (path, mtime, size) → its choice


def choice() -> dict:
    """``{"ui": lang, "reports": lang or "same"}`` as kept on this computer (English when nothing was chosen)."""
    f = _file()
    try:
        st = f.stat()
    except OSError:
        return {"ui": DEFAULT, "reports": "same"}
    key = (str(f), st.st_mtime_ns, st.st_size)
    if _SEEN["key"] != key:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        ui = d.get("ui") if d.get("ui") in LANGS else DEFAULT
        rep = d.get("reports") if d.get("reports") in (*LANGS, "same") else "same"
        _SEEN.update(key=key, value={"ui": ui, "reports": rep})
    return dict(_SEEN["value"])


def save(ui: str | None = None, reports: str | None = None) -> dict:
    c = choice()
    if ui in LANGS:
        c["ui"] = ui
    if reports in (*LANGS, "same"):
        c["reports"] = reports
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(c), encoding="utf-8")
    # kept as written: on Windows two saves in the same tick of the clock leave the same time stamp, and the file
    # would not be read again (REQ-GEN-089)
    st = f.stat()
    _SEEN.update(key=(str(f), st.st_mtime_ns, st.st_size), value=dict(c))
    return dict(c)


def ui_lang() -> str:
    return choice()["ui"]


def report_lang() -> str:
    """Language of the reports and plots: its own choice, or the one of the interface."""
    c = choice()
    return c["ui"] if c["reports"] == "same" else c["reports"]


_FORCED: list = []


class forced:
    """``with forced("es"):`` — reports and plots in that language whatever the user chose (tests, previews)."""

    def __init__(self, lang: str):
        self.lang = lang

    def __enter__(self):
        _FORCED.append(self.lang)

    def __exit__(self, *exc):
        _FORCED.pop()


def current() -> str:
    """The language reports and plots are written in now: a forced one, else the user's choice."""
    return _FORCED[-1] if _FORCED else report_lang()


def tr(s, lang: str | None = None):
    """``s`` in the language of the reports and plots (or in ``lang``)."""
    lang = lang or (_FORCED[-1] if _FORCED else report_lang())
    c = catalog(lang)
    return s if c is None else c(s)


def fmt(template: str, *args, lang: str | None = None) -> str:
    """``template.format(*args)`` in the language of the reports: the template and each argument are translated on
    their own. For long sentences with optional parts, which a catalogue template cannot match as a whole."""
    lang = lang or (_FORCED[-1] if _FORCED else report_lang())
    c = catalog(lang)
    if c is None:
        return template.format(*args)
    val = c.by_template.get(norm(template))
    if val is None:
        return template.format(*args)
    vals = [c(a) if isinstance(a, str) else a for a in args]
    try:
        i = iter(vals)
        return re.sub(r"\{(\d*)\}", lambda m: str(next(i) if m.group(1) == "" else vals[int(m.group(1))]), val)
    except (StopIteration, IndexError):
        return template.format(*args)


def translate_figure(fig, lang: str | None = None) -> None:
    """Every text of a matplotlib figure (titles, axis labels, legends, annotations, texts) and the labels of the
    plotted series, in the language of the reports and plots."""
    lang = lang or (_FORCED[-1] if _FORCED else report_lang())
    c = catalog(lang)
    if c is None:
        return
    from matplotlib.text import Text
    for t in fig.findobj(Text):
        s = t.get_text()
        n = c(s)
        if n != s:
            t.set_text(n)
    for ax in fig.get_axes():
        for a in [*ax.lines, *ax.patches, *ax.collections, *ax.containers]:
            try:
                lab = a.get_label()
            except AttributeError:
                continue
            if isinstance(lab, str) and lab and not lab.startswith("_"):
                n = c(lab)
                if n != lab:
                    a.set_label(n)
