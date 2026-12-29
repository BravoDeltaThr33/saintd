"""Dialogs: help & glossary, the day's Scripture readings, confirmations."""

from __future__ import annotations

import datetime as dt

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Markdown, MarkdownViewer, Static

from .. import system, term
from ..credits import CREDITS
from .common import MONTHS, WEEKDAYS, glyphs, keys

HELP = """\
# Saint Directory — keys, words and credits

## Everywhere

| Key | What it does |
|---|---|
| **F1** | Home: the Church calendar, the day's saints and readings |
| **F2** | Search the directory |
| **F3** | Focus: the saint you opened |
| **F4** | Settings |
| **/** | Jump to the search box |
| **?** | This help (**?**, Esc or Q closes it) |
| **Esc** | Put the cursor on the tabs: Tab, Shift+Tab or {updown} move between them (← → when they run along the top); Enter or {right} (↓ along the top) steps into the page |
| **Ctrl+B** | Build or update the directory |
| **Ctrl+Q** | Quit |
| **P** | Listen: read aloud what the page offers — press again to pause or resume (see below) |

Letter keys work in either case (with Shift or Caps Lock too).
The mouse works as well: click tabs, buttons, days and saints; scroll with the wheel.

## Home

| Key | What it does |
|---|---|
| **{arrows}** | Move the chosen day on the calendar (when the calendar has the cursor) |
| **PgUp / PgDn** | Previous / next month (on the calendar) |
| **[  ]** | Previous / next day, from anywhere on Home |
| **T** (or **Home** on the calendar) | Back to today |
| **S** | The day's Scripture readings |
| **N** | A random saint |
| **P** | Listen to the day: its feasts and fast, the saints, the saint of the day and the readings |
| **C** | Put the cursor on the calendar |
| **L** | Put the cursor on the list of the day's saints |
| **G** | Put the cursor on the Gospel and Epistle ({updown} scroll them) |
| **Enter** | Open the highlighted saint (on the calendar: go to the day's list) |
| **F** | Save or unsave the highlighted saint {saved} (or the Saint of the Day) |

Click a day to choose it (double-click opens its list); click {prev} or {next} to change the month.
The Home keys also work while the cursor is on the tab column.

## Search

| Key | What it does |
|---|---|
| **/** or **Ctrl+F** | Put the cursor in the search box |
| **Enter** | In the box: go to the results. On a result: open it in Focus |
| **↓** | From the search box down to the results |
| **F** | Save or unsave the highlighted saint {saved} (on the results) |
| **P** | Listen to the highlighted saint (on the results) |
| **Ctrl+R** | Clear the search and all filters |

In the search box every letter and sign is typed into the search (so **P**, **F**, **?** and the
reading keys are letters there): press **↓** or **Enter** to reach the results, or **Esc** for the tab
column, and the keys work again. On wide terminals a preview of the highlighted saint is shown beside
the results. Choosing a feast month or day also finds the saints whose feast moves to it this year.
The *Feast* column shows the feast of the month or day you chose, or else the saint's main one.

## Focus

| Key | What it does |
|---|---|
| **{updown} PgUp PgDn Home End** | Scroll the article |
| **Space** | One page down |
| **[  ]** | Previous / next saint of the list you came from |
| **P** | Listen: the life, hymns and history read aloud (again: pause / resume) |
| **F** | Save or unsave the saint {saved} |
| **I** | Show or hide the header with the icon |
| **V** | View the icon as large as the window allows, with the troparion and kontakion (or click the icon) |
| **R** | Refresh from the internet |
| **T** | Table of contents |
| **O** | The saint's pages on the web: Wikipedia, the whole Mystagogy post, Azbuka Very, the Holy Trinity calendar and more; Enter opens one (see below) |
| **B** | Back to the list you came from (search results or the day's saints), on the same saint |

Click a saint under *Also Commemorated* to open them. On wide terminals the hymns, feast days,
the saints who share them and the sources stand in a column beside the life.

**O** lists the saint's pages on the web (a saint with only one opens it at once): **Enter** opens
the one under the cursor, and **Esc**, **Q** or **O** closes the list. {pages}

## Reading aloud

| Key | What it does |
|---|---|
| **P** | Start, pause or resume reading (Focus: the saint · Home: the day · Search: the highlighted saint) |
| **X** | Stop reading |
| **,**  **.** (or **<**  **>**) | Previous / next paragraph |
| **+**  **-** | Faster / slower |

The paragraph being read is highlighted and kept in view; the bar above the status line shows
what is read, how far, the voice and the speed, with buttons for the mouse. Choose the engine, the
voice and the speed in **Settings → Voice & Reading aloud**: {engines}.

## Words you will meet

| Word | Meaning |
|---|---|
| **Apostle / Equal-to-the-Apostles** | One of Christ's disciples; one who, like them, brought a people to the faith (e.g. Vladimir of Kiev, Nina of Georgia) |
| **Martyr / Great-martyr** | Killed for Christ; a great-martyr endured especially terrible torments (George, Demetrius, Catherine) |
| **Hieromartyr** | A martyr who was a priest or bishop |
| **Venerable** | A monk or nun of holy life (Greek *Hosios*, Slavonic *Prepodobny*) |
| **Venerable-martyr** | A martyred monk or nun |
| **New Martyr** | A martyr of recent centuries: under Ottoman rule, or the Soviet persecution |
| **Confessor** | Suffered for the faith but was not put to death |
| **Hierarch** | A saintly bishop (Basil the Great, Nicholas of Myra) |
| **Righteous** | A holy person who lived "in the world": the Old Testament righteous, holy lay people and married priests (John of Kronstadt) |
| **Forefathers** | The ancestors of Christ and the righteous of the Old Testament, from Adam and Eve on, kept together on the Sunday of the Holy Forefathers |
| **Unmercenary** | A physician who healed without payment (Cosmas and Damian, Panteleimon) |
| **Fool-for-Christ** | Hid holiness behind seeming madness (Xenia of Petersburg, Basil of Moscow) |
| **Passion-bearer** | Accepted a violent death in the spirit of Christ (Boris and Gleb, the Royal Martyrs) |
| **Synaxarion** | The book of the saints' lives, read at Matins day by day |
| **Troparion / Kontakion** | The two short hymns sung for a saint or feast |
| **Tone** | One of the eight melodies of Byzantine chant; the week's tone changes every Sunday |
| **Typikon signs** | The rank of a day's service: {rank6} great feast, {rank5} vigil, {rank4} polyeleos, {rank3} doxology, {rank2} six stichera; {fast} a fast day |
| **Synaxis** | A gathering in honour of a saint or of many saints together |
| **Translation / Uncovering of relics** | Feasts of moving, or finding, a saint's relics |
| **A feast that moves** | Kept on a day counted from Pascha (All Saints) or on the Sunday nearest a date (the Holy Forefathers, December 11 to 17), so its date changes from year to year; Focus gives the next one |
| **New / Old Calendar** | Churches on the Revised Julian (New) calendar keep fixed feasts on the civil date; Old Calendar (Julian) churches keep them 13 days later |
"""


