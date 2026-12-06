"""The web window: w3m in a window of saintd's own, so a web page never takes you out
of saintd. Its pictures are drawn as saintd draws icons: true images in Kitty and
Ghostty (and saintd's own window), Sixel or iTerm2 images where the terminal has
those, colour blocks in Tilix and the like.

w3m runs on a pseudo-terminal (Linux and macOS). What it writes is kept in a grid of
cells (WebScreen, built on the grid of saintd's own window) that TermView draws in the
colours of saintd's theme; keys, pastes and the mouse go back to w3m as a terminal
sends them. For its pictures w3m uses mlterm's way of showing them (OSC 5379): the
picture's file, the cells it takes and the part of it that shows, which saintd draws
there itself."""

from __future__ import annotations

import asyncio
import codecs
import math
import os
import re
import shlex
import signal
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from rich.color import Color as RichColor
from rich.segment import Segment
from rich.cells import get_character_cell_size
from rich.style import Style
from textual import events
from textual.geometry import Region
from textual.message import Message
from textual.strip import Strip
from textual.widget import Widget

from . import browse, graphics, mosaic, system, term
from .window import vt

UNIX = os.name == "posix"

# DEC special graphics (ESC ( 0): the line-drawing characters
_DEC = str.maketrans({"`": "◆", "a": "▒", "f": "°", "g": "±", "j": "┘", "k": "┐", "l": "┌", "m": "└", "n": "┼",
                      "o": "⎺", "p": "⎻", "q": "─", "r": "⎼", "s": "⎽", "t": "├", "u": "┤", "v": "┴", "w": "┬",
                      "x": "│", "y": "≤", "z": "≥", "{": "π", "|": "≠", "}": "£", "~": "·"})
# w3m's pictures (OSC 5379): show_picture <file> [<cols>x<rows>] <cols>x<rows>+<col>+<row>
_SHOW = re.compile(r"show_picture (.+?) (?:(\d+)x(\d+))? (\d+)x(\d+)\+(\d+)\+(\d+)\s*\Z")


def available() -> tuple[bool, str]:
    """Can web pages open in the web window here? (True, "") or (False, why not, for a notice)."""
    if not UNIX or system.PROGRAM or not sys.executable:
        return False, " (w3m runs inside saintd on Linux and macOS)"
    if not browse.w3m():
        return False, " (w3m is not installed)"
    return True, ""


_KNOWN: dict[tuple[str, float], frozenset[str] | None] = {}


def w3m_settings() -> frozenset[str] | None:
    """The settings (-o name=value) the installed w3m knows, or None when it cannot say. Which
    it knows depends on how it was built (Homebrew's has none for pictures), and w3m stops at
    the first it does not know."""
    path = browse.w3m()
    if not path:
        return None
    try:
        key = (path, os.stat(path).st_mtime)
    except OSError:
        return None
    if key not in _KNOWN:
        try:
            out = subprocess.run([path, "-show-option"], capture_output=True, text=True, errors="replace",
                                 timeout=10, stdin=subprocess.DEVNULL).stdout
            _KNOWN[key] = frozenset(re.findall(r"^\s*-o (\w+)=", out, re.M)) or None
        except (OSError, subprocess.SubprocessError, ValueError):
            _KNOWN[key] = None
    return _KNOWN[key]


def w3m_pictures() -> bool:
    """Can the installed w3m show pictures? (Homebrew's is built without them.)"""
    known = w3m_settings()
    return known is None or "inline_img_protocol" in known


@dataclass
class Picture:
    """A picture w3m shows: its file, its place and size on the screen (the part showing), the
    cells the whole picture takes (None: its own size), the part showing (from its top left,
    in cells), and the pixels of a cell w3m was told."""
    path: str
    x: int
    y: int
    cols: int
    rows: int
    whole: tuple[int, int] | None
    part: tuple[int, int]
    cell: tuple[int, int]

    def key(self) -> tuple:
        return (self.path, self.x, self.y, self.cols, self.rows, self.whole, self.part)


