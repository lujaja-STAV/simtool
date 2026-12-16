"""Common helpers to write and read Excel (openpyxl)."""
from __future__ import annotations

import io

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEAD = PatternFill("solid", fgColor="14171C")
OK = PatternFill("solid", fgColor="DDF3E4")
BAD = PatternFill("solid", fgColor="FBE1DE")


def new_book() -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    return wb


def table(wb: Workbook, title: str, headers: list[str], rows: list[list], widths: dict | None = None,
          status_col: int | None = None):
    ws = wb.create_sheet(title[:31])
    ws.append(headers)
    for i in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEAD
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(i, max(12, min(40, len(headers[i - 1]) + 4)))
    for r in rows:
        ws.append([_cell(v) for v in r])
        if status_col is not None:
            v = r[status_col - 1]
            fill = OK if v in ("Pass", True) else BAD if v in ("Fail", False) else None
            if fill:
                ws.cell(row=ws.max_row, column=status_col).fill = fill
    ws.freeze_panes = "A2"
    return ws


def _cell(v):
    if isinstance(v, float):
        return round(v, 6)
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return v


def to_bytes(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def read_sheet(data: bytes, sheet: str, required: tuple = ()) -> list[dict]:
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"Cannot read the Excel workbook: {exc}") from None
    if sheet not in wb.sheetnames:
        raise ValueError(f"Sheet «{sheet}» is missing")
    rows = list(wb[sheet].iter_rows(values_only=True))
    if not rows:
        return []
    k = 0
    if required:
        for i, r in enumerate(rows[:12]):
            cells = {str(c).strip() for c in r if c is not None}
            if any(x in cells for x in required):
                k = i
                break
    head = [str(h).strip() if h is not None else "" for h in rows[k]]
    return [dict(zip(head, r)) for r in rows[k + 1:] if any(c not in (None, "") for c in r)]


class Section(list):
    """A row of a :meth:`Book.table` drawn as a section heading (its first cell is the text)."""


class Total(list):
    """A row of a :meth:`Book.table` drawn as a total (bold, highlight line above)."""


NA = object()      #: cell that does not apply (drawn «—» on grey)


def _hex(c: str) -> str:
    return c.lstrip("#").upper()


def _blend(c: str, k: float) -> str:
    """Colour c mixed with white (k = share of c)."""
    c = _hex(c)
    rgb = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
    return "".join(f"{round(255 - (255 - v) * k):02X}" for v in rgb)