WINDOW_HELP = """\
## This window

saintd draws this window itself (saintd.exe, or `saintd --window`): the screens and keys are the
ones of the terminal, and the window adds these.

| Key | What it does |
|---|---|
| **Ctrl+=**  **Ctrl+-** (or **Ctrl** and the wheel) | Larger / smaller text |
| **Ctrl+0** | The usual text size |
| **F11** | Full screen (again: back to the window) |
| **Ctrl+V** or **Shift+Insert** | Paste (into the search box and the other fields) |

Closing the window quits saintd, as **Ctrl+Q** does. Its size, place and text size are kept for next time.

"""


WEB_HELP = """\
## The web window

A web page opens in a window inside saintd, where **w3m** shows it, pictures and all, so you
never leave saintd. Its keys go to w3m, but **F1–F4**, **Ctrl+B** and **Ctrl+Q** do what they do
everywhere (**F1–F4** close the window first). The mouse works too: click a link to follow it,
scroll with the wheel, right-click for w3m's menu.

| Key | What it does |
|---|---|
| **Esc** or **Q** | Close the window (**Esc** first closes w3m's menu, or drops a question w3m asks) |
| **Tab** / **Shift+Tab** | Next / previous link |
| **Enter** | Follow the link under the cursor |
| **B** | Back to the page before |
| **U** | Go to another address |
| **/** | Find on the page (**n** the next match) |
| **R** | Load the page again |
| **M** | Open the page in your web browser (or click *Web browser* at the top) |
| **H** | w3m's help, with all of its keys |
| **{updown} PgUp PgDn Space** | Scroll |

**Settings → Display & Pictures** chooses whether pages open here, whether they are put into
English and whether their pictures show. A page in another language is put into English by the
translator under **Settings → Translation**: the top of the page says so and links the original,
and a long page comes again by itself once all of it is in English.{w3m_missing}

"""


