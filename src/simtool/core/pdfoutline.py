"""PDF bookmarks (outline) and internal links, added to a finished PDF as an incremental update (REQ-GEN-034).

matplotlib's ``PdfPages`` writes a classic PDF (plain cross-reference table, no object streams) and has no outline
support. Instead of a new dependency, the outline is appended after the original file: new objects (outline root,
one item per heading, link annotations), a new version of the catalogue (``/Outlines``, ``/PageMode
/UseOutlines``) and of the pages that get links, a cross-reference section for them and a trailer with ``/Prev``
pointing to the original one. Every PDF reader applies incremental updates.

    add_outline(pdf, [(level, "1  Overview", page_number), ...], links=[(page_number, (x0, y0, x1, y1), target)])

Page numbers start at 1; link rectangles are in PDF points from the bottom-left corner of the page.
"""
from __future__ import annotations

import re


def _hexstr(s: str) -> str:
    return "<FEFF" + s.encode("utf-16-be").hex().upper() + ">"


class _Objects(dict):
    """Objects of the original file, located through its cross-reference table and read on demand."""

    def __init__(self, pdf: bytes):
        super().__init__()
        self.pdf = pdf
        self.offsets: dict[int, int] = {}
        start = int(re.findall(rb"startxref\s+(\d+)", pdf[-2048:])[-1])
        seen = set()
        while start is not None and start not in seen:     # newest section first, then /Prev
            seen.add(start)
            pos = start + len(b"xref")
            while True:
                m = re.match(rb"\s*(\d+)\s+(\d+)\s*\r?\n", pdf[pos:pos + 64])
                if not m:
                    break
                first, n = int(m.group(1)), int(m.group(2))
                pos += m.end()
                for k in range(n):
                    e = pdf[pos:pos + 20]
                    if e[17:18] == b"n":
                        self.offsets.setdefault(first + k, int(e[:10]))
                    pos += 20
            tr = re.search(rb"trailer\s*<<(.*?)>>", pdf[pos:pos + 4096], re.S)
            prev = re.search(rb"/Prev\s+(\d+)", tr.group(1)) if tr else None
            start = int(prev.group(1)) if prev else None

    def __missing__(self, n: int) -> bytes:
        off = self.offsets[n]
        m = re.compile(rb"\d+\s+\d+\s+obj\s*(.*?)\s*(?:endobj|stream)", re.S).match(self.pdf, off)
        self[n] = m.group(1)
        return self[n]


def _objects(pdf: bytes) -> "_Objects":
    return _Objects(pdf)


def _pages(objs: dict[int, bytes], root: int) -> list[int]:
    """Page object numbers in reading order, following the page tree from the catalogue."""
    m = re.search(rb"/Pages\s+(\d+)\s+0\s+R", objs[root])
    out = []

    def walk(n):
        body = objs[n] if n in objs.offsets else b""
        if re.search(rb"/Type\s*/Page\b(?!s)", body):
            out.append(n)
            return
        kids = re.search(rb"/Kids\s*\[(.*?)\]", body, re.S)
        for k in re.findall(rb"(\d+)\s+0\s+R", kids.group(1) if kids else b""):
            walk(int(k))
    walk(int(m.group(1)))
    return out


