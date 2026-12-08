"""Window frame in the company colours (REQ-GEN-050).

The own window keeps the native Windows frame (snap, resize edges, system buttons) and asks the Desktop Window
Manager to paint its title bar and border in the primary colour of the theme. Coloured title bars exist from
Windows 11 on; elsewhere every call is a harmless no-op.
"""
from __future__ import annotations

import re
import sys

# DwmSetWindowAttribute attributes (Windows 11, build 22000 and later)
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _rgb(hex_colour: str) -> tuple[int, int, int]:
    h = hex_colour.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def luminance(hex_colour: str) -> float:
    """Relative luminance (WCAG 2) of a #RRGGBB colour, 0 (black) to 1 (white)."""
    def lin(c: int) -> float:
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in _rgb(hex_colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def text_for(hex_colour: str) -> str:
    """White or near-black text, whichever has the better contrast on the colour."""
    lum = luminance(hex_colour)
    return "#FFFFFF" if (1.05 / (lum + 0.05)) >= ((lum + 0.05) / 0.0625) else "#161B22"


def colorref(hex_colour: str) -> int:
    """#RRGGBB as a Windows COLORREF (0x00BBGGRR)."""
    r, g, b = _rgb(hex_colour)
    return r | (g << 8) | (b << 16)


def frame_colours(theme: dict) -> dict[str, str]:
    """Caption, border and text colours of the frame for a theme."""
    primary = (theme.get("colors") or {}).get("primary") or "#0B3F75"
    if not HEX.match(primary):
        primary = "#0B3F75"
    return {"caption": primary, "border": primary, "text": text_for(primary)}


def _hwnd(window) -> int | None:
    native = getattr(window, "native", None)              # WinForms form of pywebview on Windows
    handle = getattr(native, "Handle", None)
    if handle is not None:
        try:
            return int(handle.ToInt64())
        except Exception:                                  # noqa: BLE001
            pass
    try:
        import ctypes
        return ctypes.windll.user32.FindWindowW(None, window.title) or None
    except Exception:                                      # noqa: BLE001
        return None


def paint(window, theme: dict) -> bool:
    """Paints the frame of a pywebview window; True if Windows accepted the colours."""
    if sys.platform != "win32" or window is None:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        hwnd = _hwnd(window)
        if not hwnd:
            return False
        dwm = ctypes.windll.dwmapi
        ok = True
        cols = frame_colours(theme)
        for attr, key in ((DWMWA_CAPTION_COLOR, "caption"), (DWMWA_BORDER_COLOR, "border"), (DWMWA_TEXT_COLOR, "text")):
            value = wintypes.DWORD(colorref(cols[key]))
            ok &= dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), attr, ctypes.byref(value), ctypes.sizeof(value)) == 0
        return bool(ok)
    except Exception:                                      # noqa: BLE001 — never stop the application for the frame
        return False
