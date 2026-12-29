# ☦ Saint Directory (`saintd`)

A retro, earthy terminal guide to the saints of the Eastern Orthodox Church, for Linux, macOS and Windows.

saintd builds a local directory of **about 9,000 saints and groups** from free public sources and opens each one like
a page of the Synaxarion: **icon**, **Life**, **troparion and kontakion**, **history**, the feast days on the New and
Old Calendars and the saints who share them, all of which it can **read aloud**. **Home** is a Church calendar
dashboard with each day's typikon sign, fast, readings and saints. Everything is in English, translated where needed.
Icons are true images in a gilded kiot where the terminal can show them (Kitty, Ghostty, iTerm2, WezTerm, Konsole,
foot, xterm and more) and coloured blocks elsewhere. On Windows, **saintd.exe** runs in a window of its own, with
nothing to install.

```
F1 Home  F2 Search  F3 Focus  F4 Settings  P listen  ? Help  / search box  Esc tab column  ^B build  ^Q quit
```

| Home | Search |
|---|---|
| ![Home](docs/home.png) | ![Search](docs/search.png) |
| **Focus** (as drawn in Kitty and Ghostty) | **Reading aloud** |
| ![Focus](docs/focus.png) | ![Reading aloud](docs/reading.png) |
| **The icon view (V)** | **Settings** |
| ![Icon view](docs/iconview.png) | ![Settings](docs/settings.png) |

## What's new in 2.11.1

- **The right feast day.** For a saint with several, Search showed the first one of the year, even if that was only
  the day the relics were moved: January 27 for St John Chrysostom. Search and Focus now begin with the main feast,
  November 13.
- **One page each** for some 230 more saints and groups who still had two or more, because the calendars tell of them
  in other words or on other days: the Prophet Moses, St Catherine, the Twelve Apostles, John Kochurov.
- **Clearer names.** Saints whose name was spelled out from the Russian go by their usual English one (Gregory of
  Tours, no longer "Gregory, Bishop Tursky"), and Search finds a saint by the name in each calendar. Companies of
  martyrs are named with everyone in them, and no name ends halfway or repeats a calendar's misprint.
- **A truer list.** Saints who stood hidden among the feasts and icons, such as St Shenoute, are in it; more church
  dates, such as Pascha and Pentecost from the Russian calendar, are not; over a hundred women are no longer taken for
  men, and the Prophets Moses and Elijah no longer stand under Turkey.
- For all this, 2.11.1 files your directory anew once, in the background at its first start. Your saved saints stay.
- Focus no longer says "Looking for an icon…" when the icon is already there.

## What's new in 2.11.0

