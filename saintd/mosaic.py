"""Pictures made of coloured text cells, for terminals that show no true images.

Two kinds of cell are used:

* **sextants** (the "Symbols for Legacy Computing", U+1FB00 on): each cell is
  cut into two columns of three, and every one of its six parts takes one of
  the cell's two colours. Six parts a cell give a finer picture: the eagle's
  outline, the cross and the gilded frame keep their shape. Only for terminals
  that draw these characters themselves (Kitty, Ghostty, WezTerm, foot,
  Konsole, Alacritty, VTE terminals such as GNOME Terminal and Tilix, ...): from
  a font they may come out the wrong size.
* **half blocks** (▀): two parts a cell, one above the other, each in its own
  exact colour. Every terminal with Unicode draws them.

A cell's two colours are chosen so that its parts stray as little as possible
from the picture (the best of the 32 ways of sharing six parts between two
colours)."""

from __future__ import annotations

from rich.console import Console, ConsoleOptions, RenderResult
from rich.segment import Segment
from rich.style import Style

try:
    from PIL import Image
except Exception:                       # pragma: no cover - Pillow is a dependency
    Image = None

# the sextant for each way of filling a cell's six parts (bit 0 the top left, bit 1 the top
# right, bit 2 the middle left, ... bit 5 the bottom right)
_SEXTANT = {}
for _bits in range(1, 63):
    if _bits == 21:
        _SEXTANT[_bits] = "▌"      # left half
    elif _bits == 42:
        _SEXTANT[_bits] = "▐"      # right half
    else:
        _SEXTANT[_bits] = chr(0x1FB00 + _bits - 1 - (_bits > 21) - (_bits > 42))
_SEXTANT[63] = "█"
# the ways of sharing six parts between two colours: the parts of the first colour
# (the top left part always among them; the rest take the second colour)
_SPLITS = [(m, [i for i in range(6) if m >> i & 1], [i for i in range(6) if not m >> i & 1])
           for m in range(1, 63, 2)]

Cell = tuple[str, tuple[int, int, int], tuple[int, int, int]]        # character, foreground, background


def _flat(im, bg):
    if im.mode == "RGBA":
        base = Image.new("RGB", im.size, bg)
        base.paste(im, mask=im.split()[3])
        return base
    return im.convert("RGB") if im.mode != "RGB" else im


def half_blocks(im, cols: int, rows: int, bg=(0, 0, 0)) -> list[list[Cell]]:
    """The picture as upper half blocks: two parts a cell, each in its exact colour."""
    small = _flat(im, bg).resize((cols, rows * 2), Image.LANCZOS)
    px = small.load()
    return [[("▀", px[x, 2 * y], px[x, 2 * y + 1]) for x in range(cols)] for y in range(rows)]


def sextants(im, cols: int, rows: int, bg=(0, 0, 0)) -> list[list[Cell]]:
    """The picture as sextants: six parts a cell in the cell's two best colours."""
    small = _flat(im, bg).resize((cols * 2, rows * 3), Image.LANCZOS)
    raw = small.tobytes()
    data = list(zip(raw[0::3], raw[1::3], raw[2::3]))
    w = cols * 2
    out = []
    for y in range(rows):
        line = []
        base = y * 3 * w
        for x in range(cols):
            i = base + 2 * x
            p = (data[i], data[i + 1], data[i + w], data[i + w + 1], data[i + 2 * w], data[i + 2 * w + 1])
            line.append(_cell(p))
        out.append(line)
    return out


def _cell(p) -> Cell:
    """The best character and two colours for six parts of a cell."""
    tr = sum(c[0] for c in p)
    tg = sum(c[1] for c in p)
    tb = sum(c[2] for c in p)
    if max(max(c[k] for c in p) - min(c[k] for c in p) for k in range(3)) < 6:    # one colour: a plain cell
        c = (round(tr / 6), round(tg / 6), round(tb / 6))
        return (" ", c, c)
    best, best_score = None, -1.0
    for mask, one, _two in _SPLITS:
        n1 = len(one)
        r1 = g1 = b1 = 0
        for k in one:
            c = p[k]
            r1 += c[0]
            g1 += c[1]
            b1 += c[2]
        r2, g2, b2, n2 = tr - r1, tg - g1, tb - b1, 6 - n1
        # the split that leaves the least error is the one with the largest sum of |group sum|² / size
        score = (r1 * r1 + g1 * g1 + b1 * b1) / n1 + (r2 * r2 + g2 * g2 + b2 * b2) / n2
        if score > best_score:
            best_score, best = score, (mask, n1, r1, g1, b1, n2, r2, g2, b2)
    mask, n1, r1, g1, b1, n2, r2, g2, b2 = best
    fg = (round(r1 / n1), round(g1 / n1), round(b1 / n1))
    bgc = (round(r2 / n2), round(g2 / n2), round(b2 / n2))
    return (_SEXTANT[mask], fg, bgc)


def picture(im, cols: int, rows: int, bg=(0, 0, 0), fine: bool = True) -> list[list[Cell]]:
    """The picture in cols x rows cells: sextants when fine, half blocks otherwise."""
    if Image is None or im is None or cols <= 0 or rows <= 0:
        return []
    return sextants(im, cols, rows, bg) if fine else half_blocks(im, cols, rows, bg)


_styles: dict[tuple, Style] = {}


def _style(fg, bg) -> Style:
    key = (fg, bg)
    st = _styles.get(key)
    if st is None:
        if len(_styles) > 20000:
            _styles.clear()
        st = _styles[key] = Style(color=f"rgb({fg[0]},{fg[1]},{fg[2]})", bgcolor=f"rgb({bg[0]},{bg[1]},{bg[2]})")
    return st


class Mosaic:
    """Rich renderable: a grid of coloured cells (see `picture`)."""

    def __init__(self, cells: list[list[Cell]]) -> None:
        self.cells = cells
        self.rows = len(cells)
        self.cols = len(cells[0]) if cells else 0

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        for i, line in enumerate(self.cells):
            # neighbouring cells of the same colours go out as one segment
            run, run_style = "", None
            for ch, fg, bg in line:
                st = _style(fg, bg)
                if st is run_style:
                    run += ch
                    continue
                if run:
                    yield Segment(run, run_style)
                run, run_style = ch, st
            if run:
                yield Segment(run, run_style)
            if i < self.rows - 1:
                yield Segment.line()


__all__ = ["Mosaic", "half_blocks", "picture", "sextants"]