class WebScreen(vt.Screen):
    """The grid of cells w3m writes to: the terminal saintd's window keeps, plus what a
    full-screen program needs (line wrap, scrolling regions, inserting and deleting
    lines and characters, the alternate screen, cursor and mouse modes, line drawing)
    and w3m's pictures. Colours 0-15 are kept as numbers, so that they can be drawn in
    the theme's colours."""

    def __init__(self, cols: int, rows: int, cell: tuple[int, int] = (10, 20)) -> None:
        super().__init__(cols, rows)
        self.cursor_visible = True
        self.cell = cell                    # the pixels of a cell w3m is told
        self.top, self.bottom = 0, self.rows - 1
        self.wrap_next = False
        self.autowrap = True
        self.insert = False
        self.app_cursor = False             # DECCKM: arrows as ESC O A
        self.mouse = 0                      # 1000, 1002 or 1003 when w3m wants the mouse
        self.mouse_sgr = False
        self.bracketed_paste = False
        self.g = ["B", "B"]                 # character sets G0, G1
        self.shifted = False                # SO: G1 in use
        self.saved: tuple | None = None
        self.main: tuple | None = None      # the main screen, while the alternate one shows
        self.pictures: dict[int, Picture] = {}
        self.pictures_changed = False
        self.replies: list[str] = []        # answers to the program's questions
        self.title = ""
        self._picture_ids = 0

    # ------------------------------------------------------------ size
    def resize(self, cols: int, rows: int) -> None:
        with self.lock:
            if (max(1, cols), max(1, rows)) == (self.cols, self.rows):
                return
            super().resize(cols, rows)
            self.top, self.bottom = 0, self.rows - 1
            self.wrap_next = False
            self.main = None
            self._drop_pictures()

    # ------------------------------------------------------------ pictures
    def _drop_pictures(self, keep=lambda p: False) -> None:
        gone = [i for i, p in self.pictures.items() if not keep(p)]
        for i in gone:
            del self.pictures[i]
        if gone:
            self.pictures_changed = True

    def _hit(self, y: int, a: int, b: int) -> None:
        """Cells a..b-1 of row y were written over: a picture on them is gone (as on mlterm)."""
        if self.pictures:
            self._drop_pictures(lambda p: not (p.y <= y < p.y + p.rows and p.x < b and a < p.x + p.cols))

    def _written(self, y: int, a: int, b: int, lone: bool) -> None:
        """Text was written on cells a..b-1 of row y. A lone character leaves a picture under
        it alone: w3m draws its cursor there (the letter of the page under it) after showing
        the picture, which would otherwise take the whole picture away. Its pictures go when
        it writes the page over them, erases them or starts a new screen."""
        if self.pictures and not lone:
            self._hit(y, a, b)

    def _picture(self, spec: str) -> None:
        m = _SHOW.match(spec)
        if m is None:
            return
        path = m.group(1)
        whole = (int(m.group(2)), int(m.group(3))) if m.group(2) else None
        cols, rows, sx, sy = (int(v) for v in m.group(4, 5, 6, 7))
        x, y = self.x, self.y
        cols, rows = min(cols, self.cols - x), min(rows, self.rows - y)
        if cols < 1 or rows < 1:
            return
        self._drop_pictures(lambda p: not (p.y < y + rows and y < p.y + p.rows and p.x < x + cols and x < p.x + p.cols))
        self._picture_ids += 1
        self.pictures[self._picture_ids] = Picture(path, x, y, cols, rows, whole, (sx, sy), self.cell)
        self.pictures_changed = True

    # ------------------------------------------------------------ text
    def _print(self, s: str) -> None:
        if self.g[1 if self.shifted else 0] == "0":
            s = s.translate(_DEC)
        if vt.PLACEHOLDER in s:
            s = s.replace(vt.PLACEHOLDER, " ")     # never a picture of saintd's own
        lone = len(s) == 1
        if s.isascii() and not self.insert:
            while s:
                if self.wrap_next:
                    self._wrap()
                x = self.x
                part, s = s[:self.cols - x], s[self.cols - x:]
                super()._print(part)            # the base class writes it and moves the cursor on
                self._written(self.y, x, x + len(part), lone)
                if self.x >= self.cols:
                    self.x = self.cols - 1
                    if self.autowrap:
                        self.wrap_next = True
                    elif s:
                        s = s[-1:]              # no wrap: the last column takes the last character
                        self.x = self.cols - 1
                        super()._print(s)
                        self.x = self.cols - 1
                        s = ""
            return
        for ch in s:
            w = get_character_cell_size(ch)
            if w == 0:                          # a combining mark joins the character before it
                if self.wrap_next:
                    self.x = self.cols          # that character is in the last column
                    super()._print(ch)
                    self.x = self.cols - 1
                else:
                    super()._print(ch)
                continue
            if self.wrap_next:
                self._wrap()
            if self.x + w > self.cols:
                if self.autowrap:
                    self._wrap()
                else:
                    self.x = max(0, self.cols - w)
            if self.insert:
                self._insert_blanks(w)
            x = self.x
            super()._print(ch)
            self._written(self.y, x, x + w, lone)
            if self.x >= self.cols:
                self.x = self.cols - 1
                self.wrap_next = self.autowrap

    def _wrap(self) -> None:
        self.wrap_next = False
        self.x = 0
        self._index()

    def _blank(self, y: int, a: int, b: int) -> None:
        super()._blank(y, a, b)
        self._hit(y, a, b)

    # ------------------------------------------------------------ scrolling
    def _index(self) -> None:
        if self.y == self.bottom:
            self._scroll(self.top, self.bottom, 1)
        elif self.y < self.rows - 1:
            self.y += 1

    def _reverse_index(self) -> None:
        if self.y == self.top:
            self._scroll(self.top, self.bottom, -1)
        elif self.y > 0:
            self.y -= 1

    def _scroll(self, top: int, bottom: int, n: int) -> None:
        """Move rows top..bottom up by n (down when n < 0); the rows that come in are blank."""
        if top > bottom or n == 0:
            return
        size = bottom - top + 1
        k = min(abs(n), size)
        st = (None, self.pen[1], 0)
        st = self._styles.setdefault(st, st)
        blank_t = [[" "] * self.cols for _ in range(k)]
        blank_s = [[st] * self.cols for _ in range(k)]
        if n > 0:
            self.text[top:bottom + 1] = self.text[top + k:bottom + 1] + blank_t
            self.style[top:bottom + 1] = self.style[top + k:bottom + 1] + blank_s
        else:
            self.text[top:bottom + 1] = blank_t + self.text[top:bottom + 1 - k]
            self.style[top:bottom + 1] = blank_s + self.style[top:bottom + 1 - k]
        self.dirty.update(range(top, bottom + 1))
        if self.pictures:                       # pictures move with the text, or go
            moved = False
            for i, p in list(self.pictures.items()):
                if p.y + p.rows <= top or p.y > bottom:
                    continue
                ny = p.y - (k if n > 0 else -k)
                del self.pictures[i]
                moved = True
                if p.y >= top and p.y + p.rows - 1 <= bottom and top <= ny and ny + p.rows - 1 <= bottom:
                    p.y = ny
                    self.pictures[i] = p
            self.pictures_changed |= moved

    def _insert_blanks(self, n: int) -> None:
        y, x = self.y, self.x
        n = max(0, min(n, self.cols - x))
        if not n:
            return
        row_t, row_s = self.text[y], self.style[y]
        st = (None, self.pen[1], 0)
        st = self._styles.setdefault(st, st)
        row_t[x:] = ([" "] * n + row_t[x:])[:self.cols - x]
        row_s[x:] = ([st] * n + row_s[x:])[:self.cols - x]
        if row_t[-1] and get_character_cell_size(row_t[-1][0]) == 2:
            row_t[-1] = " "                     # its right half was pushed off the line
        self.dirty.add(y)
        self._hit(y, x, self.cols)

    def _delete_chars(self, n: int) -> None:
        y, x = self.y, self.x
        n = max(0, min(n, self.cols - x))
        if not n:
            return
        row_t, row_s = self.text[y], self.style[y]
        st = (None, self.pen[1], 0)
        st = self._styles.setdefault(st, st)
        row_t[x:] = row_t[x + n:] + [" "] * n
        row_s[x:] = row_s[x + n:] + [st] * n
        if row_t[x] == "":
            row_t[x] = " "
        self.dirty.add(y)
        self._hit(y, x, self.cols)

    # ------------------------------------------------------------ controls and escapes
    def _control(self, c: str) -> None:
        if c in "\n\x0b\x0c":
            self.wrap_next = False
            self._index()
        elif c == "\r":
            self.wrap_next = False
            self.x = 0
        elif c == "\b":
            self.wrap_next = False
            self.x = max(0, self.x - 1)
        elif c == "\t":
            self.wrap_next = False
            self.x = min(self.cols - 1, (self.x // 8 + 1) * 8)
        elif c == "\x0e":
            self.shifted = True
        elif c == "\x0f":
            self.shifted = False
        elif c == "\x07":
            self.events.append(("bell",))

    def _escape(self, data: str, i: int) -> int:
        if i + 1 >= len(data):
            return -1
        kind = data[i + 1]
        if kind in "()":
            if i + 2 >= len(data):
                return -1
            self.g[0 if kind == "(" else 1] = data[i + 2]
            return i + 3
        if kind in "78DEM=>c":
            self.wrap_next = False
            if kind == "7":
                self._save()
            elif kind == "8":
                self._restore()
            elif kind == "D":
                self._index()
            elif kind == "E":
                self.x = 0
                self._index()
            elif kind == "M":
                self._reverse_index()
            elif kind == "c":
                self._reset()
            return i + 2
        return super()._escape(data, i)

    def _save(self) -> None:
        self.saved = (self.x, self.y, self.pen, list(self.g), self.shifted)

    def _restore(self) -> None:
        if self.saved is None:
            self.x = self.y = 0
            return
        x, y, self.pen, g, self.shifted = self.saved
        self.g = list(g)
        self.x, self.y = min(x, self.cols - 1), min(y, self.rows - 1)

    def _reset(self) -> None:
        self.pen = vt.DEFAULT
        self.top, self.bottom = 0, self.rows - 1
        self.g, self.shifted, self.insert, self.autowrap = ["B", "B"], False, False, True
        self.app_cursor, self.mouse, self.mouse_sgr, self.bracketed_paste = False, 0, False, False
        self._erase_rows(0, self.rows)
        self.x = self.y = 0

    def _alternate(self, on: bool) -> None:
        if on and self.main is None:
            self.main = ([r[:] for r in self.text], [r[:] for r in self.style], self.x, self.y, self.pen)
            self._erase_rows(0, self.rows)
        elif not on and self.main is not None:
            text, style, x, y, pen = self.main
            self.main = None
            if len(text) == self.rows and len(text[0]) == self.cols:
                self.text, self.style = text, style
                self.dirty = set(range(self.rows))
                self.x, self.y, self.pen = x, y, pen
            self._drop_pictures()

    def _modes(self, params: str, on: bool) -> None:
        for p in params[1:].split(";"):
            if p == "1":
                self.app_cursor = on
            elif p == "7":
                self.autowrap = on
                self.wrap_next = self.wrap_next and on
            elif p == "25":
                self.cursor_visible = on
            elif p in ("1000", "1002", "1003"):
                self.mouse = int(p) if on else 0
            elif p == "1006":
                self.mouse_sgr = on
            elif p == "2004":
                self.bracketed_paste = on
            elif p in ("1049", "1047", "47"):
                if p == "1049":
                    self._save() if on else self._restore()
                self._alternate(on)
            elif p == "2026":
                self.synchronized = on

    def _csi(self, params: str, inter: str, final: str) -> None:
        if final != "m":
            self.wrap_next = False
        if inter:
            return
        if params and params[0] == "?":
            if final in "hl":
                self._modes(params, final == "h")
            return
        if params and params[0] in "<=>":
            if params[0] == ">" and final == "c":
                self.replies.append("\x1b[>0;0;0c")
            return
        if final == "m":
            self._sgr(params)
            return
        args = [int(p) if p.isdigit() else 0 for p in params.split(";")] if params else []

        def arg(i: int, default: int = 1) -> int:
            return args[i] if len(args) > i and args[i] else default

        if final == "r":
            top, bottom = arg(0) - 1, min(self.rows, arg(1, self.rows)) - 1
            if top < bottom:
                self.top, self.bottom = top, bottom
                self.x = self.y = 0
        elif final == "L":
            if self.top <= self.y <= self.bottom:
                self._scroll(self.y, self.bottom, -arg(0))
        elif final == "M":
            if self.top <= self.y <= self.bottom:
                self._scroll(self.y, self.bottom, arg(0))
        elif final == "@":
            self._insert_blanks(arg(0))
        elif final == "P":
            self._delete_chars(arg(0))
        elif final == "S":
            self._scroll(self.top, self.bottom, arg(0))
        elif final == "T":
            self._scroll(self.top, self.bottom, -arg(0))
        elif final == "s" and not params:
            self._save()
        elif final == "u" and not params:
            self._restore()
        elif final in "hl":
            if 4 in args:
                self.insert = final == "h"
        elif final == "n":
            if arg(0, 0) == 6:
                self.replies.append(f"\x1b[{self.y + 1};{self.x + 1}R")
            elif arg(0, 0) == 5:
                self.replies.append("\x1b[0n")
        elif final == "c":
            if arg(0, 0) == 0:
                self.replies.append("\x1b[?1;2c")
        elif final == "t":
            cw, ch = self.cell
            op = arg(0, 0)
            if op == 14:
                self.replies.append(f"\x1b[4;{self.rows * ch};{self.cols * cw}t")
            elif op == 16:
                self.replies.append(f"\x1b[6;{ch};{cw}t")
            elif op == 18:
                self.replies.append(f"\x1b[8;{self.rows};{self.cols}t")
        else:
            super()._csi(params, inter, final)  # cursor moves, erasing (J K X)

    @staticmethod
    def _sgr_apply(params: str, pen: tuple) -> tuple:
        """As a terminal does, with colours 0-15 kept as their numbers."""
        fg, bg, flags = pen
        parts = params.split(";") if params else ["0"]
        i = 0
        while i < len(parts):
            p = parts[i]
            if ":" in p:                            # 38:2::r:g:b, 4:3 and the like
                fg, bg, flags = vt.Screen._sgr_apply(p, (fg, bg, flags))
                i += 1
                continue
            code = int(p) if p.isdigit() else 0
            if code in (38, 48):
                color = None
                if i + 2 < len(parts) and parts[i + 1] == "5":
                    n = int(parts[i + 2]) if parts[i + 2].isdigit() else 0
                    color = n if n < 16 else vt.PALETTE[n & 255]
                    i += 2
                elif i + 4 < len(parts) and parts[i + 1] == "2":
                    color = vt._color_from(parts[i + 1:i + 5])
                    i += 4
                else:
                    i = len(parts)
                if code == 38:
                    fg = color
                else:
                    bg = color
            elif 30 <= code <= 37:
                fg = code - 30
            elif 40 <= code <= 47:
                bg = code - 40
            elif 90 <= code <= 97:
                fg = code - 82
            elif 100 <= code <= 107:
                bg = code - 92
            else:
                fg, bg, flags = vt.Screen._sgr_apply(p, (fg, bg, flags))
            i += 1
        return fg, bg, flags

    def _osc(self, body: str) -> None:
        code, _, rest = body.partition(";")
        if code == "5379":
            self._picture(rest)
        elif code in ("0", "2"):
            self.title = rest

    def take_replies(self) -> str:
        out, self.replies = "".join(self.replies), []
        return out


# ---------------------------------------------------------------- the pseudo-terminal

# Run in the new session saintd starts for w3m: the pseudo-terminal becomes its terminal,
# then w3m takes the helper's place.
_HELPER = ("import os, sys, fcntl, termios\n"
           "try:\n"
           "    fcntl.ioctl(0, termios.TIOCSCTTY, 0)\n"
           "except OSError:\n"
           "    pass\n"
           "os.execvp(sys.argv[1], sys.argv[1:])\n")

# what tells a program which terminal it runs in: w3m runs in this one, not the one around saintd
_TERMINAL_VARS = ("COLUMNS", "LINES", "TMUX", "TMUX_PANE", "STY", "KITTY_WINDOW_ID", "KITTY_PID",
                  "KITTY_INSTALLATION_DIR", "KITTY_PUBLIC_KEY", "TERM_PROGRAM", "TERM_PROGRAM_VERSION",
                  "COLORTERM", "WINDOWID", "VTE_VERSION", "GHOSTTY_RESOURCES_DIR", "GHOSTTY_BIN_DIR",
                  "WEZTERM_PANE", "WEZTERM_EXECUTABLE", "KONSOLE_VERSION", "KONSOLE_DBUS_SESSION",
                  "ITERM_SESSION_ID", "LC_TERMINAL", "LC_TERMINAL_VERSION", "TERMINAL_EMULATOR",
                  "WT_SESSION", "ALACRITTY_WINDOW_ID", "TILIX_ID", "TERMINATOR_UUID")


def _utf8_locale(env: dict) -> None:
    """w3m reads and writes UTF-8 when the locale says so."""
    current = env.get("LC_ALL") or env.get("LC_CTYPE") or env.get("LANG") or ""
    if re.search(r"utf-?8", current, re.I):
        return
    env.pop("LC_ALL", None)
    env["LC_CTYPE"] = "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8"


class Pty:
    """A program on a pseudo-terminal, read in the interface's own event loop."""

    def __init__(self, on_output, on_exit) -> None:
        self.on_output, self.on_exit = on_output, on_exit
        self.fd: int | None = None
        self.proc: subprocess.Popen | None = None
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._loop: asyncio.AbstractEventLoop | None = None
        self._out = b""

    def start(self, argv: list[str], cols: int, rows: int, cell: tuple[int, int], env: dict,
              cwd: str | None = None) -> None:
        master, slave = os.openpty()
        try:
            self._winsize(master, cols, rows, cell)
            self.proc = subprocess.Popen([sys.executable, "-I", "-S", "-c", _HELPER, *argv], stdin=slave,
                                         stdout=slave, stderr=slave, env=env, cwd=cwd, close_fds=True,
                                         start_new_session=True)
        except Exception:
            os.close(master)
            raise
        finally:
            os.close(slave)
        os.set_blocking(master, False)
        self.fd = master
        self._loop = asyncio.get_running_loop()
        self._loop.add_reader(master, self._readable)

    @staticmethod
    def _winsize(fd: int, cols: int, rows: int, cell: tuple[int, int]) -> None:
        import fcntl
        import termios
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", max(1, rows), max(1, cols),
                                                         min(65535, cols * cell[0]), min(65535, rows * cell[1])))

    def resize(self, cols: int, rows: int, cell: tuple[int, int]) -> None:
        if self.fd is not None:
            try:
                self._winsize(self.fd, cols, rows, cell)        # the terminal tells w3m (SIGWINCH)
            except OSError:
                pass

    def _readable(self) -> None:
        if self.fd is None:
            return
        try:
            data = os.read(self.fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self._ended()
            return
        text = self._decoder.decode(data)
        if text:
            self.on_output(text)

    def write(self, data: str) -> None:
        if self.fd is None or not data:
            return
        self._out += data.encode("utf-8", "replace")
        self._flush()

    def _flush(self) -> None:
        if self.fd is None:
            return
        try:
            while self._out:
                n = os.write(self.fd, self._out)
                self._out = self._out[n:]
        except BlockingIOError:
            pass
        except OSError:
            self._out = b""
        try:
            if self._out:
                self._loop.add_writer(self.fd, self._flush)
            else:
                self._loop.remove_writer(self.fd)
        except Exception:
            pass

    def _ended(self) -> None:
        self._close_fd()
        try:
            self.on_exit()
        except Exception:
            pass

    def _close_fd(self) -> None:
        fd, self.fd = self.fd, None
        if fd is None:
            return
        try:
            self._loop.remove_reader(fd)
            self._loop.remove_writer(fd)
        except Exception:
            pass
        try:
            os.close(fd)                        # w3m's terminal is gone: it gets a hang-up and ends
        except OSError:
            pass

    def close(self) -> None:
        """End the program: its terminal closes (a hang-up), and it is killed if it stays."""
        self._close_fd()
        proc = self.proc
        if proc is None or proc.poll() is not None:
            return

        def reap() -> None:
            try:
                proc.wait(timeout=2)
                return
            except Exception:
                pass
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                pass
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
        threading.Thread(target=reap, name="saintd-w3m-end", daemon=True).start()


# ---------------------------------------------------------------- keys

_ARROWS = {"up": "A", "down": "B", "right": "C", "left": "D", "home": "H", "end": "F"}
_TILDE = {"insert": 2, "delete": 3, "pageup": 5, "pagedown": 6, "f5": 15, "f6": 17, "f7": 18, "f8": 19,
          "f9": 20, "f10": 21, "f11": 23, "f12": 24}
_SS3_F = {"f1": "P", "f2": "Q", "f3": "R", "f4": "S"}
_CTRL_SIGNS = {"space": "\x00", "@": "\x00", "left_square_bracket": "\x1b", "backslash": "\x1c",
               "right_square_bracket": "\x1d", "circumflex_accent": "\x1e", "underscore": "\x1f",
               "minus": "\x1f", "question_mark": "\x7f"}
_PLAIN = {"enter": "\r", "tab": "\t", "shift+tab": "\x1b[Z", "backspace": "\x7f", "ctrl+h": "\x08",
          "escape": "\x1b", "space": " "}


def key_to_terminal(key: str, character: str | None, app_cursor: bool = False) -> str | None:
    """What a terminal sends for a key (xterm's way), or None for a key it doesn't send."""
    if key in _PLAIN:
        return _PLAIN[key]
    parts = key.split("+")
    base, mods = parts[-1], set(parts[:-1])
    bits = (1 if "shift" in mods else 0) + (2 if "alt" in mods or "meta" in mods else 0) + \
           (4 if "ctrl" in mods else 0)
    if base in _ARROWS:
        if bits:
            return f"\x1b[1;{bits + 1}{_ARROWS[base]}"
        return ("\x1bO" if app_cursor else "\x1b[") + _ARROWS[base]
    if base in _TILDE:
        return f"\x1b[{_TILDE[base]};{bits + 1}~" if bits else f"\x1b[{_TILDE[base]}~"
    if base in _SS3_F:
        return f"\x1b[1;{bits + 1}{_SS3_F[base]}" if bits else f"\x1bO{_SS3_F[base]}"
    esc = "\x1b" if "alt" in mods or "meta" in mods else ""
    if "ctrl" in mods:
        if len(base) == 1 and base.isalpha():
            return esc + chr(ord(base.lower()) & 0x1F)
        if base in _CTRL_SIGNS:
            return esc + _CTRL_SIGNS[base]
        return None
    if base in _PLAIN and esc:
        return esc + _PLAIN[base]
    if character and (character.isprintable() or character in "\r\t\x7f\x08\x1b"):
        return esc + character
    return None


# ---------------------------------------------------------------- pictures

_web_kitty: list[tuple] = []            # the Kitty pictures sent for web pages (forgotten with the window)


class WebPicture(graphics.SaintIcon):
    """A picture of a web page: the part of it w3m shows, where w3m shows it. In Kitty and
    Ghostty the whole picture is sent to the terminal once and its cells show the part on
    the screen (so it scrolls like text); colour blocks are made once for the whole
    picture and cut the same way; Sixel and iTerm2 images get the part itself."""

    DEFAULT_CSS = """
    WebPicture { position: absolute; }
    """

    def __init__(self, pic: Picture, mode: str) -> None:
        super().__init__(framed=False)
        self.pic = pic
        self.mode = mode
        self.path = Path(pic.path)
        self.styles.offset = (pic.x, pic.y)
        self.styles.width = pic.cols
        self.styles.height = pic.rows

    def _whole_cells(self, im) -> tuple[int, int]:
        """The cells the whole picture takes on the page, as w3m lays it out."""
        if self.pic.whole:
            return self.pic.whole
        cw, ch = self.pic.cell
        return max(1, math.ceil(im.width / cw)), max(1, math.ceil(im.height / ch))

    def _stamp(self) -> tuple:
        try:
            return (str(self.path), self.path.stat().st_mtime)
        except OSError:
            return (str(self.path), 0)

    def _part(self, w: int, h: int, bg, cell: tuple[int, int]):
        """The part of the picture on the screen, w x h cells of `cell` pixels (or None)."""
        im = graphics.load(self.path)
        if im is None:
            return None
        dw, dh = self._whole_cells(im)
        sx, sy = self.pic.part
        box = (sx / dw * im.width, sy / dh * im.height, min(dw, sx + w) / dw * im.width,
               min(dh, sy + h) / dh * im.height)
        piece = im.crop(tuple(round(v) for v in box))
        return graphics._flatten(piece, bg).resize((w * cell[0], h * cell[1]), graphics.PILImage.LANCZOS)

    def render(self):
        w, h = min(self.content_size.width, graphics.MAX_CELLS), min(self.content_size.height, graphics.MAX_CELLS)
        if w < 1 or h < 1 or self.mode not in graphics.PICTURE_MODES:
            self._drop_strips()
            return graphics._blank(w, h)
        bg = self._bg()
        sx, sy = self.pic.part
        stamp = self._stamp()
        if self.mode == "kitty":
            cell = graphics._cell_px()
            key = ("web", *stamp, self.pic.whole, self.pic.cell, cell, bg)
            ready = self._ready.get(key)
            if ready is None:
                def whole():
                    im = graphics.load(self.path)
                    if im is None:
                        return False
                    dw, dh = self._whole_cells(im)
                    if dw > graphics.MAX_CELLS or dh > graphics.MAX_CELLS:
                        return ("part", self._part(w, h, bg, cell), (w, h))     # too big for placeholder cells
                    pic = graphics._flatten(im, bg).resize((dw * cell[0], dh * cell[1]), graphics.PILImage.LANCZOS)
                    return ("whole", pic, (dw, dh))
                self._later(key, whole, lambda r: self._keep(key, r))
                return graphics._blank(w, h)
            if ready is False or ready[1] is None:
                return graphics._blank(w, h)
            kind, pic, (dw, dh) = ready
            sent = key + (kind, dw, dh, self.pic.part if kind == "part" else None)
            image_id = graphics._sent.get(sent)
            if image_id is None:
                image_id = graphics.kitty_send(self._write, sent, pic, dw, dh, term.current().cell_px, bg)
                _web_kitty.append(sent)
            if kind == "part":
                return graphics.KittyImage(image_id, dw, dh)
            cols, rows = min(w, dw - sx), min(h, dh - sy)
            if cols < 1 or rows < 1:
                return graphics._blank(w, h)
            return _Placed(graphics.KittyImage(image_id, cols, rows, col0=sx, row0=sy), cols, rows, w, h)
        if self.mode == "blocks":
            fine = graphics.fine_blocks(self.app)
            key = ("webmosaic", *stamp, self.pic.whole, self.pic.cell, bg, fine)
            cells = self._ready.get(key)
            if cells is None:
                def blocks():
                    im = graphics.load(self.path)
                    if im is None:
                        return False
                    dw, dh = self._whole_cells(im)
                    return mosaic.picture(im, min(dw, 400), min(dh, 400), bg, fine)
                self._later(key, blocks, lambda c: self._keep(key, c))
                return graphics._blank(w, h)
            part = [row[sx:sx + w] for row in cells[sy:sy + h]] if cells else []
            if not part or not part[0]:
                return graphics._blank(w, h)
            return _Placed(mosaic.Mosaic(part), len(part[0]), len(part), w, h)
        # Sixel and iTerm2: the part on the screen, cut out and drawn over the text
        cell = graphics._cell_px()
        key = ("webpart", *stamp, self.pic.whole, self.pic.part, self.pic.cell, w, h, bg, cell, self.mode)
        self._want_strips(key, w, h, bg, lambda: self._part(w, h, bg, cell))
        return graphics._blank(w, h)

    def _keep(self, key: tuple, value) -> None:
        if value is not None:
            self._ready.clear()                 # one picture a widget (False: it could not be read)
            self._ready[key] = value
            self.refresh()


class _Placed:
    """A part of a picture at the top left of its box (a picture at the edge of the screen
    can be smaller than the box w3m gave it)."""

    def __init__(self, inner, cols: int, rows: int, width: int, height: int) -> None:
        self.inner, self.cols, self.rows, self.width, self.height = inner, cols, rows, width, height

    def __rich_console__(self, console, options):
        lines = list(Segment.split_lines(console.render(self.inner, options.update(width=self.cols,
                                                                                   height=self.rows))))
        pad = Segment(" " * (self.width - self.cols)) if self.width > self.cols else None
        blank = Segment(" " * self.width)
        for i in range(self.height):
            if i < len(lines) and i < self.rows:
                yield from lines[i]
                if pad:
                    yield pad
            else:
                yield blank
            if i < self.height - 1:
                yield Segment.line()


def forget_pictures(write) -> None:
    """The web window closed: the terminal can let go of the pictures it was sent."""
    keys = list(_web_kitty)
    _web_kitty.clear()
    graphics.kitty_forget(write, keys)


# ---------------------------------------------------------------- the view

class TermView(Widget, can_focus=True):
    """w3m's screen, drawn in the theme's colours, with its pictures; keys, pastes and the
    mouse go to w3m. Esc is the window's (it closes it), or cancels w3m's question on the
    last line."""

    DEFAULT_CSS = """
    TermView { width: 1fr; height: 1fr; background: $surface; }
    """

    class Exited(Message):
        """w3m has ended (q, or it could not start)."""

        def __init__(self, error: str = "") -> None:
            super().__init__()
            self.error = error

    class CloseAsked(Message):
        """Esc: the window should close."""

    def __init__(self, argv_for, *, id: str | None = None) -> None:
        super().__init__(id=id)
        self.argv_for = argv_for            # (cols, rows, cell) -> (argv, env, cwd)
        self.term = WebScreen(1, 1)
        self.pty: Pty | None = None
        self.ended = False
        self.last_key = 0.0
        self._pics: dict[tuple, WebPicture] = {}
        self._strips: dict[int, Strip] = {}
        self._styles: dict[tuple, Style] = {}
        self._palette: list | None = None
        self._cursor_row = -1
        self._sync_due = False
        self._down: tuple[int, int] | None = None     # where the left button went down
        self._menu = False                  # a right click opened w3m's menu

    # -- life
    def on_mount(self) -> None:
        self.call_after_refresh(self._start)
        self.watch(self.app, "theme", lambda *_: self._theme_changed(), init=False)

    def _cell(self) -> tuple[int, int]:
        return graphics._cell_px()

    def _start(self) -> None:
        if self.pty is not None or self.ended:
            return
        cols, rows = self.size.width, self.size.height
        if cols < 2 or rows < 2:
            self.call_after_refresh(self._start)
            return
        cell = self._cell()
        self.term = WebScreen(cols, rows, cell)
        self.pty = Pty(self._output, self._exited)
        try:
            argv, env, cwd = self.argv_for(cols, rows, cell)
            self.pty.start(argv, cols, rows, cell, env, cwd)
        except Exception as e:
            self.pty = None
            self.ended = True
            self.post_message(self.Exited(str(getattr(e, "strerror", "") or e)))

    def stop(self) -> None:
        pty, self.pty = self.pty, None
        if pty is not None:
            pty.close()

    def on_unmount(self) -> None:
        self.stop()

    def _exited(self) -> None:
        if not self.ended:
            self.ended = True
            self.post_message(self.Exited())

    def on_resize(self, event: events.Resize) -> None:
        if self.pty is None:
            return
        cols, rows = event.size.width, event.size.height
        if cols >= 2 and rows >= 2 and (cols, rows) != (self.term.cols, self.term.rows):
            cell = self._cell()
            self.term.cell = cell
            self.term.resize(cols, rows)
            self.pty.resize(cols, rows, cell)
            self._strips.clear()
            self._sync_pictures()
            self.refresh()

    # -- output
    def _output(self, text: str) -> None:
        term_ = self.term
        term_.feed(text)
        replies = term_.take_replies()
        if replies and self.pty is not None:
            self.pty.write(replies)
        term_.events.clear()
        width = self.size.width
        rows = set(term_.dirty)
        term_.dirty.clear()
        if term_.y != self._cursor_row:
            rows.update((term_.y, self._cursor_row))
        for y in rows:
            self._strips.pop(y, None)
            if 0 <= y < self.size.height:
                self.refresh(Region(0, y, width, 1))
        if term_.pictures_changed and not self._sync_due:
            self._sync_due = True
            self.set_timer(0.03, self._sync_pictures)

    def _sync_pictures(self) -> None:
        """Show the pictures w3m shows now: new ones placed, those gone taken away."""
        self._sync_due = False
        self.term.pictures_changed = False
        want = {p.key(): p for p in self.term.pictures.values()}
        for k in [k for k in self._pics if k not in want]:
            self._pics.pop(k).remove()
        mode = self.app.graphics_mode
        new = []
        for k, p in want.items():
            if k not in self._pics and p.x + p.cols <= self.size.width and p.y + p.rows <= self.size.height:
                self._pics[k] = WebPicture(p, mode)
                new.append(self._pics[k])
        if new:
            self.mount_all(new)

    # -- drawing
    def _theme_changed(self) -> None:
        self._palette = None
        self._styles.clear()
        self._strips.clear()
        self.refresh()

    def _colours(self) -> list:
        """The 16 colours w3m uses, and the default foreground and background, in the theme's colours."""
        if self._palette is None:
            th = self.app.current_theme

            def rgb(v, fallback):
                try:
                    c = (v or fallback).lstrip("#")
                    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
                except Exception:
                    return tuple(int(fallback.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
            fg = rgb(th.foreground, "#e0e0e0")
            try:
                c = self.background_colors[1]
                bg = (c.r, c.g, c.b)
            except Exception:
                bg = rgb(th.surface, "#202020")
            muted = rgb((th.variables or {}).get("muted"), "#808080")
            base = [rgb(th.background, "#000000"), rgb(th.error, "#cc4444"), rgb(th.success, "#44aa44"),
                    rgb(th.warning, "#ccaa33"), rgb(th.primary, "#d0a040"), rgb(th.secondary, "#a070c0"),
                    rgb(th.accent, "#40a0c0"), fg]
            bright = [muted] + base[1:7] + [fg]
            self._palette = [base + bright, fg, bg]
        return self._palette

    def _style(self, st: tuple, cursor: bool) -> Style:
        key = (st, cursor)
        s = self._styles.get(key)
        if s is None:
            pal, dfg, dbg = self._colours()
            fg, bg, flags = st
            fg = dfg if fg is None else (pal[fg] if isinstance(fg, int) else fg)
            bg = dbg if bg is None else (pal[bg] if isinstance(bg, int) else bg)
            if flags & vt.REVERSE:
                fg, bg = bg, fg
            if cursor:
                fg, bg = bg, fg
            if flags & vt.CONCEAL:
                fg = bg
            s = Style(color=RichColor.from_rgb(*fg), bgcolor=RichColor.from_rgb(*bg),
                      bold=bool(flags & vt.BOLD) or None, dim=bool(flags & vt.DIM) or None,
                      italic=bool(flags & vt.ITALIC) or None,
                      underline=bool(flags & (vt.UNDERLINE | vt.UNDERLINE2)) or None,
                      strike=bool(flags & vt.STRIKE) or None, overline=bool(flags & vt.OVERLINE) or None)
            if len(self._styles) > 4000:
                self._styles.clear()
            self._styles[key] = s
        return s

    def render_line(self, y: int) -> Strip:
        width = self.size.width
        term_ = self.term
        if y >= term_.rows:
            return Strip.blank(width, self._style(vt.DEFAULT, False))
        cursor_x = term_.x if (y == term_.y and term_.cursor_visible and self.has_focus and not self.ended) else -1
        if cursor_x < 0:
            hit = self._strips.get(y)
            if hit is not None:
                return hit
        else:
            self._cursor_row = y
        texts, styles = term_.text[y], term_.style[y]
        segments = []
        run: list[str] = []
        run_style = None
        for x in range(min(term_.cols, width)):
            t = texts[x]
            if t == "":
                continue
            st = self._style(styles[x], x == cursor_x)
            if st is not run_style:
                if run:
                    segments.append(Segment("".join(run), run_style))
                run, run_style = [], st
            run.append(t)
        if run:
            segments.append(Segment("".join(run), run_style))
        strip = Strip(segments).adjust_cell_length(width, self._style(vt.DEFAULT, False))
        if cursor_x < 0:
            self._strips[y] = strip
        return strip

    def on_focus(self) -> None:
        self._strips.pop(self.term.y, None)
        self.refresh(Region(0, self.term.y, self.size.width, 1))

    def on_blur(self) -> None:
        self.on_focus()

    # -- keys, pastes, the mouse
    def prompt_open(self) -> bool:
        """w3m is asking something (an address, a word to find...) on its last line."""
        return self.term.y == self.term.rows - 1 and self.term.rows > 2

    def send(self, data: str) -> None:
        if self.pty is not None and data:
            self.last_key = time.monotonic()
            self.pty.write(data)

    # w3m's keys that the web window names, in either case (w3m's own b, u, m, h and r scroll
    # back, show a link's address, turn the mouse off, move left and show its version)
    SAME_CASE = {"b": "B", "u": "U", "m": "M", "h": "H", "r": "R"}
    MENU_KEYS = {"s", "insert", "alt+m", "alt+l", "alt+t"}          # open one of w3m's menus
    IN_MENU = {"up", "down", "left", "right", "pageup", "pagedown", "home", "end", "j", "k", "s",
               "ctrl+n", "ctrl+p", "ctrl+v", "ctrl+a", "ctrl+e", "ctrl+f", "tab", "shift+tab"}

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        key = event.key
        if key == "escape":
            if self.prompt_open():
                self.send("\x07")               # Ctrl+G: w3m drops the question
            elif self._menu:
                self._menu = False
                self.send("\x03")               # Ctrl+C: w3m closes its menu (on a page it does nothing)
            else:
                self.post_message(self.CloseAsked())
            return
        if key in ("ctrl+z", "ctrl+s"):        # w3m would stop itself, and no one could start it again
            return
        if self._menu:                          # in a menu its letters choose: they go as they are
            self._menu = key in self.IN_MENU
        elif not self.prompt_open():
            if key in self.MENU_KEYS:
                self._menu = True
            elif event.character in self.SAME_CASE:
                self.send(self.SAME_CASE[event.character])
                return
        data = key_to_terminal(key, event.character, self.term.app_cursor)
        if data:
            self.send(data)

    def on_paste(self, event: events.Paste) -> None:
        event.stop()
        text = event.text.replace("\r\n", "\r").replace("\n", "\r")
        if self.term.bracketed_paste:
            text = f"\x1b[200~{text}\x1b[201~"
        self.send(text)

    def _cell_at(self, event) -> tuple[int, int] | None:
        x, y = event.screen_x - self.region.x, event.screen_y - self.region.y
        if 0 <= x < self.term.cols and 0 <= y < self.term.rows:
            return x, y
        return None

    def _mouse(self, event, button: int, press: bool = True, motion: bool = False) -> None:
        event.stop()
        if not self.has_focus:
            self.focus()
        mode = self.term.mouse
        if not mode or (motion and mode == 1000):
            return
        at = self._cell_at(event)
        if at is None:
            return
        x, y = at
        b = button + (4 if event.shift else 0) + (8 if event.meta else 0) + (16 if event.ctrl else 0) + \
            (32 if motion else 0)
        if self.term.mouse_sgr:
            self.send(f"\x1b[<{b};{x + 1};{y + 1}{'M' if press else 'm'}")
        elif x < 223 and y < 223:
            self.send("\x1b[M" + chr(32 + (b if press else 3 + (b & ~3))) + chr(33 + x) + chr(33 + y))

    def on_mouse_down(self, event: events.MouseDown) -> None:
        button = max(0, event.button - 1)
        self._down = self._cell_at(event) if button == 0 else None
        self._mouse(event, button)

    def on_mouse_up(self, event: events.MouseUp) -> None:
        button = max(0, event.button - 1)
        self._mouse(event, button, press=False)
        at, down, self._down = self._cell_at(event), self._down, None
        if button == 2:
            self._menu = True               # w3m opens its menu: the next click picks from it
        elif button == 0 and at is not None and at == down and self.term.mouse:
            if self._menu:
                self._menu = False
            elif at[1] < self.term.rows - 1:
                # w3m follows a link (or opens a field) only on a click where its cursor already
                # is; the first click moves the cursor there. So one click is sent as two, and a
                # click on a link follows it. Not on the last line: its marks go back or scroll.
                self._mouse(event, 0)
                self._mouse(event, 0, press=False)

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if event.button:
            self._mouse(event, max(0, event.button - 1), motion=True)

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self._mouse(event, 64)

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self._mouse(event, 65)

    def on_click(self, event: events.Click) -> None:
        event.stop()


# ---------------------------------------------------------------- w3m

def w3m_command(url: str, cols: int, rows: int, cell: tuple[int, int], *, pictures: bool,
                browser_cmd: str | None = None) -> tuple[list[str], dict, str]:
    """The command line, environment and folder for w3m in the web window."""
    from .config import cache_dir
    tmp = cache_dir() / "w3m"
    try:
        tmp.mkdir(parents=True, exist_ok=True)
        now = time.time()
        for f in tmp.iterdir():                 # left behind by a w3m that was killed
            try:
                if now - f.stat().st_mtime > 86400:
                    f.unlink()
            except OSError:
                pass
    except OSError:
        tmp = Path(os.environ.get("TMPDIR") or "/tmp")
    opts = {
        "confirm_qq": "0",                      # q leaves at once (and closes the window)
        "use_mouse": "1",
        "color": "1",
        "basic_color": "terminal",
        "bg_color": "terminal",
        "anchor_color": "blue",                 # drawn in the theme's colours (see TermView._colours)
        "image_color": "green",
        "form_color": "red",
        "mark_color": "cyan",
        "active_style": "1",
        "active_color": "cyan",
        "visited_anchor": "1",
        "visited_color": "magenta",
        "display_charset": "UTF-8",
        "tmp_dir": str(tmp),
        "bgextviewer": "1",
        "no_referer": "1",                      # sites are not told the page before (nor saintd's own address)
    }
    if browser_cmd:
        opts["extbrowser"] = browser_cmd
    if pictures:
        opts.update(display_image="1", auto_image="1", inline_img_protocol="1", max_load_image="4")
    else:
        opts.update(display_image="0")
    known = w3m_settings()
    argv = [browse.w3m() or "w3m"]
    for k, v in opts.items():
        if known is None or k in known:         # only what this w3m was built with (mouse, colours, pictures)
            argv += ["-o", f"{k}={v}"]
    argv.append(url)
    env = {k: v for k, v in os.environ.items() if k not in _TERMINAL_VARS}
    env["TERM"] = "xterm-256color"
    _utf8_locale(env)
    # w3m's settings, history and cookies of its own, so that its keys are the ones the Help
    # gives, and w3m on its own keeps its ~/.w3m as it was
    home = cache_dir() / "w3m-home"
    try:
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        env["W3M_DIR"] = str(home)
    except OSError:
        pass
    return argv, env, str(Path.home())


def browser_command() -> str:
    """w3m's M (its external browser): saintd opens the page in the web browser, with the
    address of a page shown in English unwrapped to the page's own."""
    return f"{shlex.quote(sys.executable)} -m saintd.browse"


__all__ = ["TermView", "WebPicture", "WebScreen", "Pty", "available", "key_to_terminal", "w3m_command",
           "browser_command", "forget_pictures"]
