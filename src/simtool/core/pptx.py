"""A small PowerPoint writer (REQ-PERF-073): 16:9 slides with titles, editable tables and pictures, in the colours of
the theme, written as PresentationML without any extra dependency. ``Deck`` is the common template of every
PowerPoint export, as ``xlsx.Book`` is for Excel and ``PdfReport`` for PDF."""
from __future__ import annotations

import datetime as _dt
import io
import struct
import zipfile
from xml.sax.saxutils import escape

EMU = 914400                          # per inch
W, H = 12192000, 6858000              # 13.333 × 7.5 in (16:9)
FONT = "Segoe UI"

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
CT = "application/vnd.openxmlformats-officedocument.presentationml"

OK, BAD, WARN, NA = "1A7F37", "B42318", "9A6700", "8C959F"
OK_SOFT, BAD_SOFT = "E6F4EA", "FDECEA"


def _hex(c: str | None, default: str) -> str:
    c = str(c or "").lstrip("#")
    return c.upper() if len(c) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in c) else default


def _t(s) -> str:
    from ..i18n import tr
    return escape("" if s is None else tr(str(s)))           # REQ-GEN-089: in the language of the reports


def png_size(data: bytes) -> tuple[int, int]:
    """Width and height in pixels of a PNG."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("Not a PNG picture")
    return struct.unpack(">II", data[16:24])


class Deck:
    """``Deck(theme)``; ``title_slide``, ``table_slides``, ``picture_slide``; ``save()`` → bytes of the .pptx."""

    def __init__(self, theme: dict | None = None, title: str = "", footer: str = ""):
        c = (theme or {}).get("colors") or {}
        self.primary = _hex(c.get("primary"), "0B3F75")
        self.accent = _hex(c.get("accent"), "A8AD00")
        self.ink = _hex(c.get("ink"), "161B22")
        self.title = title
        self.footer = footer
        self.slides: list[dict] = []            # {xml shapes, media: [(name, bytes)]}
        self.media: list[bytes] = []
        self._id = 1

    # ---------------------------------------------------------------- shapes
    def _nid(self) -> int:
        self._id += 1
        return self._id

    def _text(self, x, y, w, h, runs, size=14, color=None, bold=False, align="l", anchor="t", fill=None,
              name="Text") -> str:
        """A text box; ``runs`` is a text or a list of paragraphs (each a text or a list of (text, {b, color, size}))."""
        paras = runs if isinstance(runs, list) else [runs]
        ps = []
        for para in paras:
            parts = para if isinstance(para, list) else [(para, {})]
            rs = "".join(
                f'<a:r><a:rPr lang="en-GB" sz="{int((o.get("size") or size) * 100)}" b="{1 if o.get("b", bold) else 0}" dirty="0">'
                f'<a:solidFill><a:srgbClr val="{o.get("color") or color or self.ink}"/></a:solidFill>'
                f'<a:latin typeface="{FONT}"/><a:cs typeface="{FONT}"/></a:rPr><a:t>{_t(t)}</a:t></a:r>' for t, o in parts)
            end = '<a:endParaRPr lang="en-GB" sz="%d"/>' % int(size * 100)
            ps.append(f'<a:p><a:pPr algn="{align}"/>{rs or end}</a:p>')
        fill_xml = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
        i = self._nid()
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{name} {i}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{int(x)}" y="{int(y)}"/><a:ext cx="{int(w)}" cy="{int(h)}"/></a:xfrm>'
                f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{fill_xml}</p:spPr>'
                f'<p:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="{anchor}"><a:normAutofit/></a:bodyPr>'
                f'<a:lstStyle/>{"".join(ps)}</p:txBody></p:sp>')

    def _rect(self, x, y, w, h, color) -> str:
        i = self._nid()
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="Bar {i}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{int(x)}" y="{int(y)}"/><a:ext cx="{int(w)}" cy="{int(h)}"/></a:xfrm>'
                f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="{color}"/></a:solidFill>'
                f'<a:ln><a:noFill/></a:ln></p:spPr></p:sp>')

    def _pic(self, data: bytes, x, y, w, h, rid: str, name="Picture") -> str:
        i = self._nid()
        return (f'<p:pic><p:nvPicPr><p:cNvPr id="{i}" name="{name} {i}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
                f'<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                f'<p:spPr><a:xfrm><a:off x="{int(x)}" y="{int(y)}"/><a:ext cx="{int(w)}" cy="{int(h)}"/></a:xfrm>'
                f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')

    @staticmethod
    def _fit(data: bytes, x, y, w, h) -> tuple[int, int, int, int]:
        pw, ph = png_size(data)
        k = min(w / pw, h / ph)
        cw, ch = int(pw * k), int(ph * k)
        return int(x + (w - cw) / 2), int(y + (h - ch) / 2), cw, ch

    def _frame(self, title: str, subtitle: str = "") -> tuple[list[str], int]:
        """Title, rule and footer of a content slide; returns the shapes and the top of the free area."""
        m = int(0.5 * EMU)
        out = [self._text(m, int(0.35 * EMU), W - 2 * m, int(0.6 * EMU), title, size=26, bold=True, color=self.primary,
                          anchor="b", name="Title")]
        top = int(1.0 * EMU)
        if subtitle:
            out.append(self._text(m, top, W - 2 * m, int(0.36 * EMU), subtitle, size=13, color="57606A", name="Subtitle"))
            top += int(0.4 * EMU)
        out.append(self._rect(m, top + int(0.05 * EMU), int(1.1 * EMU), int(0.05 * EMU), self.accent))
        foot = f"{self.footer} · " if self.footer else ""
        out.append(self._text(m, H - int(0.42 * EMU), W - 2 * m, int(0.26 * EMU),
                              f"{foot}slide {len(self.slides) + 1}", size=9, color="8C959F", align="r", name="Footer"))
        return out, top + int(0.25 * EMU)

    # ---------------------------------------------------------------- slides
    def title_slide(self, title: str, subtitle: str = "", lines: list[str] | None = None, logo_png: bytes | None = None,
                    picture_png: bytes | None = None):
        """``picture_png``: the 3D picture of the vehicle (REQ-GEN-079), at the bottom right."""
        m = int(0.7 * EMU)
        sh = [self._rect(0, 0, int(0.28 * EMU), H, self.primary),
              self._text(m, int(2.2 * EMU), W - 2 * m, int(1.2 * EMU), title, size=40, bold=True, color=self.primary,
                         anchor="b", name="Title"),
              self._rect(m, int(3.55 * EMU), int(1.4 * EMU), int(0.07 * EMU), self.accent)]
        if subtitle:
            sh.append(self._text(m, int(3.8 * EMU), W - 2 * m, int(0.6 * EMU), subtitle, size=22, name="Subtitle"))
        if lines:
            sh.append(self._text(m, int(4.55 * EMU), W - 2 * m, int(1.4 * EMU), list(lines), size=14, color="57606A",
                                 name="Details"))
        media = []
        if logo_png:
            try:
                x, y, w, h = self._fit(logo_png, W - int(3.6 * EMU), int(0.5 * EMU), int(3.0 * EMU), int(1.1 * EMU))
                media.append(logo_png)
                sh.append(self._pic(logo_png, x, y, w, h, "rId2", "Logo"))
            except ValueError:
                pass
        if picture_png:
            try:
                x, y, w, h = self._fit(picture_png, W // 2 - int(0.3 * EMU), int(4.3 * EMU), W // 2, H - int(4.6 * EMU))
                media.append(picture_png)
                sh.append(self._pic(picture_png, x, y, w, h, f"rId{len(media) + 1}", "Vehicle"))
            except ValueError:
                pass
        self.slides.append({"shapes": sh, "media": media})

    def picture_slide(self, title: str, png: bytes, caption: str = "", subtitle: str = ""):
        sh, top = self._frame(title, subtitle)
        m = int(0.5 * EMU)
        bottom = H - int(0.55 * EMU) - (int(0.4 * EMU) if caption else 0)
        x, y, w, h = self._fit(png, m, top, W - 2 * m, bottom - top)
        sh.append(self._pic(png, x, y, w, h, "rId2", "Plot"))
        if caption:
            sh.append(self._text(m, bottom + int(0.05 * EMU), W - 2 * m, int(0.32 * EMU), caption, size=11,
                                 color="57606A", name="Caption"))
        self.slides.append({"shapes": sh, "media": [png]})

    def table_slides(self, title: str, header: list[str], rows: list[list], widths: list[float] | None = None,
                     status_col: int | None = None, per_slide: int = 12, subtitle: str = "", align: list[str] | None = None):
        """Editable tables, ``per_slide`` rows on each slide (continued on the next ones). ``status_col``: a column of
        Pass / Fail / Error shown in the meaning colours."""
        chunks = [rows[i:i + per_slide] for i in range(0, len(rows), per_slide)] or [[]]
        for k, chunk in enumerate(chunks):
            t = title + (f" ({k + 1} of {len(chunks)})" if len(chunks) > 1 else "")
            sh, top = self._frame(t, subtitle)
            sh.append(self._table(header, chunk, top, widths, status_col, align))
            self.slides.append({"shapes": sh, "media": []})

    def _table(self, header, rows, top, widths, status_col, align) -> str:
        m = int(0.5 * EMU)
        tw = W - 2 * m
        n = len(header)
        wts = widths or [1.0] * n
        cols = [int(tw * x / sum(wts)) for x in wts]
        rh = int(0.36 * EMU)
        align = align or ["l"] * n

        def cell(v, hdr=False, fill=None, color=None, a="l", bold=False):
            fill = fill or (self.primary if hdr else None)
            col = "FFFFFF" if hdr else (color or self.ink)
            fill_xml = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
            line = '<a:lnB w="6350"><a:solidFill><a:srgbClr val="D9DDE3"/></a:solidFill></a:lnB>'
            return (f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p><a:pPr algn="{a}"/><a:r><a:rPr lang="en-GB" sz="{1100 if not hdr else 1050}" '
                    f'b="{1 if hdr or bold else 0}" dirty="0"><a:solidFill><a:srgbClr val="{col}"/></a:solidFill>'
                    f'<a:latin typeface="{FONT}"/></a:rPr><a:t>{_t(v)}</a:t></a:r></a:p></a:txBody>'
                    f'<a:tcPr marL="76200" marR="76200" marT="38100" marB="38100" anchor="ctr">'
                    f'<a:lnL><a:noFill/></a:lnL><a:lnR><a:noFill/></a:lnR><a:lnT><a:noFill/></a:lnT>{line}{fill_xml}</a:tcPr></a:tc>')

        trs = [f'<a:tr h="{rh}">' + "".join(cell(h, hdr=True, a=align[j]) for j, h in enumerate(header)) + "</a:tr>"]
        for i, r in enumerate(rows):
            band = "F6F7F9" if i % 2 else None
            tds = []
            for j, v in enumerate(r):
                if status_col is not None and j == status_col:
                    s = str(v)
                    fill, col = {"Pass": (OK_SOFT, OK), "Fail": (BAD_SOFT, BAD)}.get(s, (None, WARN if s == "Error" else NA))
                    tds.append(cell(v, fill=fill or band, color=col, a="ctr", bold=True))
                else:
                    tds.append(cell(v, fill=band, a=align[j]))
            trs.append(f'<a:tr h="{rh}">' + "".join(tds) + "</a:tr>")
        grid = "".join('<a:gridCol w="%d"/>' % c for c in cols)
        i = self._nid()
        return (f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{i}" name="Table {i}"/><p:cNvGraphicFramePr>'
                f'<a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
                f'<p:xfrm><a:off x="{m}" y="{int(top)}"/><a:ext cx="{sum(cols)}" cy="{rh * (len(rows) + 1)}"/></p:xfrm>'
                f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl>'
                f'<a:tblPr firstRow="1" bandRow="1"/><a:tblGrid>{grid}</a:tblGrid>'
                f'{"".join(trs)}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')

    # ---------------------------------------------------------------- file
    def save(self) -> bytes:
        if not self.slides:
            raise ValueError("The presentation has no slides")
        buf = io.BytesIO()
        z = zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED)
        n = len(self.slides)
        now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        over = "".join(f'<Override PartName="/ppt/slides/slide{i + 1}.xml" ContentType="{CT}.slide+xml"/>' for i in range(n))
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
                   f'<Override PartName="/ppt/presentation.xml" ContentType="{CT}.presentation.main+xml"/>'
                   f'<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="{CT}.slideMaster+xml"/>'
                   f'<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="{CT}.slideLayout+xml"/>'
                   f'{over}<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>'
                   f'<Override PartName="/ppt/presProps.xml" ContentType="{CT}.presProps+xml"/>'
                   f'<Override PartName="/ppt/viewProps.xml" ContentType="{CT}.viewProps+xml"/>'
                   f'<Override PartName="/ppt/tableStyles.xml" ContentType="{CT}.tableStyles+xml"/>'
                   '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                   '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
                   '</Types>')
        z.writestr("_rels/.rels",
                   f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   f'<Relationship Id="rId1" Type="{REL}/officeDocument" Target="ppt/presentation.xml"/>'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                   f'<Relationship Id="rId3" Type="{REL}/extended-properties" Target="docProps/app.xml"/></Relationships>')
        z.writestr("docProps/core.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties '
                   'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                   'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
                   'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                   f'<dc:title>{_t(self.title)}</dc:title><dc:creator>simtool</dc:creator>'
                   f'<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>'
                   f'<dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified></cp:coreProperties>')
        z.writestr("docProps/app.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties '
                   'xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
                   f'<Application>simtool</Application><Slides>{n}</Slides><PresentationFormat>Widescreen</PresentationFormat></Properties>')
        rels = [f'<Relationship Id="rId1" Type="{REL}/slideMaster" Target="slideMasters/slideMaster1.xml"/>']
        rels += [f'<Relationship Id="rId{i + 2}" Type="{REL}/slide" Target="slides/slide{i + 1}.xml"/>' for i in range(n)]
        k = n + 2
        rels += [f'<Relationship Id="rId{k}" Type="{REL}/theme" Target="theme/theme1.xml"/>',
                 f'<Relationship Id="rId{k + 1}" Type="{REL}/presProps" Target="presProps.xml"/>',
                 f'<Relationship Id="rId{k + 2}" Type="{REL}/viewProps" Target="viewProps.xml"/>',
                 f'<Relationship Id="rId{k + 3}" Type="{REL}/tableStyles" Target="tableStyles.xml"/>']
        z.writestr("ppt/_rels/presentation.xml.rels", self._rels(rels))
        z.writestr("ppt/presentation.xml",
                   f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:presentation {NS} saveSubsetFonts="1">'
                   '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>'
                   + "".join(f'<p:sldId id="{256 + i}" r:id="rId{i + 2}"/>' for i in range(n)) +
                   f'</p:sldIdLst><p:sldSz cx="{W}" cy="{H}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
        z.writestr("ppt/presProps.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:presentationPr {NS}/>')
        z.writestr("ppt/viewProps.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:viewPr {NS}/>')
        z.writestr("ppt/tableStyles.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><a:tblStyleLst '
                   'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" def="{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"/>')
        z.writestr("ppt/theme/theme1.xml", self._theme())
        empty_tree = ('<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                      '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
        z.writestr("ppt/slideMasters/slideMaster1.xml",
                   f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldMaster {NS}><p:cSld>'
                   '<p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
                   f'{empty_tree}</p:spTree></p:cSld>'
                   '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
                   'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
                   '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
                   '<p:txStyles><p:titleStyle><a:lvl1pPr><a:defRPr sz="3200"/></a:lvl1pPr></p:titleStyle>'
                   '<p:bodyStyle><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr></p:bodyStyle>'
                   '<p:otherStyle><a:lvl1pPr><a:defRPr sz="1800"/></a:lvl1pPr></p:otherStyle></p:txStyles></p:sldMaster>')
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", self._rels([
            f'<Relationship Id="rId1" Type="{REL}/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>',
            f'<Relationship Id="rId2" Type="{REL}/theme" Target="../theme/theme1.xml"/>']))
        z.writestr("ppt/slideLayouts/slideLayout1.xml",
                   f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sldLayout {NS} type="blank" preserve="1">'
                   f'<p:cSld name="Blank">{empty_tree}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>')
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", self._rels([
            f'<Relationship Id="rId1" Type="{REL}/slideMaster" Target="../slideMasters/slideMaster1.xml"/>']))
        img = 0
        for i, s in enumerate(self.slides):
            srels = [f'<Relationship Id="rId1" Type="{REL}/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>']
            for k_, data in enumerate(s["media"]):
                img += 1
                z.writestr(f"ppt/media/image{img}.png", data)
                srels.append(f'<Relationship Id="rId{k_ + 2}" Type="{REL}/image" Target="../media/image{img}.png"/>')
            z.writestr(f"ppt/slides/slide{i + 1}.xml",
                       f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:sld {NS}><p:cSld>{empty_tree}'
                       f'{"".join(s["shapes"])}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>')
            z.writestr(f"ppt/slides/_rels/slide{i + 1}.xml.rels", self._rels(srels))
        z.close()
        return buf.getvalue()

    @staticmethod
    def _rels(items: list[str]) -> str:
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships '
                'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(items) + "</Relationships>")

    def _theme(self) -> str:
        clr = lambda tag, v: f"<a:{tag}><a:srgbClr val=\"{v}\"/></a:{tag}>"     # noqa: E731
        scheme = (f'<a:dk1><a:srgbClr val="{self.ink}"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1>'
                  f'{clr("dk2", self.primary)}{clr("lt2", "F4F5F7")}{clr("accent1", self.primary)}{clr("accent2", self.accent)}'
                  f'{clr("accent3", "00B5E2")}{clr("accent4", "7C2855")}{clr("accent5", "005E5D")}{clr("accent6", "7D9AAA")}'
                  f'{clr("hlink", self.primary)}{clr("folHlink", "7C2855")}')
        font = f'<a:latin typeface="{FONT}"/><a:ea typeface=""/><a:cs typeface=""/>'
        fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
        ln = '<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>'
        eff = "<a:effectStyle><a:effectLst/></a:effectStyle>"
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><a:theme '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="simtool">'
                f'<a:themeElements><a:clrScheme name="simtool">{scheme}</a:clrScheme>'
                f'<a:fontScheme name="simtool"><a:majorFont>{font}</a:majorFont><a:minorFont>{font}</a:minorFont></a:fontScheme>'
                f'<a:fmtScheme name="simtool"><a:fillStyleLst>{fill * 3}</a:fillStyleLst><a:lnStyleLst>{ln * 3}</a:lnStyleLst>'
                f'<a:effectStyleLst>{eff * 3}</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst></a:fmtScheme>'
                '</a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>')
