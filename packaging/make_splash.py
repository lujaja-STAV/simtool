"""Builds ``packaging/splash.png``, the loading screen shown by ``simtool.exe`` while it starts (REQ-GEN-071).

The PyInstaller bootloader shows it at once, before Python and the calculation libraries load; the application
writes its progress on it (``simtool.app.splash``) and closes it when the page has loaded. It follows the banner of
the start screen (REQ-GEN-068): primary colour, the generic train of the icon, «simtool» in IBM Plex. No company logo
(logos are never in the repository).

    python packaging/make_splash.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "packaging" / "splash.png"
FONTS = ROOT / "src" / "simtool" / "core" / "fonts"
SIZE = (640, 360)
SCALE = 2                          # drawn at twice the size and reduced, for smooth edges
PRIMARY = (11, 63, 117)            # #0B3F75, primary colour of the default palette
DEEP = (6, 36, 70)                 # darker end of the gradient
ACCENT = (168, 173, 0)             # #A8AD00
WHITE = (255, 255, 255)
# Progress text written by the bootloader (Tcl/Tk) at runtime: origin = lower left corner of the text, in pixels
TEXT_POS = (40, 322)
TEXT_COLOR = "#C9D6E6"
# Font of the progress text: the default Tk font (Segoe UI on Windows). PyInstaller writes the name into its Tcl script
# unquoted, so a family with spaces («Segoe UI») breaks the script and leaves an empty «tk» window instead.
TEXT_SIZE = 10
TEXT_DEFAULT = "Starting simtool..."   # in the Tcl script itself: plain ASCII (the bar comes with the first update)


# Progress bar (REQ-GEN-071): drawn and animated by the Tcl/Tk script of the loading screen itself, so it moves
# smoothly even while Python is busy importing. The application sends «<percent>|<text>» (``app/splash.py``): the bar
# eases towards that percentage, a glint runs along its filled part and the percentage is shown at its right end.
BAR = {"x0": 40, "x1": 600, "y": 338, "width": 4, "track": "#24507F", "fill": "#A8AD00", "glint": "#DDE25C",
       "pct": "#D5DA3A", "pct_y": 322}
PROGRESS_TCL = """
set sp_cur 0.0
set sp_target 0.0
set sp_glint 0
.root.canvas create line {x0} {y} {x1} {y} -width {width} -capstyle round -fill {track} -tags sp_track
.root.canvas create line {x0} {y} {x0} {y} -width {width} -capstyle round -fill {fill} -tags sp_fill -state hidden
.root.canvas create line {x0} {y} {x0} {y} -width {width} -capstyle round -fill {glint} -tags sp_glint -state hidden
font create sp_font {{*}}[font actual myFont]
font configure sp_font -weight bold
.root.canvas create text {x1} {pct_y} -anchor se -fill {pct} -font sp_font -text "" -tags sp_pct
proc sp_status {{args}} {{
    global status_text sp_target
    set label $status_text
    if {{[regexp {{^([0-9]+)[|](.*)$}} $status_text -> p label]}} {{
        set sp_target [expr {{min(1.0, $p / 100.0)}}]
    }}
    .root.canvas itemconfigure vartext -text $label
}}
trace remove variable status_text write [list canvas_text_update .root.canvas vartext]
trace add variable status_text write sp_status
sp_status
proc sp_tick {{}} {{
    global sp_cur sp_target sp_glint
    set gap [expr {{$sp_target - $sp_cur}}]
    if {{$gap > 0}} {{
        set sp_cur [expr {{min($sp_target, $sp_cur + max(0.0008, $gap * 0.025))}}]
    }}
    set xe [expr {{{x0} + ({x1} - {x0}) * $sp_cur}}]
    if {{$xe - {x0} < 1}} {{
        .root.canvas itemconfigure sp_fill -state hidden
        .root.canvas itemconfigure sp_glint -state hidden
    }} else {{
        .root.canvas coords sp_fill {x0} {y} $xe {y}
        .root.canvas itemconfigure sp_fill -state normal
        set sp_glint [expr {{($sp_glint + 5) % int($xe - {x0} + 120)}}]
        set g1 [expr {{max({x0}, {x0} + $sp_glint - 40)}}]
        set g2 [expr {{min($xe, {x0} + $sp_glint)}}]
        if {{$g2 - $g1 > 2}} {{
            .root.canvas coords sp_glint $g1 {y} $g2 {y}
            .root.canvas itemconfigure sp_glint -state normal
        }} else {{
            .root.canvas itemconfigure sp_glint -state hidden
        }}
    }}
    .root.canvas itemconfigure sp_pct -text "[expr {{int(round($sp_cur * 100))}}]%"
    after 16 sp_tick
}}
sp_tick
""".format(**BAR)


def install_progress_bar(templates=None):
    """Adds the progress bar to the Tcl/Tk script PyInstaller writes for the loading screen (called by the spec)."""
    if templates is None:
        from PyInstaller.building import splash_templates as templates
    if getattr(templates.build_script, "simtool_bar", False):
        return templates
    original = templates.build_script

    def build_script(*args, **kwargs):
        return original(*args, **kwargs) + "\n" + PROGRESS_TCL
    build_script.simtool_bar = True
    templates.build_script = build_script
    return templates


def _font(name: str, px: int):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(str(FONTS / f"IBMPlexSans-{name}.ttf"), px)
    except OSError:
        return ImageFont.load_default()


def splash_image(version: str):
    """The loading screen as a Pillow image (RGB, ``SIZE``)."""
    from PIL import Image, ImageDraw
    w, h = SIZE[0] * SCALE, SIZE[1] * SCALE
    k = SCALE
    im = Image.new("RGB", (w, h), PRIMARY)
    d = ImageDraw.Draw(im)
    for y in range(h):                                            # diagonal-looking gradient: top left light
        t = y / (h - 1)
        d.line([(0, y), (w, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(PRIMARY, DEEP)))
    glow = Image.new("L", (w, h), 0)                              # soft light behind the train
    ImageDraw.Draw(glow).ellipse([w * 0.52, -h * 0.35, w * 1.25, h * 1.05], fill=38)
    from PIL import ImageFilter
    im.paste(Image.new("RGB", (w, h), WHITE), (0, 0), glow.filter(ImageFilter.GaussianBlur(60 * k)))
    d = ImageDraw.Draw(im)

    # Generic train (same drawing as the icon, in white with the accent stripe), on the right
    s = 0.92 * k
    ox, oy = 418 * k, 64 * k
    p = lambda *v: [ox + v[i] * s if i % 2 == 0 else oy + v[i] * s for i in range(len(v))]  # noqa: E731
    d.line(p(128, 6, 128, 26), fill=WHITE, width=round(8 * s))
    d.line(p(96, 14, 160, 14), fill=WHITE, width=round(8 * s))
    d.rounded_rectangle(p(44, 26, 212, 214), radius=40 * s, fill=WHITE)
    d.rounded_rectangle(p(64, 48, 192, 120), radius=16 * s, fill=PRIMARY)
    d.rectangle(p(44, 140, 212, 150), fill=ACCENT)
    for x in (82, 174):
        d.ellipse(p(x - 12, 166, x + 12, 190), fill=PRIMARY)
    d.polygon(p(76, 214, 100, 214, 88, 236, 64, 236), fill=WHITE)
    d.polygon(p(156, 214, 180, 214, 192, 236, 168, 236), fill=WHITE)
    d.rounded_rectangle(p(-40, 238, 300, 250), radius=6 * s, fill=(255, 255, 255))

    # Name, description and version, on the left
    d.text((40 * k, 92 * k), "simtool", font=_font("Bold", 64 * k), fill=WHITE)
    d.rectangle([40 * k, 178 * k, 88 * k, 182 * k], fill=ACCENT)
    d.text((40 * k, 196 * k), "Electrical modelling", font=_font("Regular", 19 * k), fill=(220, 230, 242))
    d.text((40 * k, 222 * k), "of railway vehicles", font=_font("Regular", 19 * k), fill=(220, 230, 242))
    d.text((40 * k, 262 * k), f"Version {version}", font=_font("SemiBold", 13 * k), fill=(150, 175, 205))

    # No line or bar in the picture: it cannot move. The progress bar is drawn as text by app/splash.py (●○).
    im = im.resize(SIZE, resample=Image.LANCZOS)
    # Magenta is the transparent colour of the splash screen on Windows: never let a pixel be exactly #FF00FF
    px = im.load()
    for y in range(SIZE[1]):
        for x in range(SIZE[0]):
            if px[x, y] == (255, 0, 255):
                px[x, y] = (255, 0, 254)
    return im


def make_splash(out: Path = OUT, version: str | None = None) -> Path:
    if version is None:
        sys.path.insert(0, str(ROOT / "src"))
        from simtool import __version__ as version
    splash_image(version).save(out, format="PNG")
    return out


def main() -> int:
    print(f"Loading screen: {make_splash()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