def help_text(g: dict) -> str:
    """The help, drawn with the symbols in use (Unicode or Plain ASCII), with the window's
    own keys when saintd runs in its window, and the credits at the end."""
    keys_ = ("arrows", "updown", "right", "saved", "prev", "next", "rank6", "rank5", "rank4", "rank3", "rank2", "fast")
    if system.PROGRAM:                      # saintd.exe: Piper cannot be added to it
        engines = ("the voices of Windows or eSpeak NG (Piper's natural voices need saintd installed with "
                   "install.ps1)")
    else:
        engines = "Piper's natural voices (downloaded once,\nthen offline), " + system.pick(
            "RHVoice, SVOX Pico, eSpeak NG, Speech Dispatcher or Festival", "the voices of macOS or eSpeak NG",
            "the voices of Windows or eSpeak NG")
    from .. import browse, webterm
    if webterm.UNIX and not system.PROGRAM:             # the web window: w3m inside saintd
        pages = ("A page (from the list, or a link you click) opens in the **web window** (see below) when\n"
                 "w3m is installed and the page can be read without JavaScript. Any other page opens in your\n"
                 "web browser, as every page does when **Settings → Display & Pictures** says so.")
    else:
        pages = "A page (from the list, or a link you click) opens in your web browser."
    text = HELP.format(engines=engines, pages=pages, **{k: g[k] for k in keys_})
    if webterm.UNIX and not system.PROGRAM:
        if not browse.w3m():
            missing = system.pick("\n\nw3m is not installed yet: `sudo apt install w3m` (or run install.sh again).",
                                  "\n\nw3m is not installed yet: `brew install w3m` (or run install.sh again).", "")
        elif not webterm.w3m_pictures():
            missing = ("\n\nThis w3m was built without pictures (Homebrew's is), so a picture's name shows in its "
                       "place.")
        else:
            missing = ""
        web = WEB_HELP.format(updown=g["updown"], w3m_missing=missing)
        text = text.replace("## Reading aloud", web + "## Reading aloud", 1)
    if term.in_window():
        text = text.replace("## Words you will meet", WINDOW_HELP + "## Words you will meet", 1)
    return text + "\n" + CREDITS


# The keys that work everywhere, for the windows that only show something (Help, the
# readings, the icon view): a dialog doesn't pass its keys on to the app's own bindings.
# The reading keys leave the window open; / closes it for the search box.
VIEW_KEYS = [
    Binding("slash", "app.search_box", show=False),
    Binding(keys("p"), "app.listen", show=False),
    Binding(keys("x"), "app.stop_reading", show=False),
    Binding("comma,less_than_sign", "app.read_skip(-1)", show=False),
    Binding("full_stop,greater_than_sign", "app.read_skip(1)", show=False),
    Binding("plus,equals_sign", "app.read_speed(1)", show=False),
    Binding("minus", "app.read_speed(-1)", show=False),
]


class DialogViewer(MarkdownViewer):
    """The viewer of the Help and the readings: a link opens as Focus's do (in the web window or the
    web browser). A plain MarkdownViewer would also try to open it as a file of its own, and the
    missing file stopped saintd (a click on orthocal.info under the readings did)."""

    def __init__(self, markdown: str, *, id: str) -> None:
        super().__init__(markdown, id=id, show_table_of_contents=False, open_links=False)

    async def _on_markdown_link_clicked(self, message: Markdown.LinkClicked) -> None:
        message.prevent_default()           # skip MarkdownViewer.go()
        message.stop()
        if message.href.startswith(("http://", "https://")):
            self.app.open_page(message.href)


