"""Texts of the application to translate (REQ-GEN-089), for the maintainers of the catalogues.

``python -m simtool.i18n.extract [lang]`` lists the English texts found in the interface (``app/static/js``, ``index.html``)
and in the Python code (messages, reports, plots) that the catalogue of ``lang`` does not have yet, as JSON ready to fill.
Texts are cut the way the interface sees them: at HTML tags, with ``${…}`` and f-string fields turned into ``{}``.
"""
from __future__ import annotations

import ast
import html
import json
import re
import sys
from pathlib import Path

from . import _DIR, norm

ROOT = Path(__file__).resolve().parents[1]
JS_DIR = ROOT / "app" / "static" / "js"
PY_SKIP = {"i18n", "mcp"}
_TAG = re.compile(r"<[^<>]*>")
_ATTR = re.compile(r'\b(?:title|placeholder|aria-label|alt|data-tip)="([^"]*)"')
_IDENT = re.compile(r"^[\w.$#@/\\:\-\[\]=*]+$")
_CODEY = re.compile(r"(=>|\bfunction\b|\breturn\b|;\s*$|^\.|[{}]\s*$|\(\)|\$\(|&&|\|\||===|!==|^#[0-9a-f]{3,8}$)", re.I)


def keep(s: str) -> bool:
    """Whether a fragment looks like text a person reads (not code, a CSS class, a path or a route)."""
    t = norm(s)
    if len(t) < 2 or not re.search(r"[A-Za-z]{2}", t):
        return False
    letters = re.sub(r"\{\}", "", t)
    if not re.search(r"[A-Za-z]{2}", letters):
        return False
    if _CODEY.search(t.replace("{}", "X")):           # a template may end with its field
        return False
    if " " not in t:
        if _IDENT.match(t) and not re.fullmatch(r"[A-Z][a-z]+[a-z’'…:.!?]*|[A-Z][a-z]+-[a-z]+|[A-Z]{2,}[a-z]*s?", t):
            return False
        if re.search(r"[a-z][A-Z]|_|\.[a-z]{2,4}$|^[a-z]+(-[a-z]+)+$", t):
            return False
    if re.search(r"\b(px|rem|em|var\(--|rgba?\(|#[0-9a-f]{6}\b)", t) and ":" in t:
        return False
    if t.startswith(("/api/", "http", "data:", "M ", "M0", "translate(")):
        return False
    if re.fullmatch(r"[\w-]+(\s+[\w-]+)*", t) and t == t.lower() and re.search(r"-", t) and " " in t:
        return False                                     # class lists: "btn small primary"
    return True


def fragments(text: str) -> list[str]:
    """A flattened literal (fields as ``\\x00``) cut at HTML tags, plus the readable attributes of the tags."""
    out = []
    for m in _ATTR.finditer(text):
        out.append(m.group(1))
    for piece in _TAG.split(text):
        out.append(piece)
    res = []
    for p in out:
        p = html.unescape(p.replace("\x00", "{}"))
        p = norm(p)
        if keep(p) and p not in ("{}",):
            res.append(p)
    return res


