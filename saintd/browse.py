"""Web pages: the pages a saint's entry links to (Wikipedia, the whole post on the
Mystagogy Resource Center, the saint's page on Azbuka Very, the Holy Trinity calendar...).

A page opens in w3m, here in the terminal, when w3m is installed and the page can be read
without JavaScript. Pages that need scripts (a bot check, or a page built in the browser)
open in the web browser, as every page does in saintd's own window, without w3m, or when
Settings says so. saintd keeps nothing of the page it looks at to decide."""

from __future__ import annotations

import html as _html
import re
import shutil
import webbrowser

# a bot check, or a page that says it needs scripts
_CHALLENGE = re.compile(r"ddos-guard|cf-browser-verification|cf-challenge|challenge-platform|checking your browser|"
                        r"just a moment\.\.\.|enable javascript|javascript is (?:required|disabled|not enabled)|"
                        r"requires javascript|turn on javascript|enable cookies", re.I)


def w3m() -> str | None:
    """The w3m program, if it is installed."""
    return shutil.which("w3m")


def page_text(page: str) -> tuple[str, int]:
    """The text a page shows without its scripts, and how many scripts it loads."""
    head = page[:400_000]
    loads = len(re.findall(r"<script\b[^>]*\bsrc\s*=", head, re.I))
    body = re.sub(r"<(script|style|noscript|template|svg|head)\b.*?</\1\s*>", " ", head, flags=re.S | re.I)
    body = re.sub(r"<!--.*?-->", " ", body, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", _html.unescape(text)).strip(), loads


def script_heavy(page: str) -> bool:
    """True when a page shows little without JavaScript: a bot check (DDoS-Guard, Cloudflare),
    a page asking for scripts, or a page its scripts fill in."""
    if not page:
        return True
    text, loads = page_text(page)
    title = " ".join(re.findall(r"<title\b[^>]*>(.*?)</title>", page[:20_000], re.S | re.I))
    if len(text) < 5000 and _CHALLENGE.search(title + " " + text[:4000]):
        return True
    if len(text) < 300:
        return True
    return len(text) < 1500 and loads >= 5


def browser_in_terminal() -> bool:
    """True when Python's web browser is a program that runs in the terminal (lynx, w3m,
    links, www-browser...): it must then have the terminal to itself."""
    try:
        b = webbrowser.get()
    except webbrowser.Error:
        return False
    if type(b) is webbrowser.GenericBrowser:          # BackgroundBrowser is a GenericBrowser that lets go
        return True
    unix = getattr(webbrowser, "UnixBrowser", None)
    return unix is not None and isinstance(b, unix) and not getattr(b, "background", True)


def open_in_browser(url: str) -> bool:
    """Hand the page to the web browser. False when no browser took it."""
    try:
        return bool(webbrowser.open(url))
    except Exception:
        return False


def short(url: str, width: int = 60) -> str:
    """The address without its scheme, cut to `width` characters."""
    u = re.sub(r"^https?://(www\.)?", "", url).rstrip("/")
    return u if len(u) <= width else u[: width - 1] + "…"