class HelpScreen(ModalScreen):
    BINDINGS = [Binding("escape", "dismiss", show=False), Binding("question_mark", "dismiss", show=False),
                Binding(keys("q"), "dismiss", show=False), Binding("f1", "dismiss", show=False), *VIEW_KEYS]

    def compose(self) -> ComposeResult:
        with Vertical(id="help-box"):
            yield DialogViewer(help_text(glyphs(self.app)), id="help-text")
            yield Static("Esc, ? or Q closes this window", classes="hint", id="help-close")

    def on_mount(self) -> None:
        self.query_one("#help-text").document.focus()

    def action_dismiss(self, result=None) -> None:
        self.dismiss(result)


class ReadingsScreen(ModalScreen):
    """The day's Epistle and Gospel (and any other readings) with their text."""

    BINDINGS = [Binding("escape", "dismiss", show=False), Binding(keys("q", "s"), "dismiss", show=False),
                Binding("question_mark", "app.help", show=False), *VIEW_KEYS]

    def __init__(self, day: dt.date, data: dict) -> None:
        super().__init__()
        self.day, self.data = day, data

    def compose(self) -> ComposeResult:
        with Vertical(id="readings-box"):
            yield DialogViewer(self._markdown(), id="readings-text")
            g = glyphs(self.app)
            yield Static(f"Esc, S or Q closes this window {g['sep']} {g['updown']} PgUp PgDn scroll",
                         classes="hint", id="readings-close")

    def on_mount(self) -> None:
        self.query_one("#readings-text").document.focus()

    def _markdown(self) -> str:
        d, data = self.day, self.data
        out = [f"# Scripture for {WEEKDAYS[d.weekday()]}, {d.day} {MONTHS[d.month - 1]} {d.year}", ""]
        titles = [t for t in (data.get("titles") or []) if t]
        if titles:
            out.append(f"*{' · '.join(titles)}*")
            out.append("")
        readings = data.get("readings") or []
        if not readings:
            out.append("The calendar gives no Scripture readings for this day.")
        for r in readings:
            label = r.get("source") or "Reading"
            desc = f" ({r['description']})" if r.get("description") else ""
            out.append(f"## {label} — {r.get('display', '')}{desc}")
            out.append("")
            verses = r.get("passage") or []
            line = []
            for v in verses:
                txt = (v.get("content") or "").strip()
                if not txt:
                    continue
                if v.get("paragraph_start") and line:
                    out.append(" ".join(line))
                    out.append("")
                    line = []
                line.append(f"**{v.get('verse', '')}** {txt}")
            if line:
                out.append(" ".join(line))
            out.append("")
        out.append("---")
        out.append("*Readings as appointed in the Orthodox Church in America's calendar, from orthocal.info "
                   "(the King James Version and other public-domain translations).*")
        return "\n".join(out)

    def action_dismiss(self, result=None) -> None:
        self.dismiss(result)