# ------------------------------------------------------------------ JavaScript
def js_literals(src: str) -> list[str]:
    """String literals of a JS source; template literals flattened with ``\\x00`` for each ``${…}`` (the literals
    inside the fields are returned too)."""
    out: list[str] = []
    i, n = 0, len(src)
    prev = ""

    def read_template(j):                                 # j just after the opening backtick
        buf = []
        while j < n:
            c = src[j]
            if c == "\\":
                buf.append(src[j:j + 2]); j += 2; continue
            if c == "`":
                return "".join(buf), j + 1
            if c == "$" and j + 1 < n and src[j + 1] == "{":
                depth, k = 1, j + 2
                start = k
                while k < n and depth:
                    ch = src[k]
                    if ch in "\"'":
                        k = skip_string(k, ch)
                        continue
                    if ch == "`":
                        inner, k = read_template(k + 1)
                        out.append(inner)
                        continue
                    if ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                    k += 1
                expr = src[start:k - 1]
                out.extend(js_literals_simple(expr))
                buf.append("\x00")
                j = k
                continue
            buf.append(c)
            j += 1
        return "".join(buf), j

    def skip_string(j, q):
        k = j + 1
        while k < n and src[k] != q:
            if src[k] == "\\":
                k += 1
            if src[k] == "\n":
                break
            k += 1
        return k + 1

    while i < n:
        c = src[i]
        if c == "/" and i + 1 < n and src[i + 1] == "/":
            i = src.find("\n", i)
            i = n if i < 0 else i
            continue
        if c == "/" and i + 1 < n and src[i + 1] == "*":
            i = src.find("*/", i + 2)
            i = n if i < 0 else i + 2
            continue
        if c == "/" and prev in "(,=:[!&|?{};+-*%<>~^" :     # a regular expression literal
            k = i + 1
            cls = False
            while k < n and src[k] != "\n":
                if src[k] == "\\":
                    k += 2; continue
                if src[k] == "[":
                    cls = True
                elif src[k] == "]":
                    cls = False
                elif src[k] == "/" and not cls:
                    break
                k += 1
            i = k + 1
            prev = "x"
            continue
        if c in "\"'":
            k = skip_string(i, c)
            out.append(_unescape_js(src[i + 1:k - 1]))
            i = k
            prev = "x"
            continue
        if c == "`":
            body, i = read_template(i + 1)
            out.append(body)
            prev = "x"
            continue
        if not c.isspace():
            prev = c if not (c.isalnum() or c in "_$") else ("x" if prev != "return" else prev)
            if src.startswith("return", i) and not (src[i - 1:i].isalnum()):
                prev = "("
                i += 6
                continue
        i += 1
    return out


def js_literals_simple(expr: str) -> list[str]:
    return js_literals(expr)


def _unescape_js(s: str) -> str:
    try:
        return json.loads('"' + s.replace('"', '\\"').replace("\\'", "'") + '"')
    except ValueError:
        return s


def js_texts() -> list[str]:
    seen, res = set(), []
    files = sorted(JS_DIR.glob("*.js")) + [JS_DIR.parent / "index.html"]
    for f in files:
        src = f.read_text(encoding="utf-8")
        lits = js_literals(src) if f.suffix == ".js" else [src]
        for lit in lits:
            for p in fragments(lit):
                if p not in seen:
                    seen.add(p)
                    res.append(p)
    return res


# ------------------------------------------------------------------ Python
def py_texts() -> list[str]:
    seen, res = set(), []
    for f in sorted(ROOT.rglob("*.py")):
        if f.parent.name in PY_SKIP or f.parent.parent.name in PY_SKIP:
            continue
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        docs = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
                b = node.body[0]
                if isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant):
                    docs.add(id(b.value))
            if isinstance(node, ast.Call):                      # logging and dictionary keys are not shown
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                if name in ("debug", "info", "warning", "exception", "error", "get", "setdefault", "pop", "startswith",
                            "endswith", "replace", "split", "join", "strftime", "format", "re", "compile", "sub",
                            "match", "search", "fullmatch", "findall", "open", "Path", "getenv", "astype"):
                    for a in node.args:
                        docs.add(id(a))
            if isinstance(node, ast.Subscript):
                docs.add(id(node.slice))
            if isinstance(node, ast.Compare):
                for a in [node.left, *node.comparators]:
                    docs.add(id(a))
        for node in ast.walk(tree):
            text = None
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
                text = node.value
            elif isinstance(node, ast.JoinedStr) and id(node) not in docs:
                text = "".join(v.value if isinstance(v, ast.Constant) else "\x00" for v in node.values)
            if text is None or len(text) > 600:
                continue
            for p in fragments(text):
                if re.match(r"[:;,.)»|'·\-]", p) or p.endswith(("«", "(")) or p.startswith("| "):
                    continue                             # a piece of a concatenation, never shown alone
                if p not in seen:
                    seen.add(p)
                    res.append(p)
    return res


def all_texts() -> list[str]:
    seen, res = set(), []
    for t in js_texts() + py_texts():
        if t not in seen:
            seen.add(t)
            res.append(t)
    return res


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    lang = argv[0] if argv else "es"
    f = _DIR / f"{lang}.json"
    have = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    missing = {t: "" for t in all_texts() if t not in have}
    json.dump(missing, sys.stdout, ensure_ascii=False, indent=1)
    print(f"\n{len(missing)} missing of {len(all_texts())}", file=sys.stderr)


if __name__ == "__main__":
    main()
