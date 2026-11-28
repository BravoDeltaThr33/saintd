"""Works out which terminal saintd runs in and what it can draw.

Two sources of evidence are combined:

* the environment variables terminals set (TERM_PROGRAM, KITTY_WINDOW_ID,
  VTE_VERSION, KONSOLE_VERSION, WT_SESSION, ...), and
* the terminal's own answers to a few standard queries, sent once before the
  interface starts: XTVERSION (name and version), a Kitty graphics query,
  the cell size in pixels and Primary Device Attributes (whose "4" means
  Sixel graphics). On Linux and macOS they are read from the terminal device;
  on Windows from the console's input, where the answers arrive as if typed.

Inside tmux, tmux itself is asked which terminal it draws on (and that terminal,
through tmux, whether it takes Kitty graphics).

Kitty and Ghostty are the measure: everything is drawn there as it is meant to
look. Elsewhere saintd takes the nearest it can get. The pictures:

* ``kitty``  — real images through the Kitty graphics protocol with Unicode
  placeholders (Kitty, Ghostty; also inside tmux, passed through to them)
* ``iterm``  — real images through the iTerm2 inline images protocol (iTerm2,
  WezTerm, Konsole, mlterm, Warp, Tabby, mintty, VS Code with images on): full colour
* ``sixel``  — real images as Sixel graphics (foot, xterm -ti vt340, Contour,
  Windows Terminal 1.22+, ...): 256 colours to each line of cells
* ``blocks`` — pictures made of coloured text cells: sextants, six parts a cell,
  where the terminal draws them itself (GNOME Terminal, Tilix, Alacritty, ...),
  half blocks elsewhere
* ``off``    — no images (the Linux console, dumb terminals)

and the colours: 24-bit wherever the terminal has them (Textual is told so when
the environment does not say), otherwise the nearest of the 256 by eye."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field

from .system import MACOS, WINDOWS

GRAPHICS_MODES = ("kitty", "iterm", "sixel", "blocks", "off")
MODE_LABELS = {
    "kitty": "Kitty graphics (true images)",
    "iterm": "iTerm2 inline images (true images)",
    "sixel": "Sixel graphics (true images)",
    "blocks": "Colour blocks (mosaic)",
    "off": "Off",
}

# terminals whose Kitty graphics support includes the Unicode placeholders saintd
# uses, and the first version that has them (kitty 0.28, Ghostty 1.0; "saintd" is
# saintd's own window, which draws pictures the same way)
_KITTY_PLACEHOLDERS = {"kitty": (0, 28), "ghostty": (1, 0), "saintd": ()}
# terminals that show iTerm2 inline images (OSC 1337). mintty only where it is the
# terminal itself (not through the Windows console layer); VS Code and the other
# xterm.js terminals only with their image support on, which their device attributes
# show (Sixel, "4", comes with it).
_INLINE_IMAGES = {"iterm2", "wezterm", "warp", "tabby", "mlterm"}
_INLINE_SINCE = {"konsole": (22, 8)}
_INLINE_WITH_SIXEL = {"vs code", "xterm.js", "hyper"}
# Konsole draws Sixel from 22.04 on
_SIXEL_SINCE = {"konsole": (22, 4)}
# terminals that draw the block sextants (U+1FB00 on) themselves, so that a mosaic of
# them lines up; from this version (a VTE terminal: of the VTE library)
_SEXTANTS = {"kitty": (), "ghostty": (), "wezterm": (), "foot": (), "alacritty": (), "mlterm": (),
             "konsole": (22, 4), "saintd": ()}
_VTE_FAMILIES = {"vte", "gnome terminal", "tilix", "terminator", "xfce terminal", "ptyxis"}
_VTE_SEXTANTS = (0, 62)
# terminals known to draw Sixel graphics (also detected from their device attributes)
_SIXEL_NAMES = {"wezterm", "foot", "konsole", "mlterm", "contour", "iterm2", "xterm", "mintty", "blackbox",
                "rio", "windows terminal", "warp"}
_TRUECOLOR_NAMES = {"kitty", "ghostty", "wezterm", "iterm2", "konsole", "alacritty", "foot", "windows terminal",
                    "contour", "rio", "tilix", "gnome terminal", "terminator", "vte", "warp", "vs code", "hyper",
                    "mintty", "xfce terminal", "blackbox", "terminology", "tabby", "st", "conhost", "mlterm",
                    "ptyxis", "xterm.js", "saintd"}
_XTERM_TRUECOLOR = 331                  # xterm takes 24-bit colours from patch 331 on


def version_tuple(v: str) -> tuple[int, ...]:
    """'0.39.1' -> (0, 39, 1); '1.3.1-arch2' -> (1, 3, 1); '' -> ()"""
    out = []
    for part in re.split(r"[.\-+_ ]", v.strip().lstrip("vV")):
        if not part.isdigit():
            break
        out.append(int(part))
    return tuple(out)


@dataclass
class TermInfo:
    name: str = "Unknown terminal"
    version: str = ""
    family: str = ""               # lower-case key: kitty, ghostty, wezterm, vte, ...
    term: str = ""                 # $TERM
    truecolor: bool = False
    colors: int = 16
    kitty_graphics: bool = False   # answered the Kitty graphics query
    sixel: bool = False            # device attributes include Sixel (or known to)
    iip: bool = False              # shows iTerm2 inline images
    sextants: bool = False         # draws the block sextants itself
    vte: tuple = ()                # the version of the VTE library (GNOME Terminal, Tilix, ...)
    multiplexer: str = ""          # "tmux 3.4", "GNU screen", "Zellij", ""
    outer: str = ""                # inside tmux: the terminal tmux draws on, as tmux names it
    passthrough: bool = False      # inside tmux: Kitty graphics pass through tmux to that terminal
    cell_px: tuple[int, int] = (0, 0)
    ioctl_px: tuple[int, int] = (0, 0)     # the cell size the terminal device gave (measured again on resizing)
    probed: bool = False           # the terminal itself answered our queries
    xtversion: str = ""
    da1: str = ""
    notes: list[str] = field(default_factory=list)      # how to get better pictures here

    @property
    def label(self) -> str:
        return f"{self.name} {self.version}".strip()

    @property
    def unicode_ok(self) -> bool:
        return self.term not in ("linux", "dumb", "vt100", "vt220")

    @property
    def kitty_placeholders(self) -> bool:
        """Kitty graphics with Unicode placeholders (kitty 0.28+, Ghostty 1.0+;
        an unknown version is taken to be recent)."""
        need = _KITTY_PLACEHOLDERS.get(self.family)
        if need is None:
            return False
        have = version_tuple(self.version)
        return not have or have >= need

    def _kitty_ok(self) -> bool:
        if not (self.kitty_placeholders and self.truecolor):
            return False
        if self.multiplexer:
            return self.passthrough
        return self.kitty_graphics or not self.probed

    def best_graphics(self) -> str:
        """The best way to draw images in this terminal."""
        if not self.unicode_ok or self.term == "dumb":
            return "off"
        if self._kitty_ok():
            return "kitty"
        if not self.multiplexer:
            if self.iip:
                return "iterm"
            if self.sixel and self.cell_px[0]:
                return "sixel"
        if self.truecolor or self.colors >= 256:
            return "blocks"
        return "off"

    def supports(self, mode: str) -> bool:
        if mode == "kitty":
            return self._kitty_ok()
        if mode == "iterm":
            return self.iip and not self.multiplexer
        if mode == "sixel":
            return self.sixel and not self.multiplexer and bool(self.cell_px[0])
        if mode == "blocks":
            return self.unicode_ok
        return True

    def _kitty_row(self) -> str:
        if self.kitty_placeholders and self.truecolor:
            if self.multiplexer:
                return "yes, through tmux" if self.passthrough else "not through this multiplexer"
            return "yes"
        need = _KITTY_PLACEHOLDERS.get(self.family)
        if need:
            return f"needs {self.name} {'.'.join(map(str, need))} or newer (this is {self.version})"
        return "answers, without Unicode placeholders" if self.kitty_graphics else "no"

    def summary(self) -> list[tuple[str, str]]:
        name = self.label + ("" if self.probed else "  (from environment)")
        if self.multiplexer and self.family:
            name = f"{self.label}, inside {self.multiplexer}"
        rows = [("Terminal", name),
                ("Colours", "24-bit truecolor" if self.truecolor else
                 "256 colours (the nearest by eye)" if self.colors >= 256 else f"{self.colors} colours"),
                ("Kitty graphics", self._kitty_row()),
                ("iTerm2 images", "yes" if self.iip and not self.multiplexer else
                 "not through this multiplexer" if self.iip else "no"),
                ("Sixel graphics", "yes" if self.sixel and not self.multiplexer else
                 "not through this multiplexer" if self.sixel else "no"),
                ("Block pictures", "sextants (six parts a cell)" if self.sextants else
                 "half blocks (two parts a cell)")]
        if self.cell_px[0]:
            rows.append(("Cell size", f"{self.cell_px[0]}×{self.cell_px[1]} pixels"))
        if self.multiplexer and not self.passthrough:
            rows.append(("Multiplexer", f"{self.multiplexer} (images as colour blocks)"))
        rows.append(("Best images", MODE_LABELS[self.best_graphics()]))
        return rows


# ---------------------------------------------------------------- environment

def _vte_version(v: str) -> str:
    """VTE_VERSION=7200 -> 0.72"""
    try:
        n = int(v)
        return f"0.{n // 100 % 100}" if n < 10000 else f"{n // 10000}.{n // 100 % 100}"
    except ValueError:
        return v


def _konsole_version(v: str) -> str:
    """KONSOLE_VERSION=230804 -> 23.08.4"""
    if v.isdigit() and len(v) >= 5:
        return f"{int(v[:-4])}.{v[-4:-2]}.{int(v[-2:])}"
    return v


def _macos_major() -> int:
    try:
        return int((platform.mac_ver()[0] or "0").split(".")[0])
    except ValueError:
        return 0


def from_environment(env: dict | None = None) -> TermInfo:
    e = dict(os.environ if env is None else env)
    term = e.get("TERM", "")
    prog = e.get("TERM_PROGRAM", "")
    pver = e.get("TERM_PROGRAM_VERSION", "")
    info = TermInfo(term=term)
    if e.get("TMUX"):
        info.multiplexer = "tmux" + (f" {pver}" if prog == "tmux" and pver else "")
    elif e.get("ZELLIJ") is not None or e.get("ZELLIJ_SESSION_NAME"):
        info.multiplexer = "Zellij"
    elif e.get("STY") or term.startswith("screen") and not e.get("TMUX"):
        info.multiplexer = "GNU screen" if e.get("STY") else ""
    if e.get("VTE_VERSION"):
        info.vte = version_tuple(_vte_version(e["VTE_VERSION"]))

    def setn(name, family, version=""):
        info.name, info.family, info.version = name, family, version

    vte_note = f"(VTE {_vte_version(e['VTE_VERSION'])})" if e.get("VTE_VERSION") else ""
    if e.get("KITTY_WINDOW_ID") or term == "xterm-kitty":
        setn("kitty", "kitty", pver if prog == "kitty" else "")
    elif prog.lower() == "ghostty" or term == "xterm-ghostty" or e.get("GHOSTTY_RESOURCES_DIR"):
        setn("Ghostty", "ghostty", pver if prog.lower() == "ghostty" else "")
    elif prog == "WezTerm" or e.get("WEZTERM_EXECUTABLE") or term == "wezterm":
        setn("WezTerm", "wezterm", pver if prog == "WezTerm" else "")
    elif prog == "iTerm.app" or e.get("LC_TERMINAL") == "iTerm2":
        setn("iTerm2", "iterm2", pver or e.get("LC_TERMINAL_VERSION", ""))
    elif prog == "Apple_Terminal":
        setn("Terminal.app", "apple", pver)
    elif prog == "vscode":
        setn("VS Code terminal", "vs code", pver)
    elif prog == "WarpTerminal":
        setn("Warp", "warp", pver)
    elif prog == "rio":
        setn("Rio", "rio", pver)
    elif prog == "Hyper":
        setn("Hyper", "hyper", pver)
    elif prog == "Tabby":
        setn("Tabby", "tabby", pver)
    elif prog == "mintty":
        setn("mintty", "mintty", pver)
    elif e.get("KONSOLE_VERSION"):
        setn("Konsole", "konsole", _konsole_version(e["KONSOLE_VERSION"]))
    elif e.get("TILIX_ID"):
        setn("Tilix", "tilix", vte_note)
    elif e.get("TERMINATOR_UUID"):
        setn("Terminator", "terminator", "")
    elif e.get("GNOME_TERMINAL_SCREEN") or e.get("GNOME_TERMINAL_SERVICE"):
        setn("GNOME Terminal", "gnome terminal", vte_note)
    elif e.get("PTYXIS_VERSION"):
        setn("Ptyxis", "ptyxis", e["PTYXIS_VERSION"])
    elif e.get("ALACRITTY_SOCKET") or e.get("ALACRITTY_LOG") or e.get("ALACRITTY_WINDOW_ID") or term == "alacritty":
        setn("Alacritty", "alacritty", "")
    elif term.startswith("foot"):
        setn("foot", "foot", "")
    elif e.get("TERMINOLOGY"):
        setn("Terminology", "terminology", "")
    elif e.get("WT_SESSION"):
        setn("Windows Terminal", "windows terminal", "")
    elif term.startswith("contour") or e.get("TERMINAL_NAME") == "contour":
        setn("Contour", "contour", e.get("TERMINAL_VERSION_STRING", ""))
    elif term.startswith("mlterm") or e.get("MLTERM"):
        setn("mlterm", "mlterm", e.get("MLTERM", ""))
    elif e.get("VTE_VERSION"):
        setn("VTE terminal", "vte", _vte_version(e["VTE_VERSION"]))
    elif e.get("XTERM_VERSION"):
        m = re.match(r"XTerm\((\d+)\)", e["XTERM_VERSION"])
        setn("xterm", "xterm", m.group(1) if m else "")
    elif term == "linux":
        setn("Linux console", "linux", "")
    elif term.startswith("st-") or term == "st":
        setn("st", "st", "")
    elif prog == "tmux" and info.multiplexer:
        setn("Terminal inside tmux", "", "")
    elif term:
        setn(f"Unknown terminal ({term})", "", "")
    elif WINDOWS:
        # the console window of Windows 10 and 11 (cmd, PowerShell): 24-bit colour, no images
        setn("Windows console", "conhost", "")

    ct = e.get("COLORTERM", "").lower()
    info.truecolor = ct in ("truecolor", "24bit")
    if info.family in ("wezterm", "foot", "konsole", "mlterm", "contour"):
        # confirmed or corrected by the device attributes when probed
        since = _SIXEL_SINCE.get(info.family)
        have = version_tuple(info.version)
        info.sixel = not since or not have or have >= since
    _settle(info, ct)
    return info


def _settle(info: TermInfo, colorterm: str = "") -> None:
    """What the terminal can draw, from its family and version (after every new piece of evidence)."""
    fam, have = info.family, version_tuple(info.version)
    truecolor = colorterm in ("truecolor", "24bit") or fam in _TRUECOLOR_NAMES
    if fam == "xterm":
        truecolor = truecolor or (bool(have) and have[0] >= _XTERM_TRUECOLOR)
    elif fam == "apple":                # Terminal.app has 24-bit colour from macOS 26 (Tahoe)
        truecolor = truecolor or (MACOS and _macos_major() >= 26)
    if info.multiplexer == "GNU screen" and colorterm not in ("truecolor", "24bit"):
        truecolor = False               # screen passes 24-bit colour on only when set up to
    info.truecolor = info.truecolor or truecolor
    if info.truecolor:
        info.colors = 1 << 24
    elif "256" in info.term or fam == "apple" or info.multiplexer:
        info.colors = 256
    elif info.term in ("linux", "dumb"):
        info.colors = 8
    else:
        info.colors = max(info.colors, 16)
    since = _INLINE_SINCE.get(fam)
    info.iip = fam in _INLINE_IMAGES or (fam == "mintty" and not WINDOWS) or \
        (fam in _INLINE_WITH_SIXEL and info.sixel) or (since is not None and (not have or have >= since))
    if fam in _VTE_FAMILIES:
        info.sextants = bool(info.vte) and info.vte >= _VTE_SEXTANTS
    elif fam in _SEXTANTS:
        need = _SEXTANTS[fam]
        info.sextants = not need or not have or have >= need
    else:
        info.sextants = False


# ---------------------------------------------------------------- probing

_XTVERSION = re.compile(r"\x1bP>\|(.*?)(?:\x1b\\|\x07)", re.S)
_KITTY_OK = re.compile(r"\x1b_Gi=4242[^;]*;OK\x1b\\")
_DA1 = re.compile(r"\x1b\[\?([\d;]*)c")
_CELL = re.compile(r"\x1b\[6;(\d+);(\d+)t")
_KITTY_QUERY = "\x1b_Gi=4242,s=1,v=1,a=q,t=d,f=24;AAAA\x1b\\"


def parse_xtversion(text: str) -> tuple[str, str]:
    """'kitty(0.39.1)' -> ('kitty', '0.39.1'); 'ghostty 1.1.3' -> ('ghostty', '1.1.3')"""
    text = text.strip()
    m = re.match(r"^(.*?)[\s(]+v?(\d[\w.+-]*)\)?\s*$", text)
    if m:
        return m.group(1).strip(), m.group(2)
    return text, ""


_FAMILY_FROM_XT = [("kitty", "kitty", "kitty"), ("ghostty", "ghostty", "Ghostty"), ("wezterm", "wezterm", "WezTerm"),
                   ("foot", "foot", "foot"), ("xterm.js", "xterm.js", "xterm.js terminal"),
                   ("xterm", "xterm", "xterm"), ("konsole", "konsole", "Konsole"),
                   ("iterm2", "iterm2", "iTerm2"), ("contour", "contour", "Contour"), ("mintty", "mintty", "mintty"),
                   ("mlterm", "mlterm", "mlterm"), ("alacritty", "alacritty", "Alacritty"),
                   ("rio", "rio", "Rio"), ("tmux", "tmux", "tmux"), ("warp", "warp", "Warp"), ("vte", "vte", "VTE")]


def _apply_xtversion(info: TermInfo, text: str, record: bool = True) -> None:
    if record:
        info.xtversion = text
    name, ver = parse_xtversion(text)
    low = name.lower()
    for key, family, pretty in _FAMILY_FROM_XT:
        if low.startswith(key):
            if family == "tmux":
                info.multiplexer = f"tmux {ver}".strip()
            elif family == "vte":
                # VTE(7600): the library under GNOME Terminal, Tilix, Ptyxis...; keep the name found
                info.vte = version_tuple(_vte_version(ver)) or info.vte
                if info.family not in _VTE_FAMILIES:
                    info.name, info.family, info.version = "VTE terminal", "vte", _vte_version(ver)
            elif family == "xterm.js" and info.family in _INLINE_WITH_SIXEL | {"tabby"}:
                pass                    # VS Code, Tabby, Hyper: keep the name the environment gave
            else:
                info.name, info.family, info.version = pretty, family, ver
            break
    else:
        if name:
            info.name, info.family, info.version = name, low, ver


def apply_answers(info: TermInfo, answers: str) -> TermInfo:
    """Fold the terminal's answers to our queries into `info`."""
    m = _XTVERSION.search(answers)
    if m:
        _apply_xtversion(info, m.group(1))
    if _KITTY_OK.search(answers):
        info.kitty_graphics = True
    m = _DA1.search(answers)
    if m:
        info.da1 = m.group(1)
        info.sixel = "4" in m.group(1).split(";")
    m = _CELL.search(answers)
    if m and int(m.group(1)) and int(m.group(2)):        # the terminal's own word beats the device's
        info.cell_px = (int(m.group(2)), int(m.group(1)))
    info.probed = bool(info.da1)
    _settle(info)
    return info