- **165 more saints**, which none of the calendars lists, from two open collections, [Cloud of
  Witnesses](https://orthodoxsaintfinder.com/) and [hagioi](https://hagioi.app/en/), each with a short life: 74 of the
  Old Testament, from Adam and Eve to Esther, Desert Fathers, and saints and New Martyrs of Greece, the Balkans and
  Asia Minor.
- **Feasts that move.** Saints kept on a day counted from Pascha, or on the Sunday nearest a date, such as the Sunday
  of the Holy Forefathers, stand on Home on the right day of each year, and Focus gives the next one.
- **Each saint once, and on a page of their own.** Saints of the same name no longer share a page (Gregory the
  Theologian stood under his father, John Kochurov under John the Russian), and some 1,400 saints and groups that had
  two pages or more have one. So the directory is smaller, about 9,000 saints and groups, and holds more saints.
- Names that Wikipedia's calendar gives in a list below another line are read too; church dedications and councils are
  feasts, not saints; and centuries before Christ are shown as such.
- At its first start 2.11 files your directory anew in the background, in a few minutes. Your saved saints stay, and
  so does what was looked up about each saint.
- Quitting in the first seconds after the start no longer ends with an error now and then.

Earlier: **2.10** web pages in English, in [a window inside saintd](docs/webwindow.png), and [a list of everything
saintd uses](#what-saintd-uses), which the installer offers to add; **2.9** the saint's pages on the web, less kept
from other sites, public-domain voices first and new screenshots; **2.8.3** the gilded kiot credited; **2.8.2**
credits in the Help and here, and the licences of everything inside saintd.exe; **2.8.1** every key, button and
setting checked against the Help, the status bar and this README; **2.8** the Ispovednik calendar, and clearer English
names from the Russian calendars; **2.7** the best pictures in every terminal, and truer colours; **2.6** saintd.exe
and `saintd --window`; **2.5** macOS and Windows; **2.4** more saints, from Wikidata; **2.3** the eagle of the Church
of Greece and the gilded kiot.

## Install

You need **Python 3.10+** and `git` ([saintd.exe](#the-windows-program-saintdexe) needs neither). No git? Use **Code →
Download ZIP** on this page and run the installer from the unzipped folder.

### Linux and macOS

Once: on Debian, Ubuntu or Linux Mint (Debian 12, Ubuntu 22.04, Mint 21 or newer) `sudo apt install git pipx
python3-venv`; on macOS, whose own Python is too old, `brew install python pipx` with [Homebrew](https://brew.sh) (or
Python from [python.org](https://www.python.org/downloads/); `git` comes with Apple's command-line tools, which macOS
offers to install). Then run `pipx ensurepath`, open a new terminal, and:

```bash
git clone https://github.com/BravoDeltaThr33/saintd.git
cd saintd
./install.sh
saintd
```

### What saintd uses

saintd itself needs only Python; these make all of it work. `./install.sh` adds Piper and offers w3m, w3m-img, an
audio player and tkinter where they are missing (on macOS, w3m), and eSpeak NG if Piper could not be added. The last
three are up to you.

| Program | What saintd uses it for | Debian, Ubuntu, Mint | macOS |
|---|---|---|---|
| **w3m** | The web window: web pages inside saintd | `sudo apt install w3m` | `brew install w3m` (built without pictures: the web window shows their names) |
| **w3m-img** | Pictures in w3m when you run it on its own (in the web window saintd draws them) | `sudo apt install w3m-img` | – |
| **Piper** | Natural voices for [reading aloud](#reading-aloud) | The installers add it; or `pipx inject saint-directory piper-tts` | The same |
| **An audio player** | Plays the voices: `pw-play`, `paplay`, `aplay`, `ffplay`, `mpv` or `play` | `sudo apt install pipewire-bin` | Comes with macOS |
| **tkinter** | `saintd --window`: saintd in a window of its own | `sudo apt install python3-tk` | `brew install python-tk` |
| **eSpeak NG** | A light voice where Piper can't run ([other engines](#reading-aloud)) | `sudo apt install espeak-ng` | `brew install espeak-ng` (macOS has voices of its own) |
| **Kitty** 0.28+ or **Ghostty** | Icons and web pictures as true images ([other terminals](#pictures-in-your-terminal) show colour blocks or Sixel) | `sudo apt install kitty` (Ubuntu 24.04, Mint 22, Debian 13 or newer, else [its installer](https://sw.kovidgoyal.net/kitty/binary/)); [Ghostty](https://ghostty.org/docs/install/binary) | `brew install --cask kitty` (or `ghostty`) |
| **A web browser** | Pages that need JavaScript, and **M** in the web window | Any | Any |
| **Ollama** | [Translation](#where-the-information-comes-from) on your own computer, unlimited and offline, instead of an online translator | `curl -fsSL https://ollama.com/install.sh \| sh`, then `ollama pull qwen3:8b` | [The app](https://ollama.com/download), then `ollama pull qwen3:8b` |

Elsewhere the installer uses the system's own names: Fedora `sudo dnf install w3m w3m-img pipewire-utils
python3-tkinter espeak-ng`, Arch `sudo pacman -S w3m imlib2 pipewire tk espeak-ng`, openSUSE `sudo zypper install w3m
w3m-inline-image pipewire-tools python3-tk espeak-ng`. On Windows saintd uses Windows' own voices and sound, and opens
web pages in your web browser.

### The Windows program (saintd.exe)

One file for Windows 10 and 11, nothing to install, saintd in a window of its own:

1. Download **saintd.exe** under **Assets** in the [latest
   release](https://github.com/BravoDeltaThr33/saintd/releases/latest).
2. Put it anywhere and double-click it. The first start takes a few seconds while it unpacks itself.
3. If Windows says **"Windows protected your PC"**, click **More info**, then **Run anyway**.

It shares the directory and settings with an installed saintd and reads aloud with the Windows voices (Piper's natural
voices need saintd installed as below). To update, download the new saintd.exe over the old one; to remove it, delete
it (and [its folders](#where-saintd-keeps-its-files)). Each release gives its SHA-256 in `saintd.exe.sha256`, and the
licences of everything inside it in `THIRD-PARTY-NOTICES.txt`.

### Windows

In **Windows Terminal** (from the Microsoft Store on Windows 10), install Python and Git once with `winget install
Python.Python.3.13 Git.Git`, open a new terminal, and:

```powershell
git clone https://github.com/BravoDeltaThr33/saintd.git
cd saintd
powershell -ExecutionPolicy Bypass -File install.ps1
```

Then open a new terminal and run `saintd` (or `saintd --window`). `-ExecutionPolicy Bypass` lets just this script run.

### What the installers do

`install.sh` and `install.ps1` install with pipx when you have it, otherwise into a private environment in
`~/.local/share/saintd-venv` (Windows: `%USERPROFILE%\.local\share\saintd-venv`) with `saintd` in `~/.local/bin`
(added to your PATH on Windows), and add **Piper** for natural voices. Once you have pipx, the next install uses it
and removes the private environment; `./install.sh --no-pipx` (`install.ps1 -NoPipx`) always uses the private one.

`install.sh` then lists what else saintd can use that this computer lacks (see [What saintd uses](#what-saintd-uses))
and installs it with apt, dnf, pacman, zypper or Homebrew (with `sudo`) if you answer yes. `./install.sh --extras`
installs them without asking, `--no-extras` leaves them out.

### Upgrading and uninstalling

**Upgrade:** run `git pull` in the cloned folder, then the installer again (on Windows, quit saintd first). Your
directory, settings, saved and linked saints and voices are kept.

**Uninstall:** `pipx uninstall saint-directory`, or delete the private environment and `~/.local/bin/saintd` (Windows:
`saintd.exe`). Your directory and settings are kept apart; to delete them too, run `rm -rf ~/.local/share/saintd
~/.config/saintd ~/.cache/saintd` (Windows: delete the `saintd` folders in `%APPDATA%` and `%LOCALAPPDATA%`).

## First run

1. **The directory builds itself**: a few minutes the first time, seconds for later updates. You can use saintd
   meanwhile; Home and Search fill in as it goes.
2. It asks for an optional **contact e-mail or web address**, sent only to Wikimedia in the User-Agent: Wikimedia
   allows about **150 requests a minute** with contact details and **10** without. **Esc** skips it; **Settings →
   Network** changes it.
3. Then saints are **linked to Wikidata in the background** (dates, birthplaces, pictures, articles); opening one in
   Focus links it at once.

## The tabs

The **tab column** has the cursor at start: **Tab / Shift+Tab** (or ↑ ↓) move between tabs, **Enter** (or →) steps
into the page and **Esc** comes back; the open page's own keys (T, N, [ ], …) work there too. **F1–F4** open a tab
from anywhere. The layout adapts from 80×24 up: below 180 columns or 44 rows the tabs run in a strip under the title
bar (**← →** move, **↓** steps in) and the status bar shows as many of the page's keys as fit.

- **Home:** a month with each day's typikon sign (⊕ great feast, ✠ vigil, ✚ polyeleos, ≈ doxology, ∽ six stichera, •
  fast day) and Old Calendar date; the day's feasts, tone, fast, season, vestment colour and readings; the week and
  the feasts and fasts ahead (Pascha is worked out on your computer); the day's saints (century, place, ✦ life, ♪
  hymns); a Saint of the Day; the Gospel and Epistle in full. From 120×30 it fills the window in three columns.
- **Search:** by name or part of one, in any alphabet or spelling (*Серафим* or *Σεραφείμ* finds Seraphim,
  *athanasios* Athanasius, *cyril* Kirill), with filters for feast month or day, gender, century, country, kind
  (Martyr, Hieromartyr, Monastic, Hierarch, Royal, Fool-for-Christ, Unmercenary…) and saved saints. A saint whose
  feast moves is found by its date this year. The *Feast* column has the feast of the day or month you chose, or
  else the saint's main one. ✦ marks a Life or article, ★ a saved saint; wide terminals show a preview beside the
  results.
- **Focus:** one saint: a header card with the icon and every fact, then the Life, Hymns, History (translated if
  needed), commemorations, the saints who share the day (click to open) and every source with its licence; **O**
  opens the saint's pages on the web. Wide terminals put the hymns, feast days and sources beside the Life.
- **Settings:** colour scheme and symbols, pictures and web pages, reading aloud and voices, New/Old Calendar,
  sources, translator, network contact and timeout, directory maintenance (build, link, pause, retry, clear caches,
  delete) and information about every source.

## Keys

Letter keys work in either case, Ctrl keys with or without Shift, and the mouse too: click tabs, buttons, days and
saints, and scroll with the wheel. **?** shows every key in the app, with a glossary of Orthodox terms and the
credits ([screenshot](docs/help.png)).

| Where | Keys |
|---|---|
| Everywhere | **F1–F4** Home, Search, Focus, Settings · **/** search box · **?** Help (**?**, **Esc** or **Q** closes it) · **Esc** tab column · **Ctrl+B** build or update the directory · **Ctrl+Q** quit · **P** listen, again to pause or resume · **X** stop reading · **,** **.** (or **<** **>**) previous / next paragraph · **+** **-** faster / slower (0.7×–1.75×) |
| Home | **← → ↑ ↓** move the day and **PgUp / PgDn** the month (on the calendar) · **[ ]** previous / next day, from anywhere on Home · **T** today (or **Home** on the calendar) · **S** the day's Scripture readings in full · **N** a random saint · **P** listen to the day · **C / L / G** cursor to the calendar / the day's saints / the Gospel and Epistle · **Enter** open the highlighted saint (on the calendar: the day's list) · **F** save / unsave the highlighted saint ★ (or the Saint of the Day) |
| Search | **/** or **Ctrl+F** search box (every letter typed there goes into the search) · **↓** or **Enter** to the results, where **Enter** opens a saint in Focus, **F** saves / unsaves it ★ and **P** listens · **Ctrl+R** clear the search and every filter |
| Focus | **↑ ↓ PgUp PgDn Home End** scroll, **Space** one page down · **[ ]** previous / next saint of the list you came from, **B** back to that list, on the same saint · **P** listen: life, hymns and history · **V** the icon as large as the window allows, with the hymns (or click the icon) · **F** save / unsave ★ · **I** show or hide the header card (its facts then move into the article) · **R** refresh from the internet · **T** table of contents · **O** the saint's pages on the web (see below), **Enter** opens one, **Esc** or **Q** closes the list |
| The web window | **Esc** or **Q** close it (**Esc** first closes w3m's menu, or drops a question w3m asks) · **Tab / Shift+Tab** next / previous link · **Enter**, or a click, follows it · **B** back · **U** another address · **/** find, **n** the next · **R** load it again · **M** your web browser (or click *Web browser* at the top) · **H** w3m's help, with all its keys · **↑ ↓ PgUp PgDn Space** scroll · **F1–F4**, **Ctrl+B** and **Ctrl+Q** as everywhere (**F1–F4** close the window first) |
| saintd's own window | **Ctrl+=** / **Ctrl+-** (or Ctrl and the wheel) larger / smaller text, **Ctrl+0** the usual size · **F11** full screen (again: back) · **Ctrl+V** or **Shift+Insert** paste · closing the window quits, as **Ctrl+Q** does; it keeps its size, place and text size |

**Web pages:** **O** in Focus lists the saint's pages (a saint with only one opens it at once). A page, from that list
or a link you click, opens in the **web window**, a window inside saintd where w3m shows it with its pictures, when w3m
is installed and the page can be read without JavaScript. Pages that need scripts open in your web browser, as every
page does on Windows or when you switch the web window off in **Settings → Display & Pictures**, which also chooses
whether pages come in English and show their pictures. The installer offers w3m; or `sudo apt install w3m` (Linux),
`brew install w3m` (macOS).

## Pictures in your terminal

saintd recognises the terminal and its version (from the environment and by asking the terminal) and draws the best
pictures it can show there, as near to Kitty and Ghostty as possible:

| Terminal | Pictures | Notes |
|---|---|---|
| **Kitty** 0.28+, **Ghostty** 1.0+ (Linux, macOS) | True images (Kitty graphics) | The measure: everything as it is meant to look |
| **saintd's own window** (`saintd.exe`, `saintd --window`) | True images, drawn as Kitty draws them | As in Kitty, on Windows too |
| Kitty or Ghostty **inside tmux** 3.3+ | True images (Kitty graphics, through tmux) | saintd turns on `allow-passthrough` for its pane |
| **iTerm2, WezTerm**, Konsole 22.08+, mlterm, Warp, Tabby, mintty, VS Code | True images (iTerm2 inline images) | Full colour. VS Code: turn on `terminal.integrated.enableImages` |
| **foot**, xterm `-ti vt340`, Contour, **Windows Terminal** 1.22+, Konsole 22.04 | True images (Sixel) | 256 colours to each line of text |
| GNOME Terminal, Tilix, Terminator, Xfce Terminal, Ptyxis (VTE 0.62+), Alacritty | Colour blocks in sextants | Six parts to a character |
| Terminal.app, the Windows console, plain xterm, others with 24-bit or 256 colours | Colour blocks in half blocks | Two parts to a character |
| Other terminals inside tmux, screen or Zellij | Colour blocks | Multiplexers pass these images on unreliably |
| Linux console | Off | An ornamental frame with the saint's initial |

The same page in five terminals: [docs/terminals.png](docs/terminals.png). `saintd --terminal` shows what saintd
found, with tips for better pictures.

True images put each icon in a **gilded kiot** (an icon case) made to its shape, give a saint without a picture a
**painted icon blank** (gold leaf, a halo with the initial, the name inscribed), head the hymns with the three-bar
cross, and head the tab column with the **double-headed eagle** of the Church of Greece, painted for the size of your
window. The pictures of web pages in the web window are drawn the same way. Sextant blocks show all of these more
coarsely; half blocks keep the kiot and turn the cross and the eagle into lines of text. The light behind the eagle
[pulses](docs/pulse.png) when you switch tabs and at no other time (with iTerm2 images and Sixel, an eagle too large
to send many times a second stays still).

Choose for yourself in **Settings → Display & Pictures** (Automatic, Kitty, iTerm2 inline images, Sixel, Colour blocks
or Off), or for one run with `SAINTD_GRAPHICS=blocks saintd` (or `kitty`, `iterm`, `sixel`, `off`). Icons are
downloaded only when you open a saint (or it is Saint of the Day) and kept in `~/.cache/saintd/icons`; **Clear icon
cache** in Settings empties it.

## Reading aloud

**P** reads what the page offers: in Focus the saint (name and facts, Life, troparion and kontakion, calendar notes,
history), on Home the day (date and feasts, fast, saints, saint of the day, Epistle and Gospel), in Search the
highlighted saint. It reads on while you change tabs or look at the icon, the readings or the Help, keeping the
paragraph being read highlighted and in view, and a bar above the status line shows its progress, voice and speed,
with buttons for the mouse.

| Engine | Sound | Install |
|---|---|---|
| **Piper** (all) | Natural neural voices, offline. Each voice (60–115 MB) downloads once from the [Piper voices](https://huggingface.co/rhasspy/piper-voices) collection. The first time you listen saintd offers public-domain ones (Norman, John, Kristin, Cori, Joe, Bryce); Settings has them all, each with the licence on its model card (some are only for non-commercial use) | The installers add it; or `pipx inject saint-directory piper-tts`, or **Install Piper** in Settings |
| **macOS voices** | Samantha, Daniel, Karen…; System Settings → Accessibility → Spoken Content adds more, and its voice is used unless you choose another | Come with macOS |
| **Windows voices** | David, Zira… | Come with Windows |
| **RHVoice** (Linux) | Clear classic voices | `sudo apt install rhvoice rhvoice-english` |
| **SVOX Pico** (Linux) | A clear female voice (British or American) | `sudo apt install libttspico-utils` |
| **eSpeak NG** (all) | Robotic but light, many accents | `sudo apt install espeak-ng`; on macOS `brew install espeak-ng`; on Windows the installer from [its releases](https://github.com/espeak-ng/espeak-ng/releases) |
| **Speech Dispatcher** (Linux) | The desktop's speech service | Usually installed |
| **Festival** (Linux) | The classic Edinburgh system | `sudo apt install festival` |

*Automatic* takes the first engine that works, in this order. **Settings → Voice & Reading aloud** shows the engines
and audio player found, and sets the engine, voice and speed, the highlighting, and whether to read the hymns and the
history. Sound plays through `pw-play`, `paplay` or `aplay` on Linux (any one), `afplay` on macOS and Windows' own
sound system. Abbreviations, Scripture references and regnal numbers are read in words ("Joseph I" → "Joseph the
First").

## Colour schemes

Twelve schemes: Terracotta Kiln, Moss & Lichen, Desert Ochre, Icon Umber, Cedar & Peat, Byzantine Empire, Roman
Empire, Paschal Night, Mount Athos, Blue Domes, **Theophany** (light) and **Liturgical Colours**, which follows the
vestment colours of the Church year (gold, blue, purple, green, white, red or black, after Russian use; customs
differ) and shows the day's colour on Home. See them [side by side](docs/themes.png), or in Settings with a swatch and
a line about each. They use 24-bit colour, or the nearest of 256 where the terminal has no more. If your font lacks
symbols such as ☦ or ⚙, choose **Plain ASCII** symbols in Settings.

## Where the information comes from

No API keys and no subscriptions. Non-English sources are translated.

| Source | Used for | Terms |
|---|---|---|
| [Orthocal](https://orthocal.info/api/) | The calendar of saints (OCA/Slavic and Greek traditions), lives, and each day's typikon rank, tone, fast and Scripture readings (KJV and other public-domain translations) | Free public API; its lives are used by permission of John Brady (Abba Moses) |
| [Holy Trinity Orthodox Calendar](https://www.holytrinityorthodox.com/calendar/) (Holy Trinity Russian Orthodox Church, Baltimore) | Lives translated by Fr. S. Janos, troparia and kontakia, fetched only for the saint you open and Home's Saint of the Day (through the calendar script the parish offers to other sites) and cached | © the parish and translator; credited, with a link to the life and the day's page |
| [Wikipedia's Orthodox calendar](https://en.wikipedia.org/wiki/Eastern_Orthodox_liturgical_calendar): the 366 "*Month day* (Eastern Orthodox liturgics)" pages | Most of the directory: every commemoration of the Great Synaxaristes, Russian, Georgian, Serbian and Romanian saints, pre-Schism Western saints, New Martyrs | CC BY-SA 4.0 |
| [Azbuka Very](https://azbyka.ru/days/) (Russian) | More saints of the Russian calendar (many New Martyrs) and their icons, from the day feed it offers to other sites; each saint's own page is linked (in Russian), not read | © Azbuka Very; credited and linked |
| [Ispovednik Orthodox Calendar](https://api.ispovednik.org/docs/en/) (Russian, Old Calendar) | More saints of the Russian calendar; troparia, kontakia, a Life (English or Russian) and an icon when no other source has them, fetched only for the saint you open and cached | Free public API, no key; no licence stated, so credited and linked |
| [Mystagogy Resource Center](https://www.johnsanidopoulos.com/) (John Sanidopoulos) | For saints the calendars give no life, especially Greek saints and New Martyrs: the opening paragraph of a post on the saint, with a link to the whole post, and its icon | © its author; only the opening is kept; credited and linked |
| [OrthodoxWiki](https://orthodoxwiki.org/) | The History when Wikipedia has no article (always listed in Sources when it has one), and icons | GFDL / CC BY-SA 2.5; pictures as given for each file |
| [Wikidata](https://www.wikidata.org/) | Gender, dates, birthplace and country, English names, the saint's picture, Wikipedia links; Orthodox saints with a feast day that no calendar lists | CC0 |
| [Cloud of Witnesses](https://orthodoxsaintfinder.com/) ([data](https://github.com/SimplyThomas/orthodox-saints), Thomas Krug and contributors) | 124 saints no calendar lists, and their short lives: the Old Testament figures of the Sunday of the Holy Forefathers, Desert Fathers, saints of the Balkans and Asia Minor. They come with saintd | CC0 |
| [hagioi](https://hagioi.app/en/) ([data](https://github.com/thekyria/hagioi), Theodoros Kyriakidis) | 41 saints no calendar lists, and their short lives: mostly local saints of Greece. They come with saintd | MIT, © 2025 Theodoros Kyriakidis |
| [Wikipedia](https://www.wikipedia.org/) (English, others translated) | The History | CC BY-SA 4.0 |
| [Wikimedia Commons](https://commons.wikimedia.org/) | Icons (the saint's Wikidata picture) | As given for each file |
| Translator of your choice | Non-English articles and Russian lives | See below |

A saint several calendars keep under different titles or on different days becomes one entry; saints of a like name
are told apart by title, surname, place, companions and dates. Russian names read as English ("Xenia (Eusebia) of
Mylasa", "Olga (Helen)"). The saints only Wikidata lists are mostly 20th-century New Martyrs and monastics and
hierarchs of Russia, Georgia, Greece and Romania; saints the Catholic Church canonized after the Schism, and those of
the Oriental churches, the Old Believers and the Old Calendarists, are left out.

**Lives:** opening a saint asks every source at once and shows each answer as it arrives. The calendars' namesakes are
told apart by name, place, title and rank, and a Mystagogy post is used only if it is a life whose title names the
saint and a second name or place, or that was published on the feast day; only its opening paragraph is kept. Answers
are kept, so the saint opens instantly next time (**R** looks again); **Settings → Sources** switches sources off.
Many saints really are known only by name, rank and day, and their page says so; for a saint of the Russian calendar
it links the saint's page on Azbuka Very, which often has a life in Russian.

**Feast days** are church dates: Old Calendar (Julian) churches keep each fixed one 13 days later on the civil
calendar. Home and Focus show both; pick your calendar in Settings. A feast that moves, kept on a day counted from
Pascha or on the Sunday nearest a date, is worked out for each year.

**Translation:** Russian calendar entries are always put into English with a built-in glossary of church titles and
names; whole non-English articles and Russian lives go to the translator chosen in **Settings → Translation**:

| Translator | Notes |
|---|---|
| **MyMemory** (default) | Free, no key: about 5,000 characters a day, ~50,000 if you add an e-mail |
| **Lingva** | Free open-source front-end; public instances come and go, so set one that works for you |
| **LibreTranslate** | Free when self-hosted: `docker run -p 5000:5000 libretranslate/libretranslate` |
| **Ollama** (local) | A model on your own machine, unlimited and offline: install Ollama, `ollama pull qwen3:8b` (or any model), then press **Detect** in Settings |
| **Off** | The glossary only |

## Command line

```bash
saintd                 # start the app
saintd --window        # start it in a window of its own instead of the terminal (needs tkinter)
saintd --terminal      # what saintd detects about this terminal (name, version, colours, pictures)
saintd --sync          # build or refresh the directory, then exit
saintd --rebuild       # rebuild from scratch (reuses downloaded data)
saintd --enrich        # link saints to Wikidata now (add a number to stop after N)
saintd --stats         # print directory statistics
saintd --reset         # delete the local directory and caches
saintd --version
```

### Where saintd keeps its files

| What | Linux and macOS | Windows |
|---|---|---|
| The directory, lives, articles, saved saints, downloads and translations (one SQLite file, about 50 MB) | `~/.local/share/saintd/saints.db` | `%LOCALAPPDATA%\saintd\saints.db` |
| Settings, and the window's size, place and text size | `~/.config/saintd/config.json` and `window.json` | `%APPDATA%\saintd\config.json` and `window.json` |
| Icons (safe to delete) | `~/.cache/saintd/icons/` | `%LOCALAPPDATA%\saintd\Cache\icons\` |
| Piper voices | `~/.local/share/saintd/voices/` | `%LOCALAPPDATA%\saintd\voices\` |
| The program | pipx's folder (`pipx list` shows it) or `~/.local/share/saintd-venv/`, started by `~/.local/bin/saintd` | pipx's folder or `%USERPROFILE%\.local\share\saintd-venv\`, started by `%USERPROFILE%\.local\bin\saintd.exe`; `saintd.exe` wherever you put it (it unpacks into a temporary folder while it runs) |

Copy `saints.db` to back up your linked directory and saved saints. `SAINTD_HOME` moves data, settings and cache
elsewhere; on Linux and macOS `XDG_DATA_HOME`, `XDG_CONFIG_HOME` and `XDG_CACHE_HOME` are followed too.

## Troubleshooting

- **"No calendar could be downloaded"**: the first build needs the internet. saintd tries again at every start until
  the directory is built (**Ctrl+B** tries at once) and fetches what failed at the next start.
- **Pictures are missing, or colour blocks where true images could work**: `saintd --terminal` shows what saintd found
  and gives tips (an update, or VS Code's `terminal.integrated.enableImages`). Inside tmux, if saintd cannot turn on
  `allow-passthrough` itself, add `set -g allow-passthrough on` to `~/.tmux.conf`; Kitty images don't pass through
  screen or Zellij, which get colour blocks. Force a mode in **Settings → Display & Pictures** or with
  `SAINTD_GRAPHICS=kitty saintd`.
- **Slow lookups, "asked us to slow down"**: Wikimedia is rate-limiting. Add a contact in **Settings → Network**;
  saintd always honours `Retry-After` and keeps going.
- **"MyMemory daily free quota used up"**: add an e-mail in **Settings → Translation**, switch to Ollama, or wait a
  day.
- **A saint appears twice**: calendars sometimes name a saint differently (Gall / Gallus); linking to Wikidata merges
  such duplicates as it works through the directory.
- **Boxes or odd symbols**: **Settings → Color Scheme → Symbols → Plain ASCII**; on Windows, also use Windows Terminal
  rather than the old console window.
- **Reading aloud is silent**: **Settings → Voice & Reading aloud** lists the engines and audio player found; press
  **Test voice**. On Linux add a player (`sudo apt install pipewire-bin` or `pulseaudio-utils`) or an engine (`sudo
  apt install espeak-ng`, or Piper there); on macOS and Windows check that a sound output is chosen and not muted.
- **"Running scripts is disabled on this system"** (Windows): start the installer as `powershell -ExecutionPolicy
  Bypass -File install.ps1`.
- **`saintd` not found after installing**: open a new terminal (until then, use the full path the installer prints);
  with pipx, run `pipx ensurepath`.
- **A cramped layout**: Home fills the window from 120×30; maximise the window or use a smaller font (**Ctrl+-** in
  saintd's own window).
- **saintd.exe won't start, or your antivirus stops it**: antivirus programs sometimes distrust one-file PyInstaller
  programs. Check the file against `saintd.exe.sha256` on the release page and allow it. If the window closes with an
  error, the details are in `%LOCALAPPDATA%\saintd\window-error.log`.
- **A web page opens in the browser, not in the web window**: install w3m (`./install.sh` again offers it) and check
  that the web window is switched on in **Settings → Display & Pictures**. Pages that need JavaScript (a bot check, or
  a page built by its scripts) always open in the browser, and on Windows every page does.
- **A web page stays partly in another language**: the translator's daily allowance ran out (MyMemory gives about
  5,000 characters a day, ten times as much with an e-mail in **Settings → Translation**) or it did not answer; **R**
  in the web window tries again.
- **`saintd --window` says it needs tkinter**: `sudo apt install python3-tk` (Debian, Ubuntu) or `brew install
  python-tk` (macOS); the python.org installers for macOS and Windows include it.

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate          # Windows: py -m venv .venv; .venv\Scripts\activate
pip install -e .
saintd
```

The code is in `saintd/`: the sources and the build (`sources.py`, `sync.py`, `match.py`, `renew.py`, `addenda.py`,
`wikical.py`, `wdsaints.py`, `ispovednik.py`, `lives.py`, `htc.py`, `owiki.py`, `icons.py`, `db.py`, `net.py`),
language (`translate.py`, `ru.py`, `heuristics.py`), the Church calendar (`paschalion.py`), the interface (`ui/`,
`saintd.tcss`, `article.py`, `browse.py`, `themes.py`), pictures (`term.py`, `graphics.py`, `mosaic.py`, `palette.py`,
`art.py`, `eagle.py`, `assets/`), reading aloud (`tts.py`, `piper_worker.py`, `narration.py`), what differs between
Linux, macOS and Windows (`system.py`), and saintd's own window (`window/`: a Textual driver feeding a small terminal,
painted with Pillow into a tkinter window).
The GitHub Actions check builds `saintd.exe` with PyInstaller on Windows, with `THIRD-PARTY-NOTICES.txt` gathered from
the licences of everything it holds, starts it, checks its window's picture, and attaches both to each published
release.

## Credits

saintd is built from the work of many others. The Help (**?**) holds the same credits.

- **Saints, calendars, lives, hymns and icons:** the sources in [Where the information comes
  from](#where-the-information-comes-from), under their own terms. Each saint's page in Focus lists the sources of
  what it shows, with their licences and links, and names the source of its icon; **Settings** shows every source's
  terms. The saints that come with saintd, and hagioi's licence, are in [addenda.py](saintd/addenda.py).
- **The double-headed eagle** is the one on the flag of the Church of Greece, as [drawn by F l a n k e r on Wikimedia
  Commons](https://commons.wikimedia.org/wiki/File:Flag_of_the_Greek_Orthodox_Church.svg), in the public domain. The
  three-bar cross, the icon blank and the colour-block pictures are drawn by saintd's own code.
- **The gilded kiot** around the icons was made for saintd with [Google Gemini](https://gemini.google.com/).
- **The screenshots** in `docs/` show text from Wikipedia, shortened by saintd (the web window shows it as it is):
  the article [Saint Monica](https://en.wikipedia.org/wiki/Saint_Monica) and the calendar pages for [May
  4](https://en.wikipedia.org/wiki/May_4_(Eastern_Orthodox_liturgics)), [August
  27](https://en.wikipedia.org/wiki/August_27_(Eastern_Orthodox_liturgics)) and [October
  24](https://en.wikipedia.org/wiki/October_24_(Eastern_Orthodox_liturgics)), by their authors, under [CC BY-SA
  4.0](https://creativecommons.org/licenses/by-sa/4.0/), which the screenshots are shared under too. The icon is
  Piero della Francesca's [*Saint Monica*](https://commons.wikimedia.org/wiki/File:Piero,_santa_monaca.jpg) (about
  1455–60, public domain), the web window shows Benozzo Gozzoli's [*Saint
  Monica*](https://commons.wikimedia.org/wiki/File:Monica_of_Hippo_by_Gozzoli.jpg) (1464–65, public domain), and
  the readings are from the King James Version (public domain).
- **Reading aloud:** [Piper](https://github.com/OHF-Voice/piper1-gpl) (the Home Assistant authors, GPL-3.0) with
  voices from [piper-voices](https://huggingface.co/rhasspy/piper-voices), each under the licence on its model card,
  which Settings shows beside it (the public-domain voices come first; some others are only for non-commercial use;
  Jenny's voice is "Jenny (Dioco)"), or your computer's own voices: RHVoice, SVOX Pico, eSpeak NG, Speech
  Dispatcher, Festival, macOS and Windows.
- **Translation** of articles, lives and web pages: MyMemory (Translated), Lingva, LibreTranslate or Ollama,
  whichever you choose.
- **The web window** shows pages with [w3m](https://github.com/tats/w3m) (Akinori Ito, Hironori Sakamoto, Fumitoshi
  Ukai and its other authors, under w3m's own permissive licence), installed on your computer, not part of saintd.
- **Software:** [Textual](https://github.com/Textualize/textual) and [Rich](https://github.com/Textualize/rich) (Will
  McGugan, MIT), [httpx](https://www.python-httpx.org/) (Encode, BSD-3-Clause), [Pillow](https://python-pillow.org/)
  (Jeffrey A. Clark and contributors, after PIL by Fredrik Lundh and Secret Labs AB; MIT-CMU) and the packages they
  use, each under its own licence.
- **saintd.exe** also holds Python (PSF licence) with Tcl/Tk and OpenSSL, the [DejaVu
  fonts](https://dejavu-fonts.github.io/) (© Bitstream, Inc. and the DejaVu authors, free to share under the [DejaVu
  fonts licence](https://dejavu-fonts.github.io/License.html)) and Pillow's libraries, among them FreeType and
  libjpeg-turbo, and is built with [PyInstaller](https://pyinstaller.org/). This software is based in part on the
  work of the FreeType Team: portions of this software are copyright © The FreeType Project (www.freetype.org). All
  rights reserved. This software is based in part on the work of the Independent JPEG Group. The full licence texts
  of everything inside saintd.exe are in `THIRD-PARTY-NOTICES.txt`, inside the program and beside it on each release.

## License

MIT; see [LICENSE](LICENSE).

Content shown by the app comes from its sources under their own terms: Wikipedia text is CC BY-SA 4.0, Wikidata is
CC0; orthocal.info and Azbuka Very content belongs to their publishers and is fetched live for personal reading.

Saint Directory is an independent hobby project, not affiliated with or endorsed by any church, parish or publisher,
or by any of the sources it reads. Their texts, icons and names belong to their owners and are shown under each
source's own terms, credited and linked (see [Where the information comes from](#where-the-information-comes-from)).
Found a mistake in a saint's entry, or run one of the sources and want something changed? Please open an issue.
