"""Pictures in the terminal: the saints' icons, the double-headed eagle at the head
of the tab column and the cross above the hymns.

Kitty and Ghostty are the measure; every other terminal gets the nearest its own
way of drawing allows (term.py finds out which that is):

* ``kitty``  — Kitty graphics (Kitty, Ghostty, saintd's own window; also through
  tmux). Each picture is sent to the terminal once and shown through Unicode
  placeholder cells, so it scrolls and clips like text; the eagle's light pulses
  by switching between pictures the terminal already holds.
* ``iterm``  — iTerm2 inline images (iTerm2, WezTerm, Konsole, mlterm, VS Code, mintty).
* ``sixel``  — Sixel graphics (foot, xterm, Contour, Windows Terminal, ...).
  For these two the picture is cut into one strip for each line of cells and drawn
  over the text after Textual has written its update of the screen. A line of a
  picture that is still on the screen as it was drawn is left out of the update
  (writing it would wipe the picture, and drawing it again would make it blink); a
  line the update does write gets its strip again. The eagle's light pulses by
  sending each step again: in one piece with Sixel, which a terminal shows only once
  all of it has come.
* ``blocks`` — mosaics of coloured cells: sextants, six parts a cell, where the
  terminal draws them itself; half blocks, two parts a cell, elsewhere. The gilded
  frames, the eagle and its pulse are drawn as in Kitty, only coarser.
* ``off``    — an ornamental frame with the saint's initial.
"""

from __future__ import annotations

import base64
import io
import itertools
import random
import re
import sys
import threading
import time
import weakref
from pathlib import Path

from rich.console import Console, ConsoleOptions, RenderResult
from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual.geometry import Region
from textual.widget import Widget

from . import art, eagle, mosaic, term
from .system import WINDOWS

try:                                    # Pillow: a dependency of saintd
    from PIL import Image as PILImage
except Exception:                       # pragma: no cover - images are optional
    PILImage = None

try:                                    # the screen updates Textual writes to the terminal
    from textual._compositor import ChopsUpdate, CompositorUpdate, LayoutUpdate
    from textual.strip import Strip
except Exception:                       # pragma: no cover - a Textual without them: no Sixel or iTerm2 pictures
    ChopsUpdate = CompositorUpdate = LayoutUpdate = Strip = None

PICTURE_MODES = ("kitty", "iterm", "sixel", "blocks")
OVERLAY_MODES = ("iterm", "sixel")      # drawn over the text after each update of the screen


def prepare(mode: str) -> str:
    """The mode that will work for the one asked for (before the interface starts, or when
    Settings change it)."""
    if mode in PICTURE_MODES and PILImage is None:
        return "off"
    if mode in OVERLAY_MODES and (CompositorUpdate is None or (mode == "sixel" and not term.current().cell_px[0])):
        return "blocks"                 # Sixel needs the size of a cell in pixels
    return mode


def fine_blocks(app=None) -> bool:
    """Colour-block pictures in sextants (six parts a cell) rather than half blocks."""
    try:
        if app is not None and app.ctx.cfg["glyphs"] == "ascii":
            return False
    except Exception:
        pass
    return term.current().sextants


def emblem_shown(mode: str, app=None) -> bool:
    """The eagle heads the tab column (rather than its line of text) in this mode."""
    if mode not in PICTURE_MODES or not (art.available() and eagle.available()):
        return False
    return mode != "blocks" or fine_blocks(app)


# ---------------------------------------------------------------- image loading

_cache: dict[tuple[str, float], "PILImage.Image"] = {}


def load(path: Path | str | None):
    """A Pillow image in RGB(A), or None."""
    if not path or PILImage is None:
        return None
    p = Path(path)
    try:
        key = (str(p), p.stat().st_mtime)
    except OSError:
        return None
    if key in _cache:
        return _cache[key]
    try:
        im = PILImage.open(p)
        im.load()
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "transparency" in im.info or im.mode in ("LA", "P") else "RGB")
    except Exception:
        return None
    if len(_cache) > 64:
        _cache.clear()
    _cache[key] = im
    return im


def fit_cells(img_w: int, img_h: int, max_cols: int, max_rows: int, cell_px: tuple[int, int]) -> tuple[int, int]:
    """Columns and rows that show the picture as large as possible inside the
    box without distorting it."""
    cw, ch = cell_px if cell_px[0] and cell_px[1] else (10, 20)
    if img_w <= 0 or img_h <= 0 or max_cols <= 0 or max_rows <= 0:
        return 0, 0
    scale = min(max_cols * cw / img_w, max_rows * ch / img_h)
    cols = max(1, min(max_cols, round(img_w * scale / cw)))
    rows = max(1, min(max_rows, round(img_h * scale / ch)))
    return cols, rows


def _flatten(im, bg: tuple[int, int, int]):
    if im.mode == "RGBA":
        base = PILImage.new("RGB", im.size, bg)
        base.paste(im, mask=im.split()[3])
        return base
    return im.convert("RGB") if im.mode != "RGB" else im


