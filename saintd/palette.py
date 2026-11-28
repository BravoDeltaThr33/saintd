"""For terminals with 256 colours and no 24-bit ones (Terminal.app before macOS 26,
GNU screen, older xterms): each colour of the schemes is shown as the one of the
256 that looks nearest to it.

Rich, which draws for Textual, rounds each of red, green and blue on its own to
the colour cube, so the dark browns, olives and plums of the earthy schemes come
out black or a bright primary. Here the nearest is chosen by eye instead (in
the Oklab colour space, made to follow how far apart colours look), from the
cube and the grey ramp alike. The first 16 colours are left out: every terminal
paints them its own way."""

from __future__ import annotations

from functools import lru_cache

_CUBE = (0, 95, 135, 175, 215, 255)


def xterm_rgb(n: int) -> tuple[int, int, int]:
    """The colour of entry n (16-255) of the 256-colour palette."""
    if n >= 232:
        v = 8 + 10 * (n - 232)
        return (v, v, v)
    n -= 16
    return (_CUBE[n // 36], _CUBE[n // 6 % 6], _CUBE[n % 6])


def _linear(c: int) -> float:
    c = c / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def oklab(r: int, g: int, b: int) -> tuple[float, float, float]:
    r, g, b = _linear(r), _linear(g), _linear(b)
    lng = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    med = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    sho = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * lng + 0.7936177850 * med - 0.0040720468 * sho,
            1.9779984951 * lng - 2.4285922050 * med + 0.4505937099 * sho,
            0.0259040371 * lng + 0.7827717662 * med - 0.8086757660 * sho)


_PALETTE = [(n, oklab(*xterm_rgb(n))) for n in range(16, 256)]


@lru_cache(maxsize=8192)
def nearest(r: int, g: int, b: int) -> int:
    """The entry of the 256-colour palette that looks nearest to (r, g, b)."""
    ll, aa, bb = oklab(r, g, b)
    return min(_PALETTE, key=lambda e: (e[1][0] - ll) ** 2 + (e[1][1] - aa) ** 2 + (e[1][2] - bb) ** 2)[0]


_installed = False
_split = False


def split_sgr() -> None:
    """From now on a cell's colours and its attributes (bold, italic, ...) go out in two
    sequences: colours first, then the attributes. mlterm takes in one sequence neither
    more than ten parameters (bold text with both its colours in 24 bits has eleven) nor
    an attribute before a colour given in the colon form, and shows such text in stray
    colours."""
    global _split
    if _split:
        return
    from textual import strip as textual_strip
    names = textual_strip.SGR_STYLES

    def render_ansi(cls, style, color_system) -> str:
        codes = []
        if style._color is not None:
            codes.extend(style._color.downgrade(color_system).get_ansi_codes())
        if style._bgcolor is not None:
            codes.extend(style._bgcolor.downgrade(color_system).get_ansi_codes(False))
        seqs = [";".join(codes)] if codes else []
        attributes = style._attributes & style._set_attributes
        if attributes:
            seqs.append(";".join(names[bit] for bit in range(attributes.bit_length()) if attributes & (1 << bit)))
        ansi = style._ansi = "m\x1b[".join(seqs)
        return ansi

    textual_strip.Strip.render_ansi = classmethod(render_ansi)
    _split = True


def install() -> None:
    """From now on, 24-bit colours drawn for a 256-colour terminal take the nearest by eye."""
    global _installed
    if _installed:
        return
    from rich.color import Color, ColorSystem, ColorType
    original = Color.downgrade

    def downgrade(self, system):
        if system == ColorSystem.EIGHT_BIT and self.type == ColorType.TRUECOLOR and self.triplet is not None:
            return Color(self.name, ColorType.EIGHT_BIT, number=nearest(*self.triplet))
        return original(self, system)

    Color.downgrade = lru_cache(maxsize=4096)(downgrade)
    _installed = True


__all__ = ["install", "nearest", "oklab", "split_sgr", "xterm_rgb"]