def add_outline(pdf: bytes, entries: list[tuple[int, str, int]], links: list | None = None) -> bytes:
    """Returns ``pdf`` with bookmarks for ``entries`` (level 1, 2…; title; page number) and the given links."""
    if not entries and not links:
        return pdf
    tail = pdf[-2048:]
    sx = re.findall(rb"startxref\s+(\d+)", tail)
    tr = pdf[pdf.rfind(b"trailer"):]
    root = int(re.search(rb"/Root\s+(\d+)\s+0\s+R", tr).group(1))
    size = int(re.search(rb"/Size\s+(\d+)", tr).group(1))
    info = re.search(rb"/Info\s+(\d+)\s+0\s+R", tr)
    objs = _objects(pdf)
    pages = _pages(objs, root)
    new: dict[int, bytes] = {}
    nxt = size

    def alloc():
        nonlocal nxt
        nxt += 1
        return nxt - 1

    def dest(page):
        return f"[{pages[min(max(page, 1), len(pages)) - 1]} 0 R /XYZ null null null]"

    # -------------------------------------------------------------- outline tree
    ids = []
    if entries:
        top = alloc()
        nodes = [{"id": alloc(), "level": lv, "title": t, "page": pg, "kids": []} for lv, t, pg in entries]
        roots, stack = [], []
        for n in nodes:
            while stack and stack[-1]["level"] >= n["level"]:
                stack.pop()
            (stack[-1]["kids"] if stack else roots).append(n)
            n["parent"] = stack[-1]["id"] if stack else top
            stack.append(n)

        def count(ns):
            return sum(1 + count(n["kids"]) for n in ns)

        def emit(ns):
            for i, n in enumerate(ns):
                d = [f"/Title {_hexstr(n['title'])}", f"/Parent {n['parent']} 0 R", f"/Dest {dest(n['page'])}"]
                if i > 0:
                    d.append(f"/Prev {ns[i - 1]['id']} 0 R")
                if i < len(ns) - 1:
                    d.append(f"/Next {ns[i + 1]['id']} 0 R")
                if n["kids"]:
                    d += [f"/First {n['kids'][0]['id']} 0 R", f"/Last {n['kids'][-1]['id']} 0 R",
                          f"/Count {count(n['kids'])}"]
                    emit(n["kids"])
                new[n["id"]] = ("<< " + " ".join(d) + " >>").encode()
        emit(roots)
        new[top] = (f"<< /Type /Outlines /First {roots[0]['id']} 0 R /Last {roots[-1]['id']} 0 R "
                    f"/Count {count(roots)} >>").encode()
        ids = [top]

    # -------------------------------------------------------------- links (e.g. table of contents)
    per_page: dict[int, list[int]] = {}
    for page, (x0, y0, x1, y1), target in links or []:
        a = alloc()
        new[a] = (f"<< /Type /Annot /Subtype /Link /Rect [{x0:.1f} {y0:.1f} {x1:.1f} {y1:.1f}] /Border [0 0 0] "
                  f"/Dest {dest(target)} >>").encode()
        per_page.setdefault(page, []).append(a)
    for page, annots in per_page.items():
        pn = pages[page - 1]
        body = objs[pn]
        refs = " ".join(f"{a} 0 R" for a in annots)
        m = re.search(rb"/Annots\s+(\d+)\s+0\s+R", body)
        if m:                                              # annotations kept in a separate array object
            arr = int(m.group(1))
            new[arr] = objs[arr].rstrip()[:-1] + f" {refs}]".encode()
        elif re.search(rb"/Annots\s*\[", body):
            new[pn] = re.sub(rb"/Annots\s*\[", f"/Annots [{refs} ".encode(), body, count=1)
        else:
            new[pn] = body.rstrip()[:-2].rstrip() + f" /Annots [{refs}] >>".encode()

    # -------------------------------------------------------------- catalogue
    cat = objs[root].rstrip()
    cat = re.sub(rb"/(Outlines|PageMode)\s+(\d+\s+0\s+R|/\w+)", b"", cat)
    extra = (f" /Outlines {ids[0]} 0 R /PageMode /UseOutlines" if ids else "")
    new[root] = cat[:-2].rstrip() + f"{extra} >>".encode()

    # -------------------------------------------------------------- incremental update
    out = bytearray(pdf if pdf.endswith(b"\n") else pdf + b"\n")
    offs = {}
    for n in sorted(new):
        offs[n] = len(out)
        out += f"{n} 0 obj\n".encode() + new[n] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n"
    nums = sorted(offs)
    k = 0
    while k < len(nums):                                   # contiguous runs of object numbers
        j = k
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out += f"{nums[k]} {j - k + 1}\n".encode()
        for n in nums[k:j + 1]:
            out += f"{offs[n]:010d} 00000 n \n".encode()
        k = j + 1
    out += (f"trailer\n<< /Size {max(nxt, size)} /Root {root} 0 R"
            + (f" /Info {int(info.group(1))} 0 R" if info else "")
            + f" /Prev {int(sx[-1])} >>\nstartxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)


def read_outline(pdf: bytes) -> list[tuple[int, str, int]]:
    """(level, title, page number) of the bookmarks of a PDF written by :func:`add_outline` (used by the tests)."""
    objs = _objects(pdf)
    tr = pdf[pdf.rfind(b"trailer"):]
    root = int(re.search(rb"/Root\s+(\d+)\s+0\s+R", tr).group(1))
    pages = _pages(objs, root)
    m = re.search(rb"/Outlines\s+(\d+)\s+0\s+R", objs[root])
    if not m:
        return []
    out = []

    def walk(first, level):
        n = first
        while n is not None:
            body = objs[n]
            title = bytes.fromhex(re.search(rb"/Title\s*<FEFF([0-9A-F]*)>", body).group(1).decode()).decode("utf-16-be")
            pg = int(re.search(rb"/Dest\s*\[(\d+)\s+0\s+R", body).group(1))
            out.append((level, title, pages.index(pg) + 1))
            f = re.search(rb"/First\s+(\d+)\s+0\s+R", body)
            if f:
                walk(int(f.group(1)), level + 1)
            nx = re.search(rb"/Next\s+(\d+)\s+0\s+R", body)
            n = int(nx.group(1)) if nx else None
    walk(int(re.search(rb"/First\s+(\d+)\s+0\s+R", objs[int(m.group(1))]).group(1)), 1)
    return out