def _cell_px_ioctl() -> tuple[int, int]:
    try:
        import fcntl
        import struct
        import termios
        buf = fcntl.ioctl(sys.__stdout__.fileno(), termios.TIOCGWINSZ, b"\0" * 8)
        rows, cols, xpix, ypix = struct.unpack("HHHH", buf)
        if rows and cols and xpix and ypix:
            return xpix // cols, ypix // rows
    except Exception:
        pass
    return (0, 0)


def _queries(info: TermInfo) -> str:
    queries = "\x1b[>0q"                                            # XTVERSION
    if not WINDOWS and not info.multiplexer and info.family in ("", "kitty", "ghostty", "wezterm", "konsole", "xterm",
                                                                "foot", "contour", "iterm2", "rio"):
        queries += _KITTY_QUERY         # Kitty graphics (not inside tmux or screen: they take it for a title)
    queries += "\x1b[16t"                                           # cell size in pixels
    return queries + "\x1b[c"                                       # DA1: every terminal answers this


def _read_answers(fd: int, queries: str, timeout: float, until=None) -> str:
    """Write the queries to the terminal and read what comes back (POSIX), until `until`
    matches what came (or the time is up)."""
    import select
    import termios
    import tty
    until = until or (lambda got: _DA1.search(got))
    try:
        old = termios.tcgetattr(fd)
    except Exception:
        return ""
    got = ""
    try:
        tty.setcbreak(fd, termios.TCSANOW)
        sys.__stdout__.write(queries)
        sys.__stdout__.flush()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            r, _, _ = select.select([fd], [], [], max(0.0, end - time.monotonic()))
            if not r:
                break
            chunk = os.read(fd, 4096).decode("utf-8", "replace")
            if not chunk:
                break
            got += chunk
            if until(got):
                # the last answer has come; give a straggler a moment, then stop
                r, _, _ = select.select([fd], [], [], 0.01)
                if r:
                    got += os.read(fd, 4096).decode("utf-8", "replace")
                break
    except Exception:
        pass
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSANOW, old)
        except Exception:
            pass
    return got