def _fitted(im, wpx: int, hpx: int, bg):
    """The picture as large as it goes, undistorted, in the middle of wpx x hpx pixels of bg."""
    src = _flatten(im, bg)
    sc = min(wpx / src.width, hpx / src.height)
    pic = src.resize((max(1, round(src.width * sc)), max(1, round(src.height * sc))), PILImage.LANCZOS)
    canvas = PILImage.new("RGB", (wpx, hpx), bg)
    canvas.paste(pic, ((wpx - pic.width) // 2, (hpx - pic.height) // 2))
    return canvas


def _cell_px() -> tuple[int, int]:
    cw, ch = term.current().cell_px
    return (cw, ch) if cw and ch else (10, 20)


def _blank(w: int, h: int) -> Text:
    return Text(" " * w + ("\n" + " " * w) * (h - 1)) if w > 0 and h > 0 else Text("")


# ---------------------------------------------------------------- kitty graphics

_PLACEHOLDER = "\U0010EEEE"
# row/column diacritics from the Kitty graphics protocol (all 297 of rowcolumn-diacritics.txt)
_DIACRITICS = [
    0x0305, 0x030D, 0x030E, 0x0310, 0x0312, 0x033D, 0x033E, 0x033F, 0x0346, 0x034A, 0x034B, 0x034C,
    0x0350, 0x0351, 0x0352, 0x0357, 0x035B, 0x0363, 0x0364, 0x0365, 0x0366, 0x0367, 0x0368, 0x0369,
    0x036A, 0x036B, 0x036C, 0x036D, 0x036E, 0x036F, 0x0483, 0x0484, 0x0485, 0x0486, 0x0487, 0x0592,
    0x0593, 0x0594, 0x0595, 0x0597, 0x0598, 0x0599, 0x059C, 0x059D, 0x059E, 0x059F, 0x05A0, 0x05A1,
    0x05A8, 0x05A9, 0x05AB, 0x05AC, 0x05AF, 0x05C4, 0x0610, 0x0611, 0x0612, 0x0613, 0x0614, 0x0615,
    0x0616, 0x0617, 0x0657, 0x0658, 0x0659, 0x065A, 0x065B, 0x065D, 0x065E, 0x06D6, 0x06D7, 0x06D8,
    0x06D9, 0x06DA, 0x06DB, 0x06DC, 0x06DF, 0x06E0, 0x06E1, 0x06E2, 0x06E4, 0x06E7, 0x06E8, 0x06EB,
    0x06EC, 0x0730, 0x0732, 0x0733, 0x0735, 0x0736, 0x073A, 0x073D, 0x073F, 0x0740, 0x0741, 0x0743,
    0x0745, 0x0747, 0x0749, 0x074A, 0x07EB, 0x07EC, 0x07ED, 0x07EE, 0x07EF, 0x07F0, 0x07F1, 0x07F3,
    0x0816, 0x0817, 0x0818, 0x0819, 0x081B, 0x081C, 0x081D, 0x081E, 0x081F, 0x0820, 0x0821, 0x0822,
    0x0823, 0x0825, 0x0826, 0x0827, 0x0829, 0x082A, 0x082B, 0x082C, 0x082D, 0x0951, 0x0953, 0x0954,
    0x0F82, 0x0F83, 0x0F86, 0x0F87, 0x135D, 0x135E, 0x135F, 0x17DD, 0x193A, 0x1A17, 0x1A75, 0x1A76,
    0x1A77, 0x1A78, 0x1A79, 0x1A7A, 0x1A7B, 0x1A7C, 0x1B6B, 0x1B6D, 0x1B6E, 0x1B6F, 0x1B70, 0x1B71,
    0x1B72, 0x1B73, 0x1CD0, 0x1CD1, 0x1CD2, 0x1CDA, 0x1CDB, 0x1CE0, 0x1DC0, 0x1DC1, 0x1DC3, 0x1DC4,
    0x1DC5, 0x1DC6, 0x1DC7, 0x1DC8, 0x1DC9, 0x1DCB, 0x1DCC, 0x1DD1, 0x1DD2, 0x1DD3, 0x1DD4, 0x1DD5,
    0x1DD6, 0x1DD7, 0x1DD8, 0x1DD9, 0x1DDA, 0x1DDB, 0x1DDC, 0x1DDD, 0x1DDE, 0x1DDF, 0x1DE0, 0x1DE1,
    0x1DE2, 0x1DE3, 0x1DE4, 0x1DE5, 0x1DE6, 0x1DFE, 0x20D0, 0x20D1, 0x20D4, 0x20D5, 0x20D6, 0x20D7,
    0x20DB, 0x20DC, 0x20E1, 0x20E7, 0x20E9, 0x20F0, 0x2CEF, 0x2CF0, 0x2CF1, 0x2DE0, 0x2DE1, 0x2DE2,
    0x2DE3, 0x2DE4, 0x2DE5, 0x2DE6, 0x2DE7, 0x2DE8, 0x2DE9, 0x2DEA, 0x2DEB, 0x2DEC, 0x2DED, 0x2DEE,
    0x2DEF, 0x2DF0, 0x2DF1, 0x2DF2, 0x2DF3, 0x2DF4, 0x2DF5, 0x2DF6, 0x2DF7, 0x2DF8, 0x2DF9, 0x2DFA,
    0x2DFB, 0x2DFC, 0x2DFD, 0x2DFE, 0x2DFF, 0xA66F, 0xA67C, 0xA67D, 0xA6F0, 0xA6F1, 0xA8E0, 0xA8E1,
    0xA8E2, 0xA8E3, 0xA8E4, 0xA8E5, 0xA8E6, 0xA8E7, 0xA8E8, 0xA8E9, 0xA8EA, 0xA8EB, 0xA8EC, 0xA8ED,
    0xA8EE, 0xA8EF, 0xA8F0, 0xA8F1, 0xAAB0, 0xAAB2, 0xAAB3, 0xAAB7, 0xAAB8, 0xAABE, 0xAABF, 0xAAC1,
    0xFE20, 0xFE21, 0xFE22, 0xFE23, 0xFE24, 0xFE25, 0xFE26, 0x10A0F, 0x10A38, 0x1D185, 0x1D186, 0x1D187,
    0x1D188, 0x1D189, 0x1D1AA, 0x1D1AB, 0x1D1AC, 0x1D1AD, 0x1D242, 0x1D243, 0x1D244,
]
MAX_CELLS = len(_DIACRITICS)            # the largest picture in rows or columns (297)
_ids = itertools.count(random.randint(1000, 0xFFFF) << 8)
_sent: dict[tuple, int] = {}            # (path, mtime, cols, rows, bg) -> image id already in the terminal


def _tgp(**kw) -> str:
    payload = kw.pop("payload", None)
    ctrl = ",".join(f"{k}={v}" for k, v in kw.items() if v is not None)
    return f"\x1b_G{ctrl}{';' + payload if payload else ''}\x1b\\"


def _kitty_out(write, data: str) -> None:
    """Kitty graphics commands to the terminal; inside tmux, passed through it."""
    write(term.tmux_wrap(data) if term.current().passthrough else data)


class KittyImage:
    """Rich renderable: placeholder cells for an image held by the terminal (cols x rows of
    them; from row0, col0 of the image's own cells, for a part of it)."""

    def __init__(self, image_id: int, cols: int, rows: int, col0: int = 0, row0: int = 0) -> None:
        self.image_id, self.cols, self.rows, self.col0, self.row0 = image_id, cols, rows, col0, row0
        i = image_id & 0xFFFFFF
        self.style = Style(color=f"rgb({(i >> 16) & 255},{(i >> 8) & 255},{i & 255})")

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        cols = range(self.col0, self.col0 + self.cols)
        for r in range(self.rows):
            rd = chr(_DIACRITICS[self.row0 + r])
            yield Segment("".join(_PLACEHOLDER + rd + chr(_DIACRITICS[c]) for c in cols), self.style)
            if r < self.rows - 1:
                yield Segment.line()


def kitty_send(write, key: tuple, im, cols: int, rows: int, cell_px: tuple[int, int],
               bg: tuple[int, int, int]) -> int:
    """Send the picture to the terminal (once per size) and return its id."""
    if key in _sent:
        return _sent[key]
    cw, ch = cell_px if cell_px[0] else (10, 20)
    pic = _flatten(im, bg).resize((max(1, cols * cw), max(1, rows * ch)), PILImage.LANCZOS)
    buf = io.BytesIO()
    pic.save(buf, format="PNG", optimize=False)
    data = base64.standard_b64encode(buf.getvalue()).decode("ascii")
    image_id = next(_ids) & 0xFFFFFF or 1
    out = []
    first = True
    while data:
        chunk, data = data[:4096], data[4096:]
        if first:
            out.append(_tgp(a="t", i=image_id, f=100, t="d", q=2, m=1 if data else 0, payload=chunk))
            first = False
        else:
            out.append(_tgp(m=1 if data else 0, q=2, payload=chunk))
    out.append(_tgp(a="p", U=1, i=image_id, c=cols, r=rows, q=2))
    _kitty_out(write, "".join(out))
    _sent[key] = image_id
    return image_id


def kitty_forget(write, keys) -> None:
    """The terminal can let go of these pictures (sent with kitty_send under these keys)."""
    for key in keys:
        image_id = _sent.pop(key, None)
        if image_id is not None and image_id not in _sent.values():
            try:
                _kitty_out(write, _tgp(a="d", d="I", i=image_id, q=2))
            except Exception:
                pass


def kitty_forget_all(write) -> None:
    for image_id in set(_sent.values()):
        try:
            _kitty_out(write, _tgp(a="d", d="I", i=image_id, q=2))
        except Exception:
            pass
    _sent.clear()


# ---------------------------------------------------------------- Sixel and iTerm2 strips

_SIXEL_CHARS = bytes(range(63, 127)) + bytes(192)       # six pixels (0-63) -> "?" ... "~"
_SIXEL_RUN = re.compile(rb"(.)\1{3,}")


def _sixel_run(m) -> bytes:
    return b"!%d%c" % (len(m.group(0)), m.group(1)[0])


def sixel(im, colours: int = 256) -> str:
    """The picture as Sixel graphics, in up to 256 colours of its own.

    Every colour is defined before the picture starts (xterm draws a colour defined
    in the middle of a picture wrongly), the pixels it does not set are left as they
    are, and no line feed follows the last band of six rows: the picture takes no
    more room than its own."""
    im = im.convert("RGB")
    w, h = im.size
    q = im.quantize(colors=colours, method=PILImage.Quantize.MEDIANCUT)       # smooth light, no rings
    pal = q.getpalette() or []
    data = q.tobytes()
    out = [b'\x1bP0;1;0q"1;1;%d;%d' % (w, h)]
    for c in sorted(set(data)):
        r, g, b = pal[3 * c:3 * c + 3]
        out.append(b"#%d;2;%d;%d;%d" % (c, (r * 100 + 127) // 255, (g * 100 + 127) // 255, (b * 100 + 127) // 255))
    for top in range(0, h, 6):
        masks: dict[int, bytearray] = {}
        for k in range(min(6, h - top)):
            bit = 1 << k
            for x, c in enumerate(data[(top + k) * w:(top + k + 1) * w]):
                m = masks.get(c)
                if m is None:
                    m = masks[c] = bytearray(w)
                m[x] |= bit
        first = True
        for c, m in masks.items():
            six = bytes(m).translate(_SIXEL_CHARS).rstrip(b"?")
            if six:
                out.append(b"#%d" % c if first else b"$#%d" % c)
                out.append(_SIXEL_RUN.sub(_sixel_run, six))
                first = False
        if top + 6 < h:
            out.append(b"-")
    out.append(b"\x1b\\")
    return b"".join(out).decode("ascii")


def iterm_image(im, cols: int, rows: int = 1) -> str:
    """The picture as an iTerm2 inline image filling cols x rows cells, the cursor left where it was."""
    buf = io.BytesIO()
    im.convert("RGB").save(buf, format="JPEG", quality=90, subsampling=0)
    data = buf.getvalue()
    return (f"\x1b]1337;File=inline=1;size={len(data)};width={cols};height={rows};preserveAspectRatio=0;"
            f"doNotMoveCursor=1:{base64.standard_b64encode(data).decode('ascii')}\x07")


class Strips:
    """A picture cut into one strip for each line of cells, each ready for the terminal.

    With whole, a Sixel picture also comes in one piece: terminals show a Sixel picture
    only once all of it has come, so a step of the eagle's light sent in one piece shows
    all at once, where strips would show it line by line."""

    def __init__(self, key, pic, cols: int, rows: int, mode: str, cell_px: tuple[int, int],
                 whole: bool = False) -> None:
        cw, ch = cell_px
        if pic.size != (cols * cw, rows * ch):
            pic = pic.resize((cols * cw, rows * ch), PILImage.LANCZOS)
        self.key, self.cols, self.rows, self.mode, self.ch = key, cols, rows, mode, ch
        self.parts = [pic.crop((0, r * ch, cols * cw, (r + 1) * ch)) for r in range(rows)]
        self.data = [sixel(p) if mode == "sixel" else iterm_image(p, cols) for p in self.parts]
        self.size = sum(map(len, self.data))
        self.whole = sixel(pic) if whole and mode == "sixel" else ""
        self._short: dict[int, str] = {}

    def row(self, i: int, last_but_one: bool = False) -> str:
        """Line i of the picture. On the last line but one of the screen a Sixel strip is cut
        to whole bands of six rows: some terminals take the band that spills into the last
        line for a picture reaching it, and scroll the screen."""
        if not (last_but_one and self.mode == "sixel" and self.ch % 6):
            return self.data[i]
        if i not in self._short:
            part = self.parts[i]
            self._short[i] = sixel(part.crop((0, 0, part.width, self.ch // 6 * 6))) if self.ch >= 6 else ""
        return self._short[i]


_overlaid: "weakref.WeakSet[SaintIcon]" = weakref.WeakSet()       # widgets holding strips to draw


def with_pictures(app, update):
    """Textual's update of the screen, with the Sixel or iTerm2 pictures drawn over it
    (SaintDirectoryApp._display hands every update through here)."""
    if CompositorUpdate is None or not _overlaid or not isinstance(update, CompositorUpdate):
        return update
    return _WithPictures(update, app)


if CompositorUpdate is not None:
    class _WithPictures(CompositorUpdate):
        def __init__(self, inner, app) -> None:
            self.inner, self.app = inner, app

        def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
            yield from self.inner.__rich_console__(console, options)

        def render_segments(self, console: Console) -> str:
            try:
                pictures = _overlay(self.app, self.inner)      # first: it may leave cells out of the update
            except Exception:
                pictures = ""
            return self.inner.render_segments(console) + pictures


def _overlay(app, update) -> str:
    """The strips of every picture on a line this update writes. Where a picture is still on
    the screen as it was drawn, the update leaves its cells alone instead: writing them would
    wipe the picture, and drawing it again would make it blink."""
    touched = None                                  # a full update: every line
    if ChopsUpdate is not None and isinstance(update, ChopsUpdate):
        touched = _written(update.spans)
    screen, height = app.screen, app.size.height
    return "".join(row for widget in list(_overlaid)
                   for row in widget._overlay_rows(screen, height, touched, update))


def forget_drawn() -> None:
    """The terminal no longer shows what was drawn on it (saintd was suspended): every
    Sixel and iTerm2 picture is drawn afresh with the next update."""
    for widget in list(_overlaid):
        widget._shown.clear()


def _leave_out(update, x: int, y: int, width: int) -> bool:
    """Take the cells x .. x + width of line y (one piece of the line between two edges of
    widgets) out of a screen update. False where that cannot be done."""
    try:
        if ChopsUpdate is not None and isinstance(update, ChopsUpdate):
            line = update.chops[y]
            if x not in line:
                return False
            line[x] = None                          # a piece Textual skips
            return True
        if LayoutUpdate is not None and isinstance(update, LayoutUpdate):
            i = y - update.region.y
            pieces = getattr(update.strips[i], "mapping", None)       # offset -> strip, in order
            if pieces is None or x not in pieces:
                return False
            pieces = dict(pieces)
            pieces[x] = Strip([Segment(f"\x1b[{width}C")], width)      # move past the cells
            update.strips[i] = pieces.values()      # still a view of a mapping: another picture may follow
            return True
    except Exception:
        pass
    return False


def _written(span_list):
    """For a partial update: does it write anything of line y between columns a and b?"""
    spans: dict[int, list[tuple[int, int]]] = {}
    for y, x1, x2 in span_list:
        spans.setdefault(y, []).append((x1, x2))
    return lambda y, a, b: any(x1 < b and a < x2 for x1, x2 in spans.get(y, ()))


def _repaint(screen, cells: list[tuple[int, int, int]]) -> list[str]:
    """What Textual last drew in these places (x, y, width), drawn again: where a terminal
    cleared more than a picture's own cells."""
    out = []
    width = screen.size.width
    console = screen.app.console
    for x, y, w in cells:
        while w > 0 and x < width:
            try:
                widget, region = screen.get_widget_at(x, y)
                n = max(1, min(w, region.right - x))
                strip = widget.render_lines(Region(x - region.x, y - region.y, n, 1))[0]
                out.append(f"\x1b[{y + 1};{x + 1}H" + strip.crop(0, n).render(console))
            except Exception:
                n = 1
            x, w = x + n, w - n
    return out


def _draw_now(widget: "SaintIcon") -> None:
    """Draw a widget's strips at once (a step of the eagle's light), outside Textual's updates."""
    try:
        app = widget.app
        driver = app._driver
        if driver is None or app.is_headless:
            return
        rows = widget._overlay_rows(app.screen, app.size.height, None)
        if not rows:
            return
        x, y = app.screen.outer_size.clamp_offset(app.cursor_position)
        data = "".join(rows) + f"\x1b[{y + 1};{x + 1}H"
        if getattr(app, "_sync_available", False):
            data = "\x1b[?2026h" + data + "\x1b[?2026l"
        step = 8192 if WINDOWS else len(data)       # as Textual writes on Windows
        for i in range(0, len(data), step):
            driver.write(data[i:i + step])
    except Exception:
        pass


# ---------------------------------------------------------------- the widget

class SaintIcon(Widget):
    """An icon of a saint, drawn the best way the terminal allows. Where pictures can be
    shown it stands in a gilded arched frame, and a saint without a picture gets a
    painted icon blank (gold leaf, halo, initial)."""

    DEFAULT_CSS = """
    SaintIcon { width: 24; height: 14; }
    """

    def __init__(self, *, id: str | None = None, classes: str | None = None, framed: bool = True) -> None:
        super().__init__(id=id, classes=classes)
        self.path: Path | None = None
        self.initial = "☦"
        self.label = ""
        self.mode = "off"
        self.framed = framed
        self._ready: dict[tuple, object] = {}      # pictures painted in the background (Kitty: to send; blocks: mosaics)
        self._painting: set[tuple] = set()
        self._strips: Strips | None = None          # Sixel, iTerm2: the picture shown
        self._wanted = None                         # ... and the one being made
        self._shown: dict[int, tuple] = {}          # line of the screen -> the strip on it, still in place
        self._shown_at = None                       # (region, size of the screen) where they were drawn

    # -- state
    def show(self, path: Path | None, initial: str = "", mode: str | None = None, label: str | None = None) -> None:
        changed = (path != self.path) or (mode is not None and mode != self.mode) or \
                  (bool(initial) and initial != self.initial) or (label is not None and label != self.label)
        self.path = path
        if initial:
            self.initial = initial
        if label is not None:
            self.label = label
        if mode is not None and mode != self.mode:
            self.mode = mode
            self._mode_changed()
        if changed:
            self.refresh(layout=True)

    def set_mode(self, mode: str) -> None:
        self.show(self.path, mode=mode)

    def _mode_changed(self) -> None:
        self._ready.clear()
        if self.mode not in OVERLAY_MODES:
            self._drop_strips()

    def fancy(self) -> bool:
        """The painted frame (and icon blanks): wherever pictures are shown."""
        return self.framed and self.mode in PICTURE_MODES and art.available()

    def picture_key(self) -> tuple:
        im_path = str(self.path) if self.path and load(self.path) is not None else ""
        try:
            st = self.path.stat().st_mtime if im_path else 0
        except OSError:
            st = 0
        return ("kiot", im_path or f"blank:{self.initial}:{self.label}", st)

    def picture(self, wpx: int, hpx: int, bg: tuple[int, int, int]):
        """The picture to show at this pixel size: framed icon, icon blank, or the raw icon."""
        im = load(self.path) if self.path else None
        if self.fancy():
            if im is not None:
                return art.kiot(im, wpx, hpx, bg)
            return art.icon_blank(self.initial, wpx, hpx, bg, self.label)
        return im

    def _box_picture(self, w: int, h: int, bg):
        """The picture filling the whole box of w x h cells (Sixel, iTerm2, colour blocks)."""
        cw, ch = _cell_px()
        pic = self.picture(w * cw, h * ch, bg)
        if pic is None:
            return None
        if self.fancy():
            return pic
        return _fitted(pic, w * cw, h * ch, bg)

    def _later(self, key: tuple, make, done) -> None:
        """make() in the background, then done(result) in the interface's own thread."""
        if key in self._painting:
            return
        self._painting.add(key)

        def run() -> None:
            try:
                result = make()
            except Exception:
                result = None

            def finish() -> None:
                self._painting.discard(key)
                done(result)
            try:
                self.app.call_from_thread(finish)
            except Exception:
                self._painting.discard(key)
        threading.Thread(target=run, name="saintd-paint", daemon=True).start()

    def _keep(self, key: tuple, value) -> None:
        if value is not None:
            if len(self._ready) > 6:
                self._ready.clear()
            self._ready[key] = value
            self.refresh()

    # -- Sixel and iTerm2: strips drawn over the text
    def _drop_strips(self) -> None:
        self._strips = None
        self._wanted = None
        self._unlist()

    def _unlist(self) -> None:
        """Nothing of this picture is drawn over the text any more."""
        _overlaid.discard(self)
        self._shown.clear()
        self._shown_at = None

    def _lose(self, touched) -> None:
        """An update writes over these lines of the picture (all when touched is None):
        they show it no more."""
        if touched is None or self._shown_at is None:
            self._shown.clear()
            return
        region = self._shown_at[0]
        for y in [y for y in self._shown if touched(y, region.x, region.right)]:
            del self._shown[y]

    def _overlay_strips(self) -> Strips | None:
        return self._strips

    def _want_strips(self, key: tuple, w: int, h: int, bg, make) -> None:
        """Make the strips for key in the background; the picture shown stays until they are ready."""
        held = self._strips
        if held is not None and held.key == key:
            _overlaid.add(self)
            return
        if held is not None and (held.cols, held.rows) != (w, h):
            self._drop_strips()                     # the old picture no longer fits the box
        if self._wanted == key:
            return
        self._wanted = key
        mode, cell = self.mode, _cell_px()

        def made() -> Strips | None:
            pic = make()
            return Strips(key, pic, w, h, mode, cell) if pic is not None else None

        def done(strips: Strips | None) -> None:
            if self._wanted != key or self.mode != mode:
                return                              # asked for something else meanwhile
            self._wanted = None
            if strips is None:
                self._drop_strips()
                return
            self._strips = strips
            _overlaid.add(self)
            self.refresh()
        self._later(("strips", key), made, done)

    def _overlay_rows(self, screen, height: int, touched, update=None) -> list[str]:
        """What to send for this picture after an update of the screen: the strips of the lines
        of it that the update writes (all when touched is None) and that show nothing over it.
        A line still showing the strip it needs is left out of the update instead, so the
        picture stays in place rather than blink. With no update (a step of the eagle's
        light), the lines whose strip changes. A picture drawn whole goes in one piece where
        it has one (a Sixel picture shows only once all of it has come)."""
        strips = self._overlay_strips()
        geo = None
        if strips is not None and self.mode in OVERLAY_MODES:
            try:
                if self.is_attached and self.screen is screen and self.display:
                    geo = screen.find_widget(self)
            except Exception:
                geo = None
        if geo is not None:
            region = geo.region
            vis = region.intersection(geo.clip)
            if (region.width, region.height) != (strips.cols, strips.rows) or vis.width != region.width \
                    or not vis.height:
                geo = None
        if geo is None:
            if update is not None:
                self._lose(touched)
            return []
        place = (region, screen.size)
        if self._shown_at != place:                 # moved, or the screen changed size: drawn afresh
            self._shown.clear()
            self._shown_at = place
        try:
            cuts = screen._compositor.cuts
        except Exception:
            cuts = None
        x, right = region.x, region.right

        def clear(y: int) -> bool:
            if y >= height - 1:                     # never the last line: a picture there scrolls the screen
                return False
            if cuts is not None and y < len(cuts) and any(x < c < right for c in cuts[y]):
                return False                        # something lies over part of this line
            try:
                return screen.get_widget_at(x, y)[0] is self
            except Exception:
                return False

        def strip_of(y: int) -> tuple:
            return (strips, y - region.y, y == height - 2)

        lines = range(vis.y, vis.bottom)
        free = [y for y in lines if clear(y)]
        spill = term.current().family == "konsole"  # Konsole clears a cell more (and under Sixel, a line more)
        if update is None:
            draw = [y for y in free if self._shown.get(y) != strip_of(y)]
        else:
            keep = not (spill and self.mode == "sixel")
            free_set = set(free)
            draw = []
            for y in lines:
                if touched is not None and not touched(y, x, right):
                    continue                        # the update leaves this line alone
                if y in free_set and keep and y in self._shown and _leave_out(update, x, y, region.width):
                    if self._shown[y] != strip_of(y):
                        draw.append(y)              # a new strip over the old one
                    continue
                self._shown.pop(y, None)            # the update wipes it
                if y in free_set:
                    draw.append(y)
            if spill and self.mode == "sixel" and draw:
                draw = [y for y in free if y >= draw[0]]        # each strip clears the line under it
        out = []
        if not draw:
            return out
        if strips.whole and draw == list(range(region.y, region.bottom)) and draw[-1] < height - 2:
            out.append(f"\x1b[{region.y + 1};{x + 1}H{strips.whole}")
            drawn = draw
        else:
            drawn = []
            for y in draw:
                data = strips.row(y - region.y, last_but_one=y == height - 2)
                if data:
                    out.append(f"\x1b[{y + 1};{x + 1}H{data}")
                    drawn.append(y)
        for y in drawn:
            self._shown[y] = strip_of(y)
        if spill and drawn:
            out.extend(_repaint(screen, [(right, y, 1) for y in drawn]))
            if self.mode == "sixel" and drawn[-1] + 1 < height - 1:
                out.extend(_repaint(screen, [(x, drawn[-1] + 1, strips.cols + 1)]))
                self._shown.pop(drawn[-1] + 1, None)
        return out

    # -- drawing
    def _bg(self) -> tuple[int, int, int]:
        try:
            c = self.background_colors[1]
            return (c.r, c.g, c.b)
        except Exception:
            return (0, 0, 0)

    def _write(self, data: str) -> None:
        driver = getattr(self.app, "_driver", None)
        if driver is not None:
            driver.write(data)
        elif sys.__stdout__:
            sys.__stdout__.write(data)
            sys.__stdout__.flush()

    def render(self):
        w, h = min(self.content_size.width, MAX_CELLS), min(self.content_size.height, MAX_CELLS)
        im = load(self.path) if self.path else None
        has_picture = self.fancy() or im is not None
        if self.mode not in OVERLAY_MODES or not has_picture or w < 2 or h < 1:
            self._drop_strips()
        if self.mode == "off" or not has_picture or w < 2 or h < 1:
            return self._ornament(w, h)
        bg = self._bg()
        if self.mode in OVERLAY_MODES:
            key = (*self.picture_key(), w, h, bg, _cell_px(), self.mode, self.fancy())
            self._want_strips(key, w, h, bg, lambda: self._box_picture(w, h, bg))
            return _blank(w, h)
        if self.mode == "blocks":
            fine = fine_blocks(self.app)
            if self.fancy():
                key = ("mosaic", *self.picture_key(), w, h, bg, fine)
                cells = self._ready.get(key)
                if cells is None:
                    self._later(key, lambda: mosaic.picture(self._box_picture(w, h, bg), w, h, bg, fine),
                                lambda c: self._keep(key, c))
                    return _blank(w, h)
                return mosaic.Mosaic(cells)
            cols, rows = fit_cells(im.width, im.height, w, h, _cell_px())       # the cells' own shape
            key = ("mosaic", str(self.path), cols, rows, bg, fine)
            cells = self._ready.get(key)
            if cells is None:
                self._later(key, lambda: mosaic.picture(im, cols, rows, bg, fine), lambda c: self._keep(key, c))
                return _blank(w, h)
            return _Centered(mosaic.Mosaic(cells), cols, rows, w, h)
        # Kitty graphics
        if self.fancy() and w >= 4 and h >= 2:
            key = (*self.picture_key(), w, h, bg)
            image_id = _sent.get(key)
            if image_id is None:
                pic = self._ready.pop(key, None)
                if pic is None:                      # paint it in the background; the panel stays smooth
                    cw, ch = _cell_px()
                    self._later(key, lambda: self.picture(w * cw, h * ch, bg), lambda p: self._keep(key, p))
                    return _blank(w, h)
                image_id = kitty_send(self._write, key, pic, w, h, term.current().cell_px, bg)
            return KittyImage(image_id, w, h)
        if im is None:
            return self._ornament(w, h)
        info = term.current()
        cols, rows = fit_cells(im.width, im.height, w, h, info.cell_px or (10, 20))
        st = self.path.stat().st_mtime if self.path else 0
        image_id = kitty_send(self._write, (str(self.path), st, cols, rows, bg), im, cols, rows, info.cell_px, bg)
        return _Centered(KittyImage(image_id, cols, rows), cols, rows, w, h)

    def _ornament(self, w: int, h: int):
        """A gilded frame with a cross and the saint's initial, for saints
        without an icon (or when pictures are off)."""
        try:
            theme = self.app.current_theme
            gold, accent, fg = theme.primary, theme.accent, theme.foreground or "white"
        except Exception:
            gold, accent, fg = "yellow", "cyan", "white"
        ascii_only = False
        try:
            ascii_only = self.app.ctx.cfg["glyphs"] == "ascii"
        except Exception:
            pass
        tl, tr, bl, br, hz, vt = ("+", "+", "+", "+", "-", "|") if ascii_only else ("╔", "╗", "╚",
                                                                                 "╝", "═", "║")
        cross = "+" if ascii_only else "☦"
        t = Text(no_wrap=True, overflow="crop")
        if w < 6 or h < 4:
            t.append(self.initial, style=Style(color=gold, bold=True))
            return t
        fw = min(w, max(8, int(h * 1.6)))          # keep a portrait-like board
        pad = " " * ((w - fw) // 2)
        inner = fw - 2
        mid = h // 2
        for y in range(h):
            t.append(pad)
            if y == 0:
                t.append(tl + hz * inner + tr, style=Style(color=gold))
            elif y == h - 1:
                t.append(bl + hz * inner + br, style=Style(color=gold))
            else:
                t.append(vt, style=Style(color=gold))
                if y == mid - 2 and h >= 7:
                    t.append(cross.center(inner), style=Style(color=accent, bold=True))
                elif y == mid:
                    t.append(self.initial.center(inner), style=Style(color=fg, bold=True))
                elif y == mid + 2 and h >= 7:
                    t.append(("· · ·" if not ascii_only else ". . .").center(inner),
                             style=Style(color=gold, dim=True))
                else:
                    t.append(" " * inner)
                t.append(vt, style=Style(color=gold))
            if y < h - 1:
                t.append("\n")
        return t

    def on_unmount(self) -> None:
        self._unlist()


class Emblem(SaintIcon):
    """The double-headed eagle at the head of the tab column.

    The light behind it pulses when you switch tabs (pulse()). In Kitty and Ghostty
    every step of the light is painted in the background and sent to the terminal
    once; a pulse then only switches between pictures the terminal holds. With Sixel
    and iTerm2 images each step is sent again as it shows (fewer steps, and only while
    they stay small; with Sixel the whole eagle in one piece); in colour blocks each
    step is a mosaic."""

    DEFAULT_CSS = """
    Emblem { width: 100%; height: 6; }
    """
    ATTACK = 0.12                   # seconds to the height of a pulse
    DECAY = 1.1                     # seconds back to rest
    FPS = 30
    OVERLAY_FPS = 15                # Sixel, iTerm2: each step is sent again
    OVERLAY_LEVELS = 8
    OVERLAY_BUDGET = 320_000        # the most a step may take to send, in bytes, for the light to pulse

    def __init__(self, *, id: str | None = None, classes: str | None = None) -> None:
        super().__init__(id=id, classes=classes, framed=True)
        self.glow: tuple[int, int, int] | None = None
        self.level = 0                                  # the step of light shown now
        self.pulses = 0                                 # pulses asked for (the tests count them)
        self._energy = 0.0
        self._peak = 0.0
        self._rising = False
        self._last = 0.0
        self._timer = None
        self._sets: dict[tuple, list[int]] = {}        # Kitty: (cols, rows, bg, glow) -> image ids, step by step
        self._preparing: set[tuple] = set()
        self._failed: set[tuple] = set()                # painting went wrong: not tried again
        self._steps: list[Strips] | None = None         # Sixel, iTerm2: the strips of every step
        self._steps_key = None
        self._mosaics: tuple | None = None              # colour blocks: (key, the mosaic of every step)

    # -- the pictures
    def picture_key(self) -> tuple:
        return ("eagle", self.glow)

    def picture(self, wpx: int, hpx: int, bg):
        return eagle.frame(wpx, hpx, bg, self.glow, 0)        # the eagle at rest

    def fancy(self) -> bool:
        try:
            app = self.app
        except Exception:
            app = None
        return emblem_shown(self.mode, app)

    def _mode_changed(self) -> None:
        super()._mode_changed()
        self._sets.clear()                              # Kitty's pictures are forgotten on leaving Kitty graphics
        self._steps, self._steps_key, self._mosaics = None, None, None
        self._energy = self._peak = 0.0
        self._rising = False
        self.level = 0
        if self._timer is not None:
            self._timer.stop()
            self._timer = None

    def _set_key(self) -> tuple | None:
        w, h = min(self.content_size.width, MAX_CELLS), min(self.content_size.height, MAX_CELLS)
        if w < 4 or h < 2:
            return None
        return (w, h, self._bg(), self.glow)

    def _levels(self) -> int:
        if self.mode in OVERLAY_MODES:
            return len(self._steps) if self._steps else 1
        return eagle.LEVELS

    def ready(self) -> bool:
        """Every step of light can be shown at once (a pulse can play)."""
        key = self._set_key()
        if key is None:
            return False
        if self.mode == "kitty":
            return len(self._sets.get(key, ())) == eagle.LEVELS
        if self.mode in OVERLAY_MODES:
            return (self._steps_key == (*key, self.mode) and bool(self._steps) and len(self._steps) > 1
                    and self._steps[0].size <= self.OVERLAY_BUDGET)
        if self.mode == "blocks":
            return self._mosaics is not None and self._mosaics[0] == (*key, fine_blocks(self.app))
        return False

    def _prepare(self, key: tuple) -> None:
        """Kitty: paint every step of light in the background, then send them from the main thread."""
        if key in self._preparing or key in self._failed:
            return
        self._preparing.add(key)
        w, h, bg, glow = key
        cw, ch = _cell_px()

        def run() -> None:
            try:
                pics = eagle.frames(w * cw, h * ch, bg, glow)
            except Exception:
                pics = []
            try:
                self.app.call_from_thread(self._send, key, pics, 0)
            except Exception:
                pass
        threading.Thread(target=run, name="saintd-eagle", daemon=True).start()

    def _send(self, key: tuple, pics: list, i: int) -> None:
        """Send one step of light; the next follows on the next turn of the event loop,
        so the interface never stalls while they go out."""
        if not self.is_attached or not pics or self.mode != "kitty":
            self._preparing.discard(key)
            if not pics:
                self._failed.add(key)
            return
        w, h, bg, glow = key
        ids = self._sets.setdefault(key, [])
        if len(ids) == i:
            ids.append(kitty_send(self._write, ("eagle", glow, i, w, h, bg), pics[i], w, h,
                                  term.current().cell_px, bg))
        if i == 0:
            self.refresh()
        if i + 1 < len(pics):
            self.call_later(self._send, key, pics, i + 1)
        else:
            self._preparing.discard(key)
            if key == self._set_key():          # an older size or scheme finishing late keeps the new one
                self._forget_others(key)

    def _forget_others(self, keep: tuple) -> None:
        """Free the steps of light painted for an older colour scheme or size."""
        for key in [k for k in self._sets if k != keep]:
            for i, image_id in enumerate(self._sets.pop(key)):
                w, h, bg, glow = key
                _sent.pop(("eagle", glow, i, w, h, bg), None)
                try:
                    _kitty_out(self._write, _tgp(a="d", d="I", i=image_id, q=2))
                except Exception:
                    pass

    def _overlay_strips(self) -> Strips | None:
        if not self._steps:
            return None
        return self._steps[min(self.level, len(self._steps) - 1)]

    def _prepare_steps(self, key: tuple) -> None:
        """Sixel, iTerm2: paint and encode the steps of light in the background: the eagle at
        rest first (shown at once), then the others."""
        full = (*key, self.mode)
        if self._steps_key == full or ("steps", full) in self._painting:
            return
        w, h, bg, glow = key
        mode, cell = self.mode, _cell_px()
        if self._steps and (self._steps[0].cols, self._steps[0].rows) != (w, h):
            self._steps = None
            self._unlist()

        def step(i: int) -> Strips:
            return Strips(full, eagle.frame(w * cell[0], h * cell[1], bg, glow, i, self.OVERLAY_LEVELS),
                          w, h, mode, cell, whole=True)

        def rest() -> list[Strips]:
            return [step(0)]

        def more(first: list[Strips]) -> list[Strips]:
            if first[0].size > self.OVERLAY_BUDGET:
                return first                        # too much to send many times a second: the eagle stays still
            return first + [step(i) for i in range(1, self.OVERLAY_LEVELS)]

        def got_rest(steps) -> None:
            if not steps or self.mode != mode or self._set_key() != key:
                return
            self._steps, self._steps_key, self.level = steps, full, 0
            _overlaid.add(self)
            self.refresh()
            self._later(("more", full), lambda: more(steps), got_all)

        def got_all(steps) -> None:
            if steps and self._steps_key == full and self.mode == mode:
                self._steps = steps
        self._later(("steps", full), rest, got_rest)

    def _prepare_mosaics(self, key: tuple, fine: bool) -> None:
        full = (*key, fine)
        w, h, bg, glow = key
        cw, ch = _cell_px()

        def make() -> list:
            return [mosaic.Mosaic(mosaic.picture(eagle.bold(p), w, h, bg, fine))
                    for p in eagle.frames(w * cw, h * ch, bg, glow)]

        def done(frames) -> None:
            if frames and self._set_key() == key and self.mode == "blocks":
                self._mosaics = (full, frames)
                self.refresh()
        self._later(("mosaics", full), make, done)

    def render(self):
        if not self.fancy():
            self._drop_strips()
            return ""
        key = self._set_key()
        if key is None or key in self._failed:
            self._drop_strips()
            return ""
        w, h = key[0], key[1]
        if self.mode in OVERLAY_MODES:
            self._prepare_steps(key)
            return _blank(w, h)
        if self.mode == "blocks":
            fine = fine_blocks(self.app)
            if self._mosaics is None or self._mosaics[0] != (*key, fine):
                self._prepare_mosaics(key, fine)
                return _blank(w, h)
            frames = self._mosaics[1]
            return frames[min(self.level, len(frames) - 1)]
        ids = self._sets.get(key)
        if not ids:
            self._prepare(key)
            return _blank(w, h)
        return KittyImage(ids[min(self.level, len(ids) - 1)], w, h)

    def _drop_strips(self) -> None:
        super()._drop_strips()
        self._steps, self._steps_key = None, None

    # -- the pulse
    def pulse(self, strength: float = 1.0) -> None:
        """Brighten the light behind the eagle and let it fade."""
        self.pulses += 1
        if not self.fancy() or not self.display or not self.is_attached or not self.ready():
            return
        self._peak = min(1.0, max(strength, self._energy, self._peak if self._rising else 0.0))
        self._rising = True
        self._last = time.monotonic()
        if self._timer is None:
            fps = self.OVERLAY_FPS if self.mode in OVERLAY_MODES else self.FPS
            self._timer = self.set_interval(1 / fps, self._step)
        else:
            self._timer.resume()

    def _step(self) -> None:
        now = time.monotonic()
        dt, self._last = min(0.1, now - self._last), now
        if self._rising:
            self._energy = min(self._peak, self._energy + dt / self.ATTACK)
            if self._energy >= self._peak - 1e-6:
                self._rising = False
        else:
            self._energy = max(0.0, self._energy - dt / self.DECAY)
        e = self._energy
        level = round(e * e * (self._levels() - 1))     # like a flare: it swells fast, fades fast, then lingers
        if level != self.level:
            self.level = level
            if self.mode in OVERLAY_MODES:
                _draw_now(self)                         # over what is there: nothing to clear first
            else:
                self.refresh()
        if not self._rising and self._energy <= 0.0:
            self._peak = 0.0
            if self._timer is not None:
                self._timer.pause()


class Headpiece(SaintIcon):
    """The three-bar Orthodox cross between two ornamental rules, as at the head of a
    page of a service book: above the hymns and in the icon view. A picture where
    pictures can be shown (in colour blocks only with sextants), a line of text elsewhere."""

    DEFAULT_CSS = """
    Headpiece { width: 100%; height: 3; }
    """

    def __init__(self, *, id: str | None = None, classes: str | None = None) -> None:
        super().__init__(id=id, classes=classes, framed=True)
        self.glow: tuple[int, int, int] | None = None

    def on_mount(self) -> None:
        self.mode = getattr(self.app, "graphics_mode", "off")
        self._theme_glow()

    def _theme_glow(self) -> None:
        try:
            self.glow = art._rgb(self.app.current_theme.primary)
        except Exception:
            self.glow = None

    def picture_key(self) -> tuple:
        return ("cross", self.glow)

    def picture(self, wpx: int, hpx: int, bg):
        return art.cross_headpiece(wpx, hpx, bg, self.glow)

    def fancy(self) -> bool:
        if not art.available() or self.mode not in PICTURE_MODES:
            return False
        try:
            app = self.app
        except Exception:
            app = None
        return self.mode != "blocks" or fine_blocks(app)

    def render(self):
        if self.fancy():
            self._theme_glow()                  # follows the colour scheme
            return super().render()
        self._drop_strips()
        w, h = self.content_size.width, self.content_size.height
        try:
            theme = self.app.current_theme
            gold, accent = theme.primary, theme.accent or theme.primary
            ascii_only = self.app.ctx.cfg["glyphs"] == "ascii"
        except Exception:
            gold, accent, ascii_only = "yellow", "yellow", False
        cross, rule, dot = ("+", "-", "*") if ascii_only else ("☦", "─", "◆")
        side = max(0, min(14, (w - 5) // 2))
        t = Text(no_wrap=True, overflow="crop", justify="center")
        t.append("\n" * max(0, (h - 1) // 2))
        t.append(f"{dot}{rule * max(0, side - 1)} " if side else "", style=Style(color=gold))
        t.append(cross, style=Style(color=accent, bold=True))
        t.append(f" {rule * max(0, side - 1)}{dot}" if side else "", style=Style(color=gold))
        return t


def warm_frames(sizes: list[tuple[int, int]], bg: tuple[int, int, int]) -> None:
    """Paint the frames ahead of time (in a background thread) so the first icon shows at once."""
    if not art.available():
        return
    cw, ch = _cell_px()
    for w, h in sizes:
        try:
            art.warm(w * cw, h * ch, bg)
        except Exception:
            pass


class _Centered:
    """Centre a fixed-size renderable inside the widget's box."""

    def __init__(self, inner, cols: int, rows: int, width: int, height: int) -> None:
        self.inner, self.cols, self.rows, self.width, self.height = inner, cols, rows, width, height

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        left = max(0, (self.width - self.cols) // 2)
        top = max(0, (self.height - self.rows) // 2)
        right = max(0, self.width - self.cols - left)
        pad_l, pad_r = Segment(" " * left), Segment(" " * right)
        blank = Segment(" " * self.width)
        for _ in range(top):
            yield blank
            yield Segment.line()
        lines = list(Segment.split_lines(console.render(self.inner, options.update(width=self.cols, height=self.rows))))
        for i, line in enumerate(lines[: self.rows]):
            if left:
                yield pad_l
            yield from line
            if right:
                yield pad_r
            if i < self.rows - 1 or top + self.rows < self.height:
                yield Segment.line()
        for i in range(max(0, self.height - top - self.rows)):
            yield blank
            if i < self.height - top - self.rows - 1:
                yield Segment.line()