class ConfirmWipe(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "cancel", show=False)]

    def compose(self) -> ComposeResult:
        with Vertical(id="confirm"):
            yield Static("Delete the whole local directory, lives, articles, saved saints and caches?\n"
                         "Your settings are kept. You can rebuild at any time.", id="confirm-text")
            with Horizontal(classes="btn-row"):
                yield Button("Delete everything", id="yes", variant="error")
                yield Button("Cancel", id="no", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#no", Button).focus()

    def on_button_pressed(self, ev: Button.Pressed) -> None:
        self.dismiss(ev.button.id == "yes")

    def action_cancel(self) -> None:
        self.dismiss(False)


class WebPages(ModalScreen):
    """O in Focus: the saint's pages on the web. Dismissed with the address chosen, or None."""

    BINDINGS = [Binding("escape", "close", show=False), Binding(keys("q", "o"), "close", show=False),
                Binding("question_mark", "app.help", show=False), *VIEW_KEYS]

    def __init__(self, saint: str, pages: list[tuple[str, str]], opener: str = "browser") -> None:
        super().__init__()
        self.saint = saint
        self.pages = pages
        self.opener = opener

    def compose(self) -> ComposeResult:
        from rich.text import Text
        from textual.widgets import OptionList
        from textual.widgets.option_list import Option

        from ..browse import short
        how = ("Enter opens it in the web window, w3m inside saintd (Esc or q closes it); a page that needs "
               "JavaScript opens in your web browser." if self.opener == "w3m" else
               "Enter opens it in your web browser.")
        with Vertical(id="web-box"):
            yield Static("WEB PAGES", id="web-title")
            yield Static(f"{self.saint}: choose a page. {how}", id="web-text")
            opts = []
            for i, (label, url) in enumerate(self.pages):
                t = Text()
                t.append(label, style="bold")
                t.append("\n" + short(url, 76), style="dim")
                opts.append(Option(t, id=str(i)))
            yield OptionList(*opts, id="web-list")
            with Horizontal(classes="btn-row"):
                yield Button("Open", id="web-open", variant="primary")
                yield Button("Close", id="web-close")

    def on_mount(self) -> None:
        from textual.widgets import OptionList
        ol = self.query_one("#web-list", OptionList)
        ol.highlighted = 0 if ol.option_count else None
        ol.focus()

    def on_option_list_option_selected(self, ev) -> None:
        self.dismiss(self.pages[int(ev.option.id)][1])

    def on_button_pressed(self, ev: Button.Pressed) -> None:
        from textual.widgets import OptionList
        if ev.button.id == "web-open":
            ol = self.query_one("#web-list", OptionList)
            if ol.highlighted is not None:
                self.dismiss(self.pages[ol.highlighted][1])
                return
        self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)