def _ttys_ok() -> bool:
    try:
        return bool(sys.__stdin__ and sys.__stdout__ and sys.__stdin__.isatty() and sys.__stdout__.isatty())
    except Exception:
        return False


def probe(info: TermInfo, timeout: float = 0.35) -> TermInfo:
    """Ask the terminal about itself. Only call this before the interface
    starts (afterwards Textual owns the input)."""
    if os.environ.get("SAINTD_NO_PROBE") or info.term in ("linux", "dumb") or (info.term == "" and not WINDOWS):
        return info
    if not _ttys_ok():
        return info
    if WINDOWS:
        try:
            return apply_answers(info, _ask_windows_console(_queries(info), timeout))
        except Exception:
            return info
    import importlib.util
    if importlib.util.find_spec("termios") is None:
        return info
    info.cell_px = info.ioctl_px = _cell_px_ioctl()
    info = apply_answers(info, _read_answers(sys.__stdin__.fileno(), _queries(info), timeout))
    if info.multiplexer.startswith("tmux"):
        _through_tmux(info)
    return info


# ---------------------------------------------------------------- tmux

def _tmux(*args: str, timeout: float = 1.0) -> str:
    exe = shutil.which("tmux")
    if not exe:
        return ""
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout)
    except Exception:
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def tmux_wrap(data: str) -> str:
    """Kitty graphics commands wrapped for tmux to pass on to the terminal it draws on."""
    out = []
    for part in data.split("\x1b\\"):
        if part:
            out.append("\x1bPtmux;" + (part + "\x1b\\").replace("\x1b", "\x1b\x1b") + "\x1b\\")
    return "".join(out)