class Book:
    """Common template of every Excel export (REQ-GEN-023).

    The first sheet «Cover» is the equivalent of the PDF cover: title, project, vehicle, company and logo, date,
    simtool version and a contents list with links to every sheet. Data sheets have a title row, a description,
    a header in the primary colour, thin borders, banded rows, frozen header, filters, fitted widths and a print
    set-up with page numbers. ``header_row=1`` keeps the header in the first row for sheets that are imported
    back into simtool.
    """

    KIND_TAB = {"summary": "accent", "detail": "8C959F", "input": "primary"}

    def __init__(self, title: str, project: dict | None, theme: dict | None = None, revision: str | None = None,
                 translate: bool = True):
        """``translate=False`` keeps the book in English whatever the language of the reports (REQ-GEN-089): for
        templates and files that simtool reads back by their sheet and column names."""
        import datetime as _dt
        from .. import __version__
        from .project import FORMAT_VERSION
        if theme is None:
            from . import figstyle
            theme = figstyle.theme()
        if translate:
            from ..i18n import tr
            self.tr = tr
        else:
            self.tr = lambda s: s  # noqa: E731
        self.title, self.project, self.theme = self.tr(title), project or {}, theme
        self.revision = revision                   # code of the revision it belongs to (REQ-PERF-048)
        c = theme.get("colors") or {}
        self.primary, self.accent = _hex(c.get("primary", "#0B3F75")), _hex(c.get("accent", "#A8AD00"))
        self.date = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        self.version, self.format = __version__, FORMAT_VERSION
        self.wb = new_book()
        self.contents: list[tuple[str, str]] = []

    # ------------------------------------------------------------------ styles
    def _fills(self):
        from openpyxl.styles import Border, Side
        thin = Side(style="thin", color="D9DDE3")
        return {"head": PatternFill("solid", fgColor=self.primary), "band": PatternFill("solid", fgColor="F6F8FA"),
                "section": PatternFill("solid", fgColor=_blend(self.primary, 0.1)),
                "na": PatternFill("solid", fgColor="EEEEEE"), "border": Border(left=thin, right=thin, top=thin, bottom=thin),
                "total_border": Border(left=thin, right=thin, bottom=thin, top=Side(style="medium", color=self.accent))}

    def _print(self, ws, title):
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_options.horizontalCentered = True
        ws.oddHeader.left.text = f"{self.title} — {title}"
        ws.oddHeader.right.text = (self.project.get("project") or {}).get("name", "")
        ws.oddFooter.left.text = f"simtool {self.version}" + (f" · Rev. {self.revision}" if self.revision else "")
        ws.oddFooter.center.text = self.date
        ws.oddFooter.right.text = "Page &P of &N"

    def _tab(self, ws, kind):
        col = self.KIND_TAB.get(kind, "8C959F")
        ws.sheet_properties.tabColor = self.accent if col == "accent" else self.primary if col == "primary" else col

    # ------------------------------------------------------------------ sheets
    def sheet(self, name: str, title: str | None = None, description: str = "", kind: str = "detail"):
        name, title, description = self.tr(name), self.tr(title), self.tr(description)
        ws = self.wb.create_sheet(_sheet_name(name, set(self.wb.sheetnames)))
        self.contents.append((ws.title, description or (title or name)))
        self._tab(ws, kind)
        self._print(ws, title or name)
        ws.sheet_view.showGridLines = False
        return ws

    def table(self, name: str, headers: list[str], rows: list, title: str | None = None, description: str = "",
              kind: str = "detail", widths: dict | None = None, status_col: int | None = None, ws=None,
              header_row: int | None = None, filters: bool = True):
        """Writes a styled table; ``ws`` adds it below what a sheet already has. Returns the sheet."""
        from openpyxl.styles import Border, Side  # noqa: F401
        st = self._fills()
        tr = self.tr
        new = ws is None
        if new:
            ws = self.sheet(name, title, description, kind)
        r0 = (ws.max_row + 2) if not new else 1
        if header_row == 1 and new:
            hr = 1
        else:
            ws.cell(row=r0, column=1, value=tr(title or name)).font = Font(bold=True, size=13, color=self.primary)
            if description:
                ws.cell(row=r0 + 1, column=1, value=tr(description)).font = Font(italic=True, size=9, color="57606A")
            hr = r0 + 3 if description else r0 + 2
        n = len(headers)
        for i, h in enumerate(headers, start=1):
            c = ws.cell(row=hr, column=i, value=tr(h))
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = st["head"]
            c.border = st["border"]
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.row_dimensions[hr].height = 30
        r = hr
        band = False
        big = len(rows) > 1500                     # long series (e.g. results versus time): values only, no cell styles
        append_ok = big and ws.max_row == hr and not any(isinstance(x, (Section, Total)) for x in rows)
        for row in rows:
            r += 1
            if append_ok and not isinstance(row, (Section, Total)):
                ws.append(["—" if v is NA else _cell(v) for v in list(row)[:n]])
                continue
            if big and not isinstance(row, (Section, Total)):
                for i in range(1, n + 1):
                    v = row[i - 1] if i - 1 < len(row) else None
                    ws.cell(row=r, column=i, value="—" if v is NA else _cell(v))
                continue
            if isinstance(row, Section):
                ws.cell(row=r, column=1, value=tr(row[0]) if row else "")
                for i in range(1, n + 1):
                    c = ws.cell(row=r, column=i)
                    c.fill = st["section"]
                    c.font = Font(bold=True, color=self.primary)
                    c.border = st["border"]
                band = False
                continue
            for i in range(1, n + 1):
                v = row[i - 1] if i - 1 < len(row) else None
                c = ws.cell(row=r, column=i, value="—" if v is NA else tr(_cell(v)))
                c.border = st["total_border"] if isinstance(row, Total) else st["border"]
                if v is NA:
                    c.fill = st["na"]
                    c.font = Font(color="9AA1A9")
                    c.alignment = Alignment(horizontal="center")
                elif isinstance(row, Total):
                    c.font = Font(bold=True)
                elif band:
                    c.fill = st["band"]
                if isinstance(v, float):
                    c.number_format = "0.000" if abs(v) < 10 else "0.0" if abs(v) < 1000 else "#,##0"
                if status_col == i and not isinstance(row, Total):
                    fill = OK if v in ("Pass", True) else BAD if v in ("Fail", False) else None
                    if fill:
                        c.fill = fill
                        c.font = Font(bold=True, color="0E5F31" if fill is OK else "8A1F17")
            band = not band
        for i in range(1, n + 1):
            letter = get_column_letter(i)
            if widths and i in widths:
                w = widths[i]
            else:
                vals = [len(str(ws.cell(row=k, column=i).value or "")) for k in range(hr + 1, min(r, hr + 400) + 1)]
                head = max((len(x) for x in str(headers[i - 1]).split()), default=4)
                w = min(48, max([head + 2, 9] + [v + 2 for v in vals]))
            ws.column_dimensions[letter].width = max(ws.column_dimensions[letter].width or 0, w)
        if new:
            ws.freeze_panes = ws.cell(row=hr + 1, column=1 if n < 2 else 2)
            if filters and r > hr:
                ws.auto_filter.ref = f"A{hr}:{get_column_letter(n)}{r}"
        return ws

    def note(self, ws, text: str):
        ws.cell(row=ws.max_row + 1, column=1, value=self.tr(text)).font = Font(italic=True, size=9, color="57606A")

    # ------------------------------------------------------------------ cover
    def _cover(self):
        tr = self.tr
        ws = self.wb.create_sheet(tr("Cover"), 0)
        ws.sheet_view.showGridLines = False
        ws.sheet_properties.tabColor = self.primary
        self._print(ws, tr("Cover"))
        ws.page_setup.orientation = "portrait"
        ws.column_dimensions["A"].width = 3
        ws.column_dimensions["B"].width = 26
        ws.column_dimensions["C"].width = 70
        size = {"small": (150, 42), "medium": (210, 58), "large": (290, 80)}.get(self.theme.get("logo_size", "medium"))
        logo = self.theme.get("logo_png")
        ws.row_dimensions[2].height = size[1] * 0.78
        if logo:
            try:
                from openpyxl.drawing.image import Image as XLImage
                img = XLImage(str(logo))
                k = min(size[0] / max(img.width, 1), size[1] / max(img.height, 1))
                img.width, img.height = img.width * k, img.height * k
                ws.add_image(img, "B2")
            except Exception:  # noqa: BLE001 - a logo that cannot be read must not stop the export
                pass
        elif self.theme.get("company"):
            ws["B2"] = self.theme["company"]
            ws["B2"].font = Font(bold=True, size=14, color=self.primary)
        ws["B4"].fill = PatternFill("solid", fgColor=self.accent)
        ws.row_dimensions[4].height = 4
        ws["B5"] = self.title
        ws["B5"].font = Font(bold=True, size=22, color=self.primary)
        ws.row_dimensions[5].height = 34
        p = self.project.get("project") or {}
        ws["B6"] = p.get("name") or tr("Untitled project")
        ws["B6"].font = Font(size=13, color="161B22")
        meta = ([("Revision", self.revision)] if self.revision else []) + [("Project", p.get("name") or ""), ("Vehicle", (self.project.get("vehicle") or {}).get("name", "")),
                ("Company", self.theme.get("company") or ""), ("Author", p.get("author") or ""),
                ("Date of the report", self.date), ("Software", f"simtool {self.version}"),
                ("Project file format", str(self.format))]
        from openpyxl.styles import Border, Side
        line = Border(bottom=Side(style="thin", color="D9DDE3"))
        r = 8
        for k, v in meta:
            ws.cell(row=r, column=2, value=tr(k)).font = Font(color="57606A")
            ws.cell(row=r, column=3, value=v or "—").font = Font(color="161B22")
            ws.cell(row=r, column=2).border = line
            ws.cell(row=r, column=3).border = line
            r += 1
        r += 1
        ws.cell(row=r, column=2, value=tr("Contents")).font = Font(bold=True, size=13, color=self.primary)
        r += 1
        for name, desc in self.contents:
            c = ws.cell(row=r, column=2, value=name)
            c.hyperlink = f"#'{name}'!A1"
            c.font = Font(color=self.primary, underline="single")
            ws.cell(row=r, column=3, value=desc).font = Font(color="444C56")
            ws.cell(row=r, column=3).alignment = Alignment(wrap_text=True, vertical="top")
            r += 1
        r += 1
        ws.cell(row=r, column=2, value=tr("simtool · Electrical modelling of railway vehicles")).font = Font(size=9, color="57606A")
        self.wb.active = 0
        return ws

    def to_bytes(self) -> bytes:
        self._cover()
        return to_bytes(self.wb)


def _sheet_name(s: str, used: set) -> str:
    import re
    n = re.sub(r"[\[\]:*?/\\]", "-", s)[:31]
    base, k = n, 2
    while n in used:
        n = f"{base[:28]}~{k}"
        k += 1
    return n


def style_header_row(ws, n: int, widths: list | None = None, primary: str | None = None):
    """Header row 1 of an input sheet (track template) in the theme colour."""
    from . import figstyle
    fill = PatternFill("solid", fgColor=_hex(primary or (figstyle.theme().get("colors") or {}).get("primary", "#0B3F75")))
    for i in range(1, n + 1):
        c = ws.cell(row=1, column=i)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = fill
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if widths:
            ws.column_dimensions[get_column_letter(i)].width = widths[i - 1]
    ws.row_dimensions[1].height = 24
    ws.freeze_panes = "A2"