class WebWindow(ModalScreen):
    """A web page in w3m, in a window inside saintd (the web window). Esc, or q in w3m,
    closes it; every other key but F1-F4, Ctrl+B and Ctrl+Q goes to w3m, and so does the
    mouse. Dismissed with None, or with why w3m did not start."""

    BINDINGS = [Binding("escape", "close", show=False)]

    def __init__(self, url: str, start: str, *, pictures: bool, english: bool) -> None:
        super().__init__()
        self.url = url                  # the page's own address
        self.start = start              # what w3m opens: the page, or saintd's English copy of it
        self.pictures = pictures
        self.english = english
        self.state = ""                 # how far the English has come, for the title bar

    def compose(self) -> ComposeResult:
        from ..webterm import TermView
        with Vertical(id="ww-box"):
            with Horizontal(id="ww-top"):
                yield Static(id="ww-title")
                yield Static(id="ww-actions")
            yield TermView(self._command, id="ww-term")
            yield Static(id="ww-keys", classes="hint")

    def _command(self, cols: int, rows: int, cell: tuple[int, int]):
        from ..webterm import browser_command, w3m_command
        return w3m_command(self.start, cols, rows, cell, pictures=self.pictures, browser_cmd=browser_command())

    def on_mount(self) -> None:
        self._titles()
        self.call_after_refresh(self._titles)
        self.query_one("#ww-term").focus()
        status = getattr(self.app, "w_status", None)
        if status is not None:
            status.set_web(True)

    def on_resize(self) -> None:
        self.call_after_refresh(self._titles)

    def _titles(self) -> None:
        from rich.text import Text

        from ..browse import short
        g = glyphs(self.app)
        sep = f" {g['sep']} "
        box = self.query_one("#ww-box").size.width or min(self.size.width, max(78, self.size.width * 96 // 100))
        width = max(20, box - 4)                # inside the border, with a space at each end
        actions = Text.assemble(("Web browser", "underline"), sep, ("Close", "underline"))
        try:
            actions = Text.from_markup(f"[@click=screen.browser]Web browser[/]{sep}[@click=screen.close]Close[/]")
        except Exception:
            pass
        self.query_one("#ww-actions", Static).update(actions)
        state = f"{sep}{self.state}" if self.state else ""
        room = max(10, width - len(actions.plain) - len("WEB PAGE  ") - len(state) - 2)
        title = Text.assemble(("WEB PAGE  ", "bold"), short(self.url, room), (state, "italic"))
        self.query_one("#ww-title", Static).update(title)
        hints = [
            ["Esc or q closes", "Tab next link", "Enter follows it", "B back", "U another address", "/ find",
             "M your web browser", "H w3m's keys"],
            ["Esc or q closes", "Tab link", "Enter follow", "B back", "U address", "/ find", "M web browser",
             "H keys"],
            ["Esc closes", "Tab link", "Enter follow", "B back", "U address", "M web browser", "H keys"],
            ["Esc closes", "Tab link", "Enter follow", "B back", "U address", "H keys"],
            ["Esc closes", "Tab link", "Enter follow", "B back", "H keys"],
        ]
        line = next((sep.join(h) for h in hints if len(sep.join(h)) <= width), sep.join(hints[-1]))
        self.query_one("#ww-keys", Static).update(line)

    def english_news(self, event: str, key, share: int, error: str, partial: bool) -> None:
        """From the English pages: a page was sent to w3m ("page", with how it went), its English
        has come further ("progress") or is finished ("done": w3m loads it again if it had only
        part of it)."""
        import time

        from ..webterm import TermView
        gate = getattr(self.app, "web_gate", None)
        if gate is None or key != gate.last_page:
            return                          # not the page on the screen
        if event == "page":
            self.url = key[0]
            self.state = {"english": "", "original": "the original", "done": "in English",
                          "working": f"putting it into English {share}%", "off": "the translator is off",
                          "quota": "partly in English (quota used up)"}.get(error, "partly in English")
        elif key[1]:
            return
        elif event == "progress":
            self.state = f"putting it into English {share}%"
        elif error in ("", "quota"):
            self.state = "in English" if not error else "partly in English (quota used up)"
            view = self.query_one(TermView)
            if not partial:
                pass
            elif not view.prompt_open() and time.monotonic() - view.last_key > 1.5:
                view.send("R")              # w3m loads the page again (and keeps its place)
            else:
                self.state += f" {glyphs(self.app)['sep']} R shows all of it"
        else:
            self.state = ""
        self._titles()

    def on_term_view_exited(self, message) -> None:
        self.dismiss(message.error or None)

    def on_term_view_close_asked(self) -> None:
        self.action_close()

    def on_click(self) -> None:
        from ..webterm import TermView
        self.query_one(TermView).focus()

    def action_browser(self) -> None:
        from ..webterm import TermView
        view = self.query_one(TermView)
        if not view.prompt_open():
            view.send("M")                  # w3m's M: the page it shows, in the web browser
        view.focus()

    def action_close(self) -> None:
        self.dismiss(None)

    def on_unmount(self) -> None:
        from .. import webterm
        status = getattr(self.app, "w_status", None)
        if status is not None and not any(isinstance(s, WebWindow) and s is not self for s in self.app.screen_stack):
            status.set_web(False)
        gate = getattr(self.app, "web_gate", None)
        if gate is not None and gate.listener is not None:
            gate.listener = None
        driver = getattr(self.app, "_driver", None)
        if driver is not None and not self.app.is_headless:
            webterm.forget_pictures(driver.write)


class VoicePicker(ModalScreen):
    """The first time something is read aloud with Piper installed but no voice
    yet: choose a natural voice to download (once), or use the system voice.
    Dismissed with the voice downloaded, None for the system voice, "" for Not now."""

    BINDINGS = [Binding("escape", "cancel", show=False)]
    SUGGESTED = 6

    def compose(self) -> ComposeResult:
        from rich.text import Text
        from textual.widgets import OptionList, ProgressBar
        from textual.widgets.option_list import Option

        from .. import tts
        piper = tts.ENGINES["piper"]
        voices = [v for v in piper.voices() if not v.installed
                  and v.licence in (tts.PUBLIC_DOMAIN, tts.CC0)][: self.SUGGESTED]      # the free ones
        with Vertical(id="voice-box"):
            yield Static("CHOOSE A READING VOICE", id="voice-title")
            yield Static("Saint Directory can read the lives of the saints aloud. Piper's natural voices are "
                         "downloaded once (60–115 MB) and then work without the internet. These are in the public "
                         "domain; Settings → Voice & Reading aloud has more, each with its licence, and there you "
                         "can change the voice, the speed or the engine any time.", id="voice-text")
            opts = []
            for v in voices:
                t = Text()
                t.append(v.label.split(" — ")[0], style="bold")
                t.append(f" — {v.note}")
                if v.licence:
                    t.append(f" — {v.licence}", style="italic")
                t.append(f"   {v.size / 1e6:.0f} MB", style="dim")
                opts.append(Option(t, id=v.id))
            yield OptionList(*opts, id="voice-list")
            yield ProgressBar(id="voice-progress", total=100, show_eta=False)
            yield Static("", id="voice-status", classes="hint")
            with Horizontal(classes="btn-row"):
                yield Button("Download and read", id="voice-get", variant="primary")
                yield Button("Use the system voice", id="voice-system")
                yield Button("Not now", id="voice-cancel")

    def on_mount(self) -> None:
        from textual.widgets import OptionList, ProgressBar
        ol = self.query_one("#voice-list", OptionList)
        ol.highlighted = 0 if ol.option_count else None
        ol.focus()
        self.query_one("#voice-progress", ProgressBar).display = False
        self._stop = None

    def on_option_list_option_selected(self, ev) -> None:
        self._download(ev.option.id)

    def on_button_pressed(self, ev: Button.Pressed) -> None:
        from textual.widgets import OptionList
        if ev.button.id == "voice-get":
            ol = self.query_one("#voice-list", OptionList)
            if ol.highlighted is not None:
                self._download(ol.get_option_at_index(ol.highlighted).id)
        elif ev.button.id == "voice-system":
            self._cancel_download()
            self.dismiss(None)
        else:
            self.action_cancel()

    def _download(self, key: str | None) -> None:
        import threading

        from textual.widgets import ProgressBar
        if not key or self._stop is not None:
            return
        self._stop = threading.Event()
        bar = self.query_one("#voice-progress", ProgressBar)
        bar.display = True
        bar.update(total=100, progress=0)
        self.query_one("#voice-status", Static).update(f"Downloading {key}…")
        self.query_one("#voice-get", Button).disabled = True
        self._fetch(key, self._stop)

    def _fetch(self, key: str, stop) -> None:
        import threading

        from .. import tts

        def run() -> None:
            def progress(done: int, total: int) -> None:
                try:
                    self.app.call_from_thread(self._progress, done, total)
                except Exception:
                    pass
            try:
                tts.download_piper_voice(key, progress, stop, catalog=tts.piper_catalog())
                ok, msg = True, ""
            except Exception as e:
                ok, msg = False, str(e)
            try:
                self.app.call_from_thread(self._fetched, key, ok, msg)
            except Exception:
                pass
        threading.Thread(target=run, name="saintd-voice-download", daemon=True).start()

    def _progress(self, done: int, total: int) -> None:
        from textual.widgets import ProgressBar
        self.query_one("#voice-progress", ProgressBar).update(total=max(1, total), progress=done)
        self.query_one("#voice-status", Static).update(f"Downloading… {done / 1e6:.0f} of {total / 1e6:.0f} MB")

    def _fetched(self, key: str, ok: bool, msg: str) -> None:
        stop, self._stop = self._stop, None
        if stop is not None and stop.is_set():
            return
        if ok:
            self.dismiss(key)
            return
        self.query_one("#voice-get", Button).disabled = False
        self.query_one("#voice-status", Static).update(f"The download failed: {msg}. Try again, or use the "
                                                       f"system voice.")

    def _cancel_download(self) -> None:
        if self._stop is not None:
            self._stop.set()
            self._stop = None

    def action_cancel(self) -> None:
        self._cancel_download()
        self.dismiss("")


class IconView(ModalScreen):
    """The saint's icon as large as the window allows (in its gilded frame wherever
    pictures are shown), with the troparion and kontakion beside it."""

    BINDINGS = [Binding("escape", "dismiss", show=False), Binding(keys("v", "q"), "dismiss", show=False),
                Binding("question_mark", "app.help", show=False), *VIEW_KEYS]

    def __init__(self, sid: int) -> None:
        super().__init__()
        self.sid = sid

    def compose(self) -> ComposeResult:
        from ..graphics import Headpiece, SaintIcon
        from textual.containers import VerticalScroll
        with Horizontal(id="iv-box"):
            yield SaintIcon(id="iv-icon")
            with VerticalScroll(id="iv-side"):
                yield Headpiece(id="iv-cross")            # the cross above the hymns
                yield Static(id="iv-text")
        yield Static(f"Esc, V or Q closes {glyphs(self.app)['sep']} P listens", id="iv-close", classes="hint")

    def on_mount(self) -> None:
        from rich.text import Text

        from .. import narration as N
        from ..db import hymns_of
        from ..graphics import SaintIcon
        from .common import short_name
        ctx = self.app.ctx
        s = ctx.db.get_saint(self.sid)
        if not s:
            self.dismiss()
            return
        g = glyphs(self.app)
        info = ctx.articles.summary(s)
        theme = self.app.current_theme
        t = Text()
        t.append(info["name"] + "\n", style=f"bold {theme.primary}")
        if info["subtitle"]:
            t.append(info["subtitle"] + "\n", style="italic")
        facts = [x for x in (info["lived"], info["where"], ", ".join(info["kinds"])) if x]
        if facts:
            t.append(f" {g['sep']} ".join(facts) + "\n", style="dim")
        hymns = hymns_of(ctx.db.stories(self.sid))
        for h in hymns:
            t.append(f"\n{g['hymn']} {N.hymn_heading(h).upper()}\n", style=f"bold {theme.secondary}")
            for line in [p.strip() for p in h["html"].replace("//", "/").split("/") if p.strip()]:
                t.append(line + "\n", style="italic")
        if not hymns:
            t.append("\nThe troparion and kontakion appear here once the Holy Trinity calendar or the Ispovednik "
                     "calendar has them (open the saint in Focus while online).", style="dim italic")
        if info["icon_credit"]:
            t.append(f"\n\nIcon: {info['icon_credit']}", style="dim italic")
        self.query_one("#iv-text", Static).update(t)
        icon = self.query_one("#iv-icon", SaintIcon)
        mode = self.app.graphics_mode
        icon.show(ctx.articles.icon_path(s) if ctx.cfg["show_icons"] else None,
                  initial=(short_name(s) or s["name"])[:1].upper(), mode=mode, label=short_name(s))
        self.query_one("#iv-side").focus()

    def on_click(self, event) -> None:
        if getattr(event, "widget", None) is not None and event.widget.id == "iv-icon":
            self.dismiss()

    def action_dismiss(self, result=None) -> None:
        self.dismiss(result)


class AskContact(ModalScreen):
    """First-run question: a contact for Wikimedia's User-Agent policy."""

    BINDINGS = [Binding("escape", "skip", show=False)]

    def compose(self) -> ComposeResult:
        with Vertical(id="ask"):
            yield Static("WELCOME TO SAINT DIRECTORY", id="ask-title")
            yield Static(
                "Saint Directory reads the Orthodox calendar right away, then looks each saint up on "
                "Wikidata and Wikipedia for dates, birthplaces, icons and full histories.\n\n"
                "Wikimedia asks apps to say who is using them. With a contact address the lookups can run "
                "about 15× faster (around 150 a minute instead of 10).", id="ask-text")
            yield Input(placeholder="your e-mail or web address (optional)", id="ask-input")
            yield Static("It is sent only to Wikimedia, inside the User-Agent header of each request. "
                         "You can change it any time in Settings → Network.", classes="hint")
            with Horizontal(classes="btn-row"):
                yield Button("Save", id="ask-save", variant="primary")
                yield Button("Skip", id="ask-skip")

    def on_mount(self) -> None:
        self.query_one("#ask-input", Input).focus()

    def on_input_submitted(self, ev: Input.Submitted) -> None:
        self.dismiss(ev.value.strip() or None)

    def on_button_pressed(self, ev: Button.Pressed) -> None:
        if ev.button.id == "ask-save":
            self.dismiss(self.query_one("#ask-input", Input).value.strip() or None)
        else:
            self.dismiss(None)

    def action_skip(self) -> None:
        self.dismiss(None)