def _through_tmux(info: TermInfo) -> None:
    """Inside tmux: which terminal tmux draws on, and whether Kitty graphics reach it.

    Kitty and Ghostty show pictures through tmux by Unicode placeholders, which are
    plain text to tmux; only the pictures themselves must be passed through, which
    tmux 3.3 and newer allow per pane (allow-passthrough). saintd turns that on for its
    own pane, as kitty's own tools do, then asks the terminal through tmux to be sure."""
    out = _tmux("display", "-p", "#{client_termtype}\t#{client_termname}\t#{client_cell_width}\t#{client_cell_height}")
    termtype, termname, cw, chh = (out.split("\t") + ["", "", "", ""])[:4]
    info.outer = termtype or termname
    if termtype:
        _apply_xtversion(info, termtype, record=False)
    elif termname == "xterm-kitty" and info.family != "kitty":
        info.name, info.family, info.version = "kitty", "kitty", ""
    elif termname == "xterm-ghostty" and info.family != "ghostty":
        info.name, info.family, info.version = "Ghostty", "ghostty", ""
    if cw.isdigit() and chh.isdigit() and int(cw) and int(chh):
        info.cell_px = (int(cw), int(chh))
    _settle(info)
    if not (info.kitty_placeholders and info.truecolor) or os.environ.get("SAINTD_NO_PROBE"):
        return
    allowed = _tmux("show", "-Apv", "allow-passthrough")
    if allowed not in ("on", "all"):
        tmux_version = version_tuple(info.multiplexer.split(" ", 1)[-1]) if " " in info.multiplexer else ()
        if tmux_version and tmux_version < (3, 3):
            allowed = "on"              # before 3.3 tmux passed everything through
        elif _tmux("set", "-p", "allow-passthrough", "on") == "" and \
                _tmux("show", "-Apv", "allow-passthrough") in ("on", "all"):
            allowed = "on"
    if allowed not in ("on", "all"):
        info.notes.append("tmux: set -g allow-passthrough on (in ~/.tmux.conf) to show true images here")
        return
    # ask the terminal itself, through tmux; its answer comes after tmux's own
    got = _read_answers(sys.__stdin__.fileno(), tmux_wrap(_KITTY_QUERY), 0.5, until=_KITTY_OK.search)
    if _KITTY_OK.search(got):
        info.kitty_graphics = info.passthrough = True


# ---------------------------------------------------------------- Windows

def _ask_windows_console(queries: str, timeout: float) -> str:
    """Windows: send the queries and read the answers, which the console hands
    over as typed characters once virtual-terminal input is on. Never blocks:
    only the events already waiting are read."""
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class KEY_EVENT_RECORD(ctypes.Structure):
        _fields_ = [("bKeyDown", wintypes.BOOL), ("wRepeatCount", wintypes.WORD),
                    ("wVirtualKeyCode", wintypes.WORD), ("wVirtualScanCode", wintypes.WORD),
                    ("UnicodeChar", wintypes.WCHAR), ("dwControlKeyState", wintypes.DWORD)]

    class EVENT(ctypes.Union):
        _fields_ = [("KeyEvent", KEY_EVENT_RECORD), ("raw", ctypes.c_byte * 16)]

    class INPUT_RECORD(ctypes.Structure):
        _fields_ = [("EventType", wintypes.WORD), ("Event", EVENT)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.FlushConsoleInputBuffer.argtypes = [wintypes.HANDLE]
    k32.GetNumberOfConsoleInputEvents.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.ReadConsoleInputW.argtypes = [wintypes.HANDLE, ctypes.POINTER(INPUT_RECORD), wintypes.DWORD,
                                      ctypes.POINTER(wintypes.DWORD)]
    hin = wintypes.HANDLE(msvcrt.get_osfhandle(sys.__stdin__.fileno()))
    hout = wintypes.HANDLE(msvcrt.get_osfhandle(sys.__stdout__.fileno()))
    in_mode, out_mode = wintypes.DWORD(), wintypes.DWORD()
    if not k32.GetConsoleMode(hin, ctypes.byref(in_mode)) or not k32.GetConsoleMode(hout, ctypes.byref(out_mode)):
        return ""                                       # not a console
    ENABLE_VIRTUAL_TERMINAL_INPUT, ENABLE_PROCESSED_OUTPUT, ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x200, 0x1, 0x4
    got = ""
    try:
        k32.SetConsoleMode(hin, ENABLE_VIRTUAL_TERMINAL_INPUT)       # no echo, no line editing
        k32.SetConsoleMode(hout, out_mode.value | ENABLE_PROCESSED_OUTPUT | ENABLE_VIRTUAL_TERMINAL_PROCESSING)
        k32.FlushConsoleInputBuffer(hin)
        sys.__stdout__.write(queries)
        sys.__stdout__.flush()
        records = (INPUT_RECORD * 64)()
        n = wintypes.DWORD()
        end = time.monotonic() + timeout
        while time.monotonic() < end and not _DA1.search(got):       # the DA1 answer comes last
            if not k32.GetNumberOfConsoleInputEvents(hin, ctypes.byref(n)):
                break
            if not n.value:
                time.sleep(0.005)
                continue
            if not k32.ReadConsoleInputW(hin, records, len(records), ctypes.byref(n)):
                break
            for r in records[:n.value]:
                key = r.Event.KeyEvent
                if r.EventType == 1 and key.bKeyDown and key.UnicodeChar not in ("", "\0"):
                    got += key.UnicodeChar
    finally:
        k32.FlushConsoleInputBuffer(hin)                            # nothing of it reaches the interface
        k32.SetConsoleMode(hin, in_mode.value)
        k32.SetConsoleMode(hout, out_mode.value)
    return got


# ---------------------------------------------------------------- the result

_INFO: TermInfo | None = None


def _add_notes(info: TermInfo) -> None:
    """How to get better pictures in this terminal, where something can be done."""
    fam, need = info.family, _KITTY_PLACEHOLDERS.get(info.family)
    if need and not info.kitty_placeholders:
        info.notes.append(f"{info.name} {'.'.join(map(str, need))} or newer shows true images: please update")
    if fam == "vs code" and not info.sixel and info.probed:
        info.notes.append("VS Code: turn on the setting terminal.integrated.enableImages for true images")
    if fam == "konsole" and not info.sixel and not info.multiplexer:
        info.notes.append("Konsole 22.04 or newer shows true images")
    in_mux = info.multiplexer and not info.passthrough
    if in_mux and not info.notes and info.best_graphics() == "blocks":
        info.notes.append(f"inside {info.multiplexer.split(' ')[0]} pictures are colour blocks; "
                          "outside it they can be true images")


def detect(probe_terminal: bool = True) -> TermInfo:
    """The terminal saintd runs in (computed once)."""
    global _INFO
    if _INFO is None:
        info = from_environment()
        if probe_terminal:
            info = probe(info)
        if not info.cell_px[0]:
            info.cell_px = info.ioctl_px = _cell_px_ioctl()
        _add_notes(info)
        _INFO = info
    return _INFO


def current() -> TermInfo:
    return _INFO if _INFO is not None else detect(probe_terminal=False)


def use_window(cell_px: tuple[int, int]) -> TermInfo:
    """saintd's own window (saintd.exe, saintd --window): 24-bit colour and pictures
    drawn the way Kitty draws them, with cells of this many pixels. Nothing to ask."""
    global _INFO
    _INFO = TermInfo(name="saintd window", family="saintd", truecolor=True, colors=1 << 24, kitty_graphics=True,
                     sextants=True, cell_px=cell_px, probed=True)
    return _INFO


def remeasure() -> bool:
    """After the terminal changed size: the size of a cell again, in case the font changed
    (Sixel and iTerm2 pictures are made to it). True if it did."""
    info = current()
    if WINDOWS or info.family == "saintd" or info.multiplexer:
        return False
    px = _cell_px_ioctl()
    if not px[0] or px == info.ioctl_px:
        return False
    info.ioctl_px = info.cell_px = px
    return True


def in_window() -> bool:
    return _INFO is not None and _INFO.family == "saintd"


def effective_mode(setting: str, info: TermInfo | None = None) -> str:
    """The graphics mode to use for a Settings choice ('auto' or a mode)."""
    info = info or current()
    forced = os.environ.get("SAINTD_GRAPHICS", "").lower()
    mode = forced if forced in GRAPHICS_MODES else setting if setting in GRAPHICS_MODES else info.best_graphics()
    if mode in ("sixel", "iterm") and info.family == "saintd":
        return "kitty"                  # saintd's window draws its true images the Kitty way only
    return mode


# ---------------------------------------------------------------- colours

def use_colours(info: TermInfo) -> None:
    """Tell Textual the colours the terminal really has, before the interface starts.

    Textual (through Rich) goes by COLORTERM and TERM only: over ssh, inside tmux or
    in a terminal that does not set COLORTERM it would fall back to 256 or even 16
    colours where the terminal has 24-bit ones (and Kitty's pictures, which name
    themselves by a 24-bit colour, would not show). Where only 256 colours exist,
    each colour becomes the one of the 256 nearest to it by eye."""
    if WINDOWS or in_window():
        return                          # Rich asks the Windows console itself
    ct = os.environ.get("COLORTERM", "").lower()
    if info.truecolor and ct not in ("truecolor", "24bit"):
        os.environ["COLORTERM"] = "truecolor"
    if info.family == "mlterm":
        from . import palette
        palette.split_sgr()
    if not info.truecolor and info.colors >= 256:
        from . import palette
        palette.install()


def report(info: TermInfo) -> str:
    lines = ["Saint Directory — terminal report", ""]
    for k, v in info.summary():
        lines.append(f"  {k:<15} {v}")
    lines.append("")
    lines.append(f"  $TERM           {info.term or '(not set)'}")
    if info.xtversion:
        lines.append(f"  XTVERSION       {info.xtversion}")
    if info.da1:
        lines.append(f"  Device attrs    {info.da1}")
    if info.outer:
        lines.append(f"  Outside tmux    {info.outer}")
    for note in info.notes:
        lines.append(f"  Tip             {note}")
    return "\n".join(lines)
