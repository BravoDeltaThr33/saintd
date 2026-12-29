"""Composes the Focus-tab article ("history lesson") for one saint from
every source available, and finds the saint's icon."""

from __future__ import annotations

import datetime as dt
import html as _html
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable
from urllib.parse import quote, unquote

from . import heuristics as H
from . import htc, icons, owiki
from . import ispovednik as IS
from . import lives as L
from . import paschalion
from . import sources as S
from .db import DB, FULL_LIVES, LIFE_SOURCES, SHORT_LIVES, hymns_of, loads, str_to_cats
from .net import Cancelled, Http, NetError
from .text import has_cyrillic, html_to_markdown, md_escape, strip_foreign_script
from .translate import TranslationError, Translator

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]

SKIP_SECTIONS = {
    "references", "external links", "see also", "notes", "further reading", "bibliography", "sources",
    "citations", "literature", "gallery", "footnotes", "works cited", "explanatory notes", "general sources",
    "notes and references", "references and notes", "primary sources", "secondary sources", "links",
    "примечания", "литература", "ссылки", "см. также", "источники", "библиография", "галерея",
    "σημειώσεις", "παραπομπές", "βιβλιογραφία", "εξωτερικοί σύνδεσμοι", "напомене", "литература",
    "спољашње везе", "референце", "извори",
}
OTHER_WIKIS = ["ruwiki", "elwiki", "srwiki", "ukwiki", "bgwiki", "rowiki", "kawiki", "frwiki", "dewiki", "itwiki"]
DAY = 86400

LIFE_HEADINGS = {
    "orthocal": "From the Synaxarion",
    "htc": "From the Holy Trinity Calendar",
    "mystagogy": "From the Mystagogy Resource Center",
    "isp-life": "From the Ispovednik Calendar",
    "cow": "From Cloud of Witnesses",
    "hagioi": "From hagioi",
}
# the collections of saints whose short lives saintd brings along (addenda.py): what they are, and their terms
COLLECTIONS = {
    "cow": ("Cloud of Witnesses", "an open collection of the saints by Thomas Krug and contributors", "CC0 1.0"),
    "hagioi": ("hagioi", "an open map of the saints by Theodoros Kyriakidis", "MIT licence, © 2025 Theodoros Kyriakidis"),
}


def date_label(month: int, day: int) -> str:
    return f"{MONTHS[month - 1]} {day}"


def old_calendar_civil(month: int, day: int) -> str:
    d = S.church_to_civil(month, day)
    return f"{MONTHS[d.month - 1]} {d.day}"


def moving_feast(s: dict, calendar: str) -> dict | None:
    """The day a saint is kept on, when it moves: what it is called, when it falls, and when next."""
    if s.get("moves") not in paschalion.MOVING:
        return None
    name, when, _rule = paschalion.MOVING[s["moves"]]
    return {"name": name, "title": name[:1].upper() + name[1:], "when": when,
            "next": paschalion.next_moving(s["moves"], dt.date.today(), calendar)}


def full_date(d: dt.date) -> str:
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def wiki_to_markdown(text: str, base_level: int = 3) -> str:
    """Convert a plain-text extract with '== Heading ==' lines to Markdown,
    dropping reference/link sections."""
    out: list[str] = []
    skipping = False
    skip_level = 99
    for line in text.splitlines():
        m = re.match(r"^(={2,6})\s*(.*?)\s*\1\s*$", line)
        if m:
            level = len(m.group(1))
            title = m.group(2).strip()
            if skipping and level > skip_level:
                continue
            skipping = title.lower() in SKIP_SECTIONS
            skip_level = level if skipping else 99
            if not skipping:
                out.append("")
                out.append("#" * min(6, base_level + level - 2) + " " + title)
                out.append("")
            continue
        if skipping:
            continue
        out.append(line.rstrip())
    md = "\n".join(out)
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    # drop headings left without content
    md = re.sub(r"(^|\n)(#{2,6} [^\n]+)\n+(?=#{2,6} |\Z)", lambda m: m.group(1), md)
    return md.strip()


def hymn_lines(text: str) -> str:
    """A hymn with its phrase marks (/ and //) as line breaks."""
    parts = [p.strip() for p in re.split(r"\s*/{1,2}\s*", text) if p.strip()]
    return "\\\n".join(md_line(p) for p in parts)


def md_line(text: str) -> str:
    """Text that must not be read as Markdown list/heading syntax."""
    return re.sub(r"^([#>*+-]|\d+[.)])(\s)", r"\\\1\2", text)



def lived_line(s: dict) -> str:
    """When the saint lived: birth and death as known, and the century unless the
    dates already say it (Wikidata gives some dates only as a century: "7th century"
    must not be followed by "· 7th century")."""
    born, died = (s.get("born") or "").strip(), (s.get("died") or "").strip()
    if born and died:
        lived = born if born == died else f"{born} – {died}"
    elif died or born:
        word, date = ("died", died) if died else ("born", born)
        in_the = "in the " if date.endswith(("century", "century BC")) and not date.startswith("c.") else ""
        lived = f"{word} {in_the}{date}"
    else:
        lived = ""
    cent = H.century_label(s["century"]) if s.get("century") is not None else ""
    if cent and cent.lower() in lived.lower():
        cent = ""
    return " · ".join(x for x in (lived, cent) if x)

class ArticleBuilder:
    # characters of Russian text translated per saint, by translator (MyMemory's free
    # quota is small; local or self-hosted translators can take whole lives)
    LIFE_LIMITS = {"mymemory": 2500, "lingva": 9000}

    def __init__(self, cfg, db: DB, http: Http, translator: Translator, syncer) -> None:
        self.cfg = cfg
        self.db = db
        self.http = http
        self.tr = translator
        self.syncer = syncer
        self._isp_lock = threading.Lock()
        self._isp_fresh: dict[str, dict] = {}      # Ispovednik records fetched afresh (R) for the build

    # ------------------------------------------------------------ the whole article
    def build(self, sid: int, refresh: bool = False, status: Callable[[str], None] = lambda m: None,
              partial: Callable[[str], None] | None = None, title: bool = True) -> str:
        """Gather everything about a saint from the internet (each source once,
        then from the local copy) and return the article. `partial` receives
        the article again each time another source has answered."""
        s = self.db.get_saint(sid)
        if not s:
            return "# Not found\n\nThis entry is no longer in the directory."
        if s["enrich_state"] in (0, 3, 4) and self.cfg["use_wikimedia"]:
            status("Looking the saint up on Wikidata…")
            try:
                if s["enrich_state"] == 3:
                    self.db.update_saint(sid, {"enrich_state": 0})
                self.syncer.enrich_one(sid)
            except (NetError, Cancelled):
                pass
            s = self.db.get_saint(sid)
            if not s:
                # merged into another entry
                return "# Updated\n\nThis entry was merged with another record; search for it again."
            if partial:
                partial(self.compose(s, self.db.article(sid), title=title))
        if refresh:
            self.db.forget_lookups(sid)
        tasks = [self._wiki, self._mystagogy, self._htc, self._orthodoxwiki, self._isp_prefetch]
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="saintd-source") as pool:
            futures = [pool.submit(self._guarded, t, s, refresh, status) for t in tasks]
            for f in as_completed(futures):
                if f.result() and partial:
                    cur = self.db.get_saint(sid)
                    if cur:
                        partial(self.compose(cur, self.db.article(sid), title=title))
        # Ispovednik fills what the others left empty, so it decides once they have all answered
        s = self.db.get_saint(sid) or s
        if self._guarded(self._ispovednik, s, refresh, status) and partial:
            cur = self.db.get_saint(sid)
            if cur:
                partial(self.compose(cur, self.db.article(sid), title=title))
        s = self.db.get_saint(sid) or s
        return self.compose(s, self.db.article(sid), title=title)

    @staticmethod
    def _guarded(task, s, refresh, status) -> bool:
        """Run one source; never let it break the article. True if it added something."""
        try:
            return bool(task(s, refresh, status))
        except Cancelled:
            return False
        except NetError as e:
            status(str(e))
            return False
        except Exception as e:             # a changed web page must not crash the app
            status(f"A source could not be read ({e.__class__.__name__})")
            return False

    # ------------------------------------------------------------ wikipedia
    def _wiki(self, s: dict, refresh: bool, status: Callable[[str], None]) -> bool:
        cached = self.db.article(s["id"])
        max_age = float(self.cfg["article_max_age_days"]) * DAY
        if cached and not refresh and time.time() - cached["fetched_at"] < max_age:
            return False
        links = loads(s.get("sitelinks") or "{}", {}) or {}
        if not self.cfg["use_wikimedia"]:
            return False
        try:
            if links.get("enwiki"):
                status("Reading the English Wikipedia article…")
                got = S.wiki_extract(self.http, "en", links["enwiki"])
                if got:
                    self.db.put_article(s["id"], "en", got[0], got[1])
                    return True
            if self.cfg["translate_articles"] and self.tr.available():
                for site in OTHER_WIKIS:
                    if not links.get(site):
                        continue
                    lang = site[:-4]
                    status(f"Reading the {lang.upper()} Wikipedia article…")
                    got = S.wiki_extract(self.http, lang, links[site])
                    if not got:
                        continue
                    md = wiki_to_markdown(got[1])
                    status(f"Translating from {lang.upper()} with {self.tr.backend}…")
                    try:
                        en = self.tr.translate_long(md, lang, "en",
                                                    lambda i, n: status(f"Translating… {i}/{n}"))
                    except TranslationError as e:
                        status(f"Translation failed: {e}")
                        en = None
                    if en:
                        self.db.put_article(s["id"], lang, got[0], en, self.tr.backend)
                        return True
                    break
        except NetError as e:
            status(f"Could not reach Wikipedia: {e}")
        return False

    # ------------------------------------------------------------ more lives
    def _names(self, s: dict) -> list[str]:
        names = [s["name"]]
        for alt in (s.get("wikilabel"), s.get("ru_en")):
            if alt and alt not in names and not has_cyrillic(alt):
                names.append(alt)
        return names

    def _feast_days(self, s: dict) -> list[tuple[int, int]]:
        fs = self.db.feasts(s["id"])
        main = [f for f in fs if not f["label"]] + [f for f in fs if f["label"]]
        return list(dict.fromkeys((f["month"], f["day"]) for f in main))

    def _has(self, s: dict, source: str) -> bool:
        return any(st["source"] == source for st in self.db.stories(s["id"]))

    def _mystagogy(self, s: dict, refresh: bool, status: Callable[[str], None]) -> bool:
        """The opening paragraph of the saint's post on the Mystagogy Resource Center, with a link
        to the whole post (all of a post saintd keeps), when the calendars have no life."""
        if not self.cfg["use_mystagogy"] or s["kind"] not in ("saint", "group"):
            return False
        if self._has(s, "orthocal") or (not refresh and (self._has(s, "mystagogy")
                                                         or self.db.looked(s["id"], "mystagogy"))):
            return False
        ttl = None if refresh else 30 * DAY
        status("Searching the Mystagogy Resource Center…")
        added = False
        posts = L.mystagogy_find(self.http, self._names(s)[:2], sorted(set(self._feast_days(s))), ttl=ttl)
        if posts:
            page = self.http.get_text(posts[0]["url"], timeout=40)          # read once and not kept
            opening = L.mystagogy_opening(page)
            if opening:
                for src in ("mystagogy", "mystagogy-more", "mystagogy-image"):
                    self.db.drop_stories(s["id"], src)
                self.db.add_story(s["id"], "mystagogy", posts[0]["title"], opening, url=posts[0]["url"])
                icon = icons.mystagogy_icon_url(page)
                if icon:
                    self.db.add_story(s["id"], "mystagogy-image", posts[0]["title"], "", url=icon)
                for more in posts[1:4]:
                    self.db.add_story(s["id"], "mystagogy-more", more["title"], "", url=more["url"])
                added = True
        self.db.mark_looked(s["id"], "mystagogy")
        return added

    # ------------------------------------------------------------ ispovednik
    def _isp_wanted(self, s: dict, refresh: bool) -> bool:
        return bool(self.cfg["use_ispovednik_texts"] and s.get("isp_id") and s["kind"] != "memorial"
                    and (refresh or not self.db.looked(s["id"], "isp")))

    def _isp_record(self, isp_id: str, refresh: bool = False) -> dict:
        """The saint's Ispovednik record: from the local copy (30 days), or fetched afresh (R)."""
        with self._isp_lock:
            rec = self._isp_fresh.pop(isp_id, None) if not refresh else None
        if rec is not None:
            return rec
        rec = IS.record(self.http, isp_id, ttl=1 if refresh else 30 * DAY)   # ttl 1: fetch again, keep it
        if refresh:
            with self._isp_lock:
                self._isp_fresh[isp_id] = rec
        return rec

    def _isp_prefetch(self, s: dict, refresh: bool, status: Callable[[str], None]) -> bool:
        """Fetch the record while the other sources answer (_ispovednik uses it afterwards)."""
        if self._isp_wanted(s, refresh) or (s.get("isp_id") and self.cfg["use_ispovednik_texts"]
                                             and not s.get("icon_url")):
            self._isp_record(s["isp_id"], refresh)
        return False

    def isp_page(self, s: dict) -> str:
        """The saint's page on the Ispovednik portal ("" if the calendar has no record of the saint)."""
        isp = s.get("isp_id") or ""
        if not isp:
            return ""
        days = self.db.src_days(s["id"], "ispovednik")
        for m, d, t in days:
            if t == isp:
                return IS.page_url(isp, m, d)
        return IS.page_url(days[0][2], days[0][0], days[0][1]) if days else ""

    def isp_waiting(self, s: dict) -> set[str]:
        """What the saint's Ispovednik record (as kept from the last visit) has only in Russian, waiting
        for a translator: 'life' or 'history', and 'hymns'."""
        if not (s.get("isp_id") and self.cfg["use_ispovednik_texts"]) or self.tr.available():
            return set()
        rec = IS.record(self.http, s["isp_id"], offline=True)
        life = IS.life(rec)
        out = {life.kind.replace("hagiography", "life")} if life and life.lang == "ru" else set()
        if any(h.lang == "ru" for h in IS.hymns(rec)):
            out.add("hymns")
        return out

    def _ispovednik(self, s: dict, refresh: bool, status: Callable[[str], None]) -> bool:
        """The troparion and kontakion, when the Holy Trinity calendar has none, and a life when no
        other source has one: English as the API gives it, Russian translated."""
        if not self._isp_wanted(s, refresh):
            return False
        stories = self.db.stories(s["id"])
        has_hymns = any(st["source"] == "htc-hymn" for st in stories)
        lives = {st["source"] for st in stories if st["source"] in FULL_LIVES and st["source"] != "isp-life"}
        english_life = bool(lives & {"orthocal", "htc"})          # a Mystagogy post is kept as its opening only
        if has_hymns and english_life:
            self.db.mark_looked(s["id"], "isp")
            return False
        with self._isp_lock:
            fresh = self._isp_fresh.pop(s["isp_id"], None)
        rec = fresh if fresh is not None else IS.record(self.http, s["isp_id"], ttl=30 * DAY)
        page = self.isp_page(s)
        added, settled = False, True
        if not has_hymns:
            got = IS.hymns(rec)
            if any(h.lang != "en" for h in got) and not self.tr.available():
                settled = False                 # Russian hymns wait for a translator
                got = [h for h in got if h.lang == "en"]
            texts: list[tuple[IS.Hymn, str, str]] = []
            for h in got:
                if h.lang == "en":
                    texts.append((h, h.text, ""))
                    continue
                status(f"Translating the {h.kind.lower()} with {self.tr.backend}…")
                try:
                    en = self.tr.translate(h.text, "ru", "en")
                except TranslationError as e:
                    status(f"Translation failed: {e}")
                    en, settled = None, False
                if en and not has_cyrillic(en):
                    texts.append((h, en, self.tr.backend))
            if texts:
                self.db.drop_stories(s["id"], "isp-hymn")
                for i, (h, text, mt) in enumerate(texts):
                    self.db.add_story(s["id"], "isp-hymn", f"{i:02d}|{h.kind}|{h.tone}|{h.who}|{mt}", text,
                                      url=page)
                added = True
        life = IS.life(rec)
        if life and (not lives or (life.lang == "en" and not english_life)):
            body = None
            note = "en"
            if life.lang == "en":
                body = "".join(f"<p>{_html.escape(p)}</p>" for p in life.paragraphs)
            elif self.tr.available():
                limit = self.LIFE_LIMITS.get(self.tr.backend, 30000)
                paras, cut = L.cap_paragraphs(life.paragraphs, limit)
                status(f"Translating the life with {self.tr.backend}…")
                try:
                    en = self.tr.translate_long("\n\n".join(paras), "ru", "en",
                                                lambda i, n: status(f"Translating the life… {i}/{n}"))
                except TranslationError as e:
                    status(f"Translation failed: {e}")
                    en, settled = None, False
                if en:
                    body = "".join(f"<p>{_html.escape(p)}</p>" for p in en.split("\n\n") if p.strip())
                    note = f"{self.tr.backend}{' (shortened)' if cut else ''}"
            else:
                settled = False                 # a Russian life waits for a translator
            if body:
                self.db.drop_stories(s["id"], "isp-life")
                self.db.add_story(s["id"], "isp-life", f"{note}|{life.kind}", body, url=page)
                added = True
        if settled:
            self.db.mark_looked(s["id"], "isp")
        return added

    def _htc(self, s: dict, refresh: bool, status: Callable[[str], None]) -> bool:
        """Hymns (and, when the OCA has none, the life) from the Holy Trinity calendar."""
        if not self.cfg["use_htc"] or s["kind"] not in ("saint", "group"):
            return False
        if not refresh and self.db.looked(s["id"], "htc"):
            return False
        days = self._feast_days(s)[:3]
        if not days:
            return False
        ttl = None if refresh else 30 * DAY
        status("Reading the Holy Trinity calendar…")
        need_life = not self._has(s, "orthocal")
        hymns: list[tuple[htc.Hymn, int, int]] = []
        life = None
        for m, d in days:
            day = htc.fetch_day(self.http, m, d, ttl=ttl)
            for name in self._names(s):
                for h in htc.hymns_for(name, day.hymns, day.entries):
                    if all(h.text != x.text for x, _, _ in hymns):
                        hymns.append((h, m, d))
                entry = htc.match_entry(name, day.entries)
                if entry and entry.life_url and need_life and life is None:
                    got = htc.fetch_life(self.http, entry.life_url, ttl=None if refresh else 90 * DAY)
                    if got:
                        life = (got, entry.life_url)
                if entry:
                    break
        added = False
        if hymns:
            self.db.drop_stories(s["id"], "htc-hymn")
            for i, (h, m, d) in enumerate(hymns):
                self.db.add_story(s["id"], "htc-hymn", f"{i:02d}|{h.kind}|{h.tone}|{h.who}", h.text,
                                  url=f"{m:02d}-{d:02d}")
            added = True
        if life:
            (title, body, credit), url = life
            self.db.drop_stories(s["id"], "htc")
            self.db.add_story(s["id"], "htc", f"{title}|{credit}", body, url=url)
            added = True
        self.db.mark_looked(s["id"], "htc")
        return added

    def _orthodoxwiki(self, s: dict, refresh: bool, status: Callable[[str], None]) -> bool:
        if not self.cfg["use_orthodoxwiki"] or s["kind"] not in ("saint", "group"):
            return False
        if not refresh and self.db.looked(s["id"], "owiki"):
            return False
        ttl = None if refresh else 30 * DAY
        status("Looking on OrthodoxWiki…")
        added = False
        title = owiki.find_title(self.http, self._names(s), ttl=ttl)
        if title:
            got = owiki.fetch_article(self.http, title, ttl=ttl)
            if got and len(html_to_markdown(got[1])) > 200:
                t, body, img = got
                self.db.drop_stories(s["id"], "orthodoxwiki")
                self.db.drop_stories(s["id"], "orthodoxwiki-image")
                self.db.add_story(s["id"], "orthodoxwiki", t, body, url=owiki.page_url(t))
                if img:
                    self.db.add_story(s["id"], "orthodoxwiki-image", t, "", url=img)
                added = True
        self.db.mark_looked(s["id"], "owiki")
        return added

    # ------------------------------------------------------------ icons
    def icon_path(self, s: dict) -> Path | None:
        """The saint's icon if it is already downloaded."""
        if not self.cfg["show_icons"]:
            return None
        return icons.cached(s.get("icon_url"))

    def icon_candidates(self, s: dict) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        if s.get("image"):
            url = icons.commons_thumb_url(s["image"])
            if url:
                out.append((url, f"Wikimedia Commons — {s['image']}"))
        stories = self.db.stories(s["id"])
        for st in stories:
            if st["source"] == "orthodoxwiki-image" and st["url"]:
                out.append((st["url"], "OrthodoxWiki"))
        if s.get("az_slug"):
            for m, d in dict.fromkeys((m, d) for m, d, _ in self.db.src_days(s["id"], "azbyka")):
                try:
                    url = icons.azbyka_feed_icon(S.azbyka_day(self.http, m, d).get("imgs") or [], s["az_slug"])
                except NetError:
                    url = None
                if url:
                    out.append((url, "Azbuka Very"))
                    break
        if s.get("isp_id") and self.cfg["use_ispovednik_texts"]:
            try:
                url = IS.icon_url(IS.record(self.http, s["isp_id"]))
                if url:
                    out.append((url, "Ispovednik"))
            except NetError:
                pass
        pictures = [st["url"] for st in stories if st["source"] == "mystagogy-image" and st["url"]]
        for st in stories:
            if st["source"] == "mystagogy" and st["url"]:
                try:                                    # a post kept before 2.9: its page, read and not kept
                    url = pictures[0] if pictures else icons.mystagogy_icon_url(
                        self.http.get_text(st["url"], timeout=30))
                    if url:
                        out.append((url, "Mystagogy Resource Center"))
                except NetError:
                    pass
        return out

    def fetch_icon(self, sid: int, refresh: bool = False, status: Callable[[str], None] = lambda m: None) -> Path | None:
        """Find and download the saint's icon (once)."""
        s = self.db.get_saint(sid)
        if not s or not self.cfg["show_icons"] or s["kind"] not in ("saint", "group", "angel"):
            return None
        have = icons.cached(s.get("icon_url"))
        if have and not refresh:
            return have
        if not refresh and self.db.looked(sid, "icon", max_age=7 * DAY):
            return have
        status("Looking for an icon…")
        found = None
        for url, credit in self.icon_candidates(s):
            p = icons.fetch(self.http, url)
            if p:
                self.db.update_saint(sid, {"icon_url": url, "icon_credit": credit})
                found = p
                break
        self.db.mark_looked(sid, "icon")
        return found or have

    # ------------------------------------------------------------ the summary card
    def summary(self, s: dict) -> dict:
        """What the Focus tab's header card shows."""
        feasts = self.db.feasts(s["id"])
        days = []
        for f in sorted(feasts, key=lambda f: (bool(f["label"]), f["month"], f["day"])):
            k = (f["month"], f["day"])
            if k not in [x[0] for x in days]:
                days.append((k, f["label"]))
        where = ""
        if s["country"] and s["country"] != "Unknown":
            where = s["country"]
            if s.get("place") and s["place"] not in where:
                where = f"{s['place']}, {where}"
        sub = s.get("description") or ""
        if s.get("wikilabel") and s["wikilabel"].lower() not in s["name"].lower():
            sub = f"{s['wikilabel']} — {sub}" if sub else s["wikilabel"]
        return {"name": s["name"], "subtitle": (sub[:1].upper() + sub[1:]) if sub else "",
                "feasts": days, "moves": moving_feast(s, self.cfg["calendar"]), "lived": lived_line(s), "where": where,
                "kinds": str_to_cats(s["categories"]), "icon_credit": s.get("icon_credit") or "",
                "linked": s["enrich_state"] == 1}

    def same_day(self, s: dict, feasts: list[dict] | None = None) -> tuple[str, list[dict]]:
        """A saint's main feast day, and the saints kept on it (the saint too)."""
        feasts = self.db.feasts(s["id"]) if feasts is None else feasts
        if feasts:
            main = next((f for f in feasts if not f["label"]), feasts[0])
            return date_label(main["month"], main["day"]), self.db.saints_on(main["month"], main["day"])
        moves = moving_feast(s, self.cfg["calendar"])
        return (moves["name"], self.db.saints_moving([s["moves"]])) if moves else ("", [])

    # ------------------------------------------------------------ compose
    def compose(self, s: dict, art: dict | None, title: bool = True) -> str:
        """The whole article as one Markdown text."""
        return _join(md for _, md in self.sections(s, art, title=title))

    SIDE_SECTIONS = ("hymns", "commemorations", "also", "sources")

    def compose_parts(self, s: dict, art: dict | None, split: bool = False, glance: bool = True) -> tuple[str, str]:
        """The article for the Focus tab: (main column, side column). With
        split=False everything is in the main column. glance=False leaves out
        the At a Glance facts (the header card shows them)."""
        secs = [(k, md) for k, md in self.sections(s, art, title=False) if glance or k != "glance"]
        side = set(self.SIDE_SECTIONS) if split else set()
        return _join(md for k, md in secs if k not in side), _join(md for k, md in secs if k in side)

    def sections(self, s: dict, art: dict | None, title: bool = True) -> list[tuple[str, str]]:
        """The article in named parts: title, glance, life, hymns, calendar,
        history, about, commemorations, also, sources."""
        parts: list[tuple[str, str]] = []
        cal = self.cfg["calendar"]
        feasts = self.db.feasts(s["id"])
        all_stories = self.db.stories(s["id"])
        lives = sorted((st for st in all_stories if st["source"] in LIFE_SOURCES),
                       key=lambda st: LIFE_SOURCES.index(st["source"]))
        more_posts = [st for st in all_stories if st["source"] == "mystagogy-more"]
        cal_notes = sorted((st for st in all_stories if st["source"] == "wikical"), key=lambda st: st["title"])
        hymns = hymns_of(all_stories)
        waiting = self.isp_waiting(s) if not (lives and hymns) else set()     # Russian texts, no translator
        ow = next((st for st in all_stories if st["source"] == "orthodoxwiki"), None)
        links = loads(s.get("sitelinks") or "{}", {}) or {}
        cats = str_to_cats(s["categories"])
        out: list[str] = []
        if title:
            out.append(f"# {s['name']}")
            sub = s.get("description") or ""
            if s.get("wikilabel") and s["wikilabel"].lower() not in s["name"].lower():
                sub = f"{s['wikilabel']} — {sub}" if sub else s["wikilabel"]
            if sub:
                out.append(f"*{sub[0].upper() + sub[1:]}*")
            out.append("")

        parts.append(('title', _lines(out)))
        out = []
        # ---------------------------------------------------- at a glance
        rows: list[tuple[str, str]] = []
        moves = moving_feast(s, cal)
        if moves:
            rows.append(("Feast day", moves["title"] + (f", {moves['when']}" if moves["when"] else "")))
            rows.append(("Next", full_date(moves["next"])))
        elif not feasts and s["kind"] in ("saint", "group"):
            rows.append(("Feast day", "none recorded"))
        if feasts:
            ordered = sorted(feasts, key=lambda f: (bool(f["label"]), f["month"], f["day"]))
            days, labels = [], []                    # in the same order as the feast days
            for f in ordered:
                k = (f["month"], f["day"])
                if k in days:
                    continue
                days.append(k)
                labels.append(date_label(*k) + (f" ({f['label'].lower()})" if f["label"] else ""))
            rows.append(("Feast days" if len(labels) > 1 else "Feast day", " · ".join(labels[:5])))
            if cal == "old":
                rows.append(("Old Calendar (civil date)", " · ".join(old_calendar_civil(*k) for k in days[:5])))
        lived = lived_line(s)
        if lived:
            rows.append(("Lived", lived))
        if s["country"] and s["country"] != "Unknown":
            where = s["country"]
            if s.get("place") and s["place"] not in where:
                where = f"{s['place']} — {where}"
            label = "Born in" if s["country_src"] == "wikidata: birthplace" else "Associated with"
            rows.append((label, where))
        if s["kind"] in ("saint", "group"):
            rows.append(("Gender", s["gender"]))
        if cats:
            rows.append(("Kind of saint", ", ".join(cats)))
        if s.get("aliases"):
            rows.append(("Also known as", s["aliases"]))
        if s.get("ru_en") and s["ru_en"] != s["name"]:
            rows.append(("In the Russian calendar", s["ru_en"]))
        if rows:
            out.append("## At a Glance")
            out.append("")
            for k, v in rows:
                out.append(f"- **{k}:** {md_escape(v)}")
            out.append("")

        parts.append(('glance', _lines(out)))
        out = []
        # ---------------------------------------------------- the life
        if lives:
            out.append("## The Life of the Saint")
            out.append("")
            several = len({st["source"] for st in lives}) > 1
            done_heading: set[str] = set()
            for st in lives:
                src = st["source"]
                if several and src not in done_heading:
                    out.append(f"### {LIFE_HEADINGS[src]}")
                    out.append("")
                if src == "orthocal":
                    if src not in done_heading:
                        out.append("*From the Synaxarion (Lives of the Saints) as published for the Orthodox Church "
                                   "in America and the Greek tradition.*")
                        out.append("")
                    oca = [x for x in lives if x["source"] == "orthocal"]
                    if len(oca) > 1 or st["title"] != s["name"]:
                        out.append(f"**{H.expand(st['title'])}**")
                        out.append("")
                    out.append(strip_foreign_script(html_to_markdown(st["html"])))
                elif src == "htc":
                    life_title, _, credit = st["title"].partition("|")
                    credit = credit or "translated by Fr. S. Janos"
                    out.append(f"*“{life_title}” from the Orthodox Calendar of Holy Trinity Russian Orthodox "
                               f"Church ({credit.strip()}) — {st['url']}*")
                    out.append("")
                    out.append(html_to_markdown(st["html"]))
                elif src == "mystagogy":
                    out.append(f"*The opening of “{st['title']}” on the Mystagogy Resource Center "
                               f"(John Sanidopoulos).*")
                    out.append("")
                    out.append(strip_foreign_script(html_to_markdown(st["html"])))
                    out.append("")
                    out.append(f"[Read the whole post on the Mystagogy Resource Center]({st['url']}) "
                               f"(or press **O**)")
                    if more_posts:
                        out.append("")
                        out.append("**More about this saint on the Mystagogy Resource Center:**")
                        out.append("")
                        for mp in more_posts:
                            out.append(f"- [{md_link_text(mp['title'])}]({mp['url']})")
                elif src == "isp-life":
                    note, _, what = st["title"].partition("|")
                    what = "history" if what == "history" else "life"
                    link = f" — {st['url']}" if st["url"] else ""
                    if note == "en":
                        out.append(f"*The {what} from the Ispovednik Orthodox Calendar{link}*")
                    else:
                        backend, _, rest = note.partition(" ")
                        cut = (" It has been shortened; the full text is on the page linked here." if rest else "")
                        out.append(f"*Machine-translated from the Russian {what} in the Ispovednik Orthodox Calendar "
                                   f"using {backend}. Names may differ slightly from customary English forms.{cut}"
                                   f"{link}*")
                    out.append("")
                    out.append(html_to_markdown(st["html"]))
                elif src in SHORT_LIVES:
                    name, what, _terms = COLLECTIONS[src]
                    out.append(f"*A short life from {name}, {what}.*")
                    out.append("")
                    out.append(html_to_markdown(st["html"]))
                done_heading.add(src)
                out.append("")

        elif waiting & {"life", "history"}:
            what = "the history of this feast" if "history" in waiting else "the life of this saint"
            both = "hymns" in waiting and not hymns
            out.append("## The Life of the Saint")
            out.append("")
            out.append(f"*The Ispovednik calendar has {what}{' and its troparion and kontakion' if both else ''} in "
                       f"Russian. Choose a translator in **Settings** to read {'them' if both else 'it'} here in "
                       "English.*")
            out.append("")
        elif s.get("az_slug") and s["kind"] in ("saint", "group"):
            out.append("## The Life of the Saint")
            out.append("")
            out.append(f"*No life in English yet. Azbuka Very's page on this saint, in Russian, usually has one: "
                       f"[the saint's page on Azbuka Very]({L.AZBYKA_DAYS}{s['az_slug']}) (or press **O**).*")
            out.append("")

        parts.append(('life', _lines(out)))
        out = []
        # ---------------------------------------------------- hymns
        if hymns:
            out.append("## Hymns")
            out.append("")
            if hymns[0]["source"] == "isp-hymn":
                mt = sorted({(st["title"].split("|") + [""] * 5)[4] for st in hymns} - {""})
                out.append("*The troparion and kontakion sung for the saint, from the Ispovednik Orthodox Calendar"
                           + (f", machine-translated from Russian using {', '.join(mt)} where it gives no English"
                              if mt else "")
                           + ". The slashes of the original mark the musical phrases; here each phrase has its own "
                             "line.*")
            else:
                out.append("*The troparion and kontakion sung for the saint, from the Orthodox Calendar of Holy "
                           "Trinity Russian Orthodox Church. The slashes of the original mark the musical phrases; "
                           "here each phrase has its own line.*")
            out.append("")
            for st in hymns:
                _, kind, tone, who, mt = (st["title"].split("|") + ["", "", "", "", ""])[:5]
                head = kind + (f" — Tone {tone}" if tone else "")
                out.append(f"### {head}")
                out.append("")
                who = " · ".join(x for x in (who, "machine-translated from Russian" if mt else "") if x)
                if who:
                    out.append(f"*{who}*")
                    out.append("")
                out.append(hymn_lines(st["html"]))
                out.append("")

        elif "hymns" in waiting and (lives or not waiting & {"life", "history"}):
            out.append("## Hymns")
            out.append("")
            out.append("*The Ispovednik calendar has the troparion and kontakion in Russian. Choose a translator in "
                       "**Settings** to read them here in English.*")
            out.append("")

        parts.append(('hymns', _lines(out)))
        out = []
        # ---------------------------------------------------- calendar notes
        if cal_notes:
            out.append("## In the Calendar")
            out.append("")
            out.append("*From the Great Synaxaristes and the Orthodox calendars, as gathered on Wikipedia's "
                       "“Eastern Orthodox liturgics” day pages.*")
            out.append("")
            for st in cal_notes:
                md = strip_foreign_script(html_to_markdown(st["html"]))
                paras = [p for p in md.split("\n\n") if p.strip()]
                if paras:
                    out.append(f"- {paras[0]}")
                    for p in paras[1:]:
                        out.append(f"  > {p}")
            out.append("")

        parts.append(('calendar', _lines(out)))
        out = []
        # ---------------------------------------------------- history
        if art and art.get("text"):
            lang = art.get("lang", "en")
            out.append("## History")
            out.append("")
            if lang != "en":
                out.append(f"*Machine-translated from the {lang.upper()} Wikipedia article "
                           f"“{art['title']}” using {art.get('translated_by') or 'a translator'}. "
                           f"Names may differ slightly from customary English forms.*")
            else:
                out.append(f"*From the Wikipedia article “{art['title']}”.*")
            out.append("")
            body = art["text"] if lang != "en" else wiki_to_markdown(art["text"])
            out.append(strip_foreign_script(body))
            out.append("")
        elif ow:
            out.append("## History")
            out.append("")
            out.append(f"*From the OrthodoxWiki article “{ow['title']}” (GFDL / CC BY-SA 2.5) — {ow['url']}*")
            out.append("")
            body = strip_foreign_script(html_to_markdown(ow["html"]))
            if hymns:                       # the hymns are already shown above
                body = drop_section(body, ("hymns", "hymnography", "troparion", "kontakion"))
            out.append(body)
            out.append("")
        elif not lives and not cal_notes and not hymns and not waiting:
            out.append("## About this entry")
            out.append("")
            if s["enrich_state"] in (0, 4) and self.cfg["use_wikimedia"]:
                out.append("This saint has not been looked up online yet. Press **r** to try again.")
            elif s["enrich_state"] == 2:
                out.append("No detailed biography was found in the connected sources. Many saints of the Church "
                           "are known only by their name, rank and the day of their commemoration — "
                           "the Synaxarion often records nothing more.")
            else:
                other = [k for k in links if k != "enwiki" and k in OTHER_WIKIS]
                if other and not self.tr.available():
                    out.append("A biography exists only in another language "
                               f"({', '.join(k[:-4].upper() for k in other[:4])}). Choose a translator in "
                               "**Settings** to read it here in English.")
                else:
                    out.append("No detailed biography was found in the connected sources.")
            out.append("")

        parts.append(('history', _lines(out)))
        out = []
        # ---------------------------------------------------- feast list
        if feasts or moves:
            out.append("## Commemorations")
            out.append("")
            seen2 = set()
            for f in feasts:
                k = (f["month"], f["day"], f["label"])
                if k in seen2:
                    continue
                seen2.add(k)
                what = f["label"] or "Commemoration"
                line = f"- **{date_label(f['month'], f['day'])}** — {what}"
                if (f["month"], f["day"]) == (2, 29):
                    line += " (kept on February 28 in non-leap years)"
                line += f" · Old Calendar churches keep it on {old_calendar_civil(f['month'], f['day'])} (civil)"
                out.append(line)
            if moves:
                new, old = (paschalion.next_moving(s["moves"], dt.date.today(), c) for c in ("new", "old"))
                line = f"- **{moves['title']}**" + (f" — {moves['when']}" if moves["when"] else "")
                line += f" · next on {full_date(new)}"
                if old != new:
                    line += f"; Old Calendar churches keep it on {full_date(old)} (civil)"
                out.append(line)
            out.append("")
            # the saints who share the main feast day
            on, same = self.same_day(s, feasts)
            same = [x for x in same if x["id"] != s["id"]][:14]
            if same:
                parts.append(("commemorations", _lines(out)))
                out = []
                out.append(f"## Also Commemorated on {on}")
                out.append("")
                for x in same:
                    out.append(f"- [{md_link_text(x['name'])}](saint:{x['id']})")
                out.append("")

        parts.append(('also', _lines(out)))
        out = []
        # ---------------------------------------------------- sources
        out.append("## Sources")
        out.append("")
        if "|orthocal|" in s["sources"]:
            out.append("- **Orthocal** (orthocal.info) — calendar and lives of the saints")
        for st in lives:
            if st["source"] == "htc":
                out.append(f"- **Holy Trinity Russian Orthodox Church, Orthodox Calendar** — life: {st['url']}")
        if hymns and hymns[0]["source"] == "htc-hymn":
            out.append(f"- **Holy Trinity Russian Orthodox Church, Orthodox Calendar** — troparion and kontakion: "
                       f"{htc_day_url(hymns[0])}")
        for st in lives:
            if st["source"] == "mystagogy":
                out.append(f"- **Mystagogy Resource Center** (John Sanidopoulos) — the opening of "
                           f"“{st['title']}”; the whole post: {st['url']}")
        for src in SHORT_LIVES:
            st = next((x for x in lives if x["source"] == src), None)
            if st:
                name, what, terms = COLLECTIONS[src]
                out.append(f"- **{name}** — {what}: the short life ({terms}) — {st['url']}")
        if s.get("az_slug"):
            out.append(f"- **Azbuka Very** — Russian church calendar, from the day feed it offers to other sites, "
                       f"translated; the saint's page: {L.AZBYKA_DAYS}{s['az_slug']}")
        elif "|azbyka|" in s["sources"]:
            out.append("- **Azbuka Very** — Russian church calendar, from the day feed it offers to other sites, "
                       "translated")
        if s.get("isp_id") or "|ispovednik|" in s["sources"]:
            what = ["Russian church calendar"]
            isp = [st for st in all_stories if st["source"] in ("isp-life", "isp-hymn")]
            if any(st["source"] == "isp-life" for st in lives):
                what.append("history" if any(st["title"].endswith("|history") for st in lives) else "life")
            if hymns and hymns[0]["source"] == "isp-hymn":
                what.append("hymns")
            mt = any(not st["title"].startswith("en|") for st in isp if st["source"] == "isp-life") or any(
                (st["title"].split("|") + [""] * 5)[4] for st in isp if st["source"] == "isp-hymn")
            page = self.isp_page(s)
            said = ", ".join(what[:-1]) + " and " + what[-1] if len(what) > 1 else what[0]
            out.append(f"- **Ispovednik Orthodox Calendar** (api.ispovednik.org, free public API) — {said}"
                       f"{', translated' if mt else ''}" + (f": {page}" if page else ""))
        if cal_notes:
            days = sorted({(int(st["title"][:2]), int(st["title"][3:5])) for st in cal_notes
                           if st["title"][:5].replace("-", "").isdigit()})
            for m, d in days[:3]:
                page = f"{MONTHS[m - 1]}_{d}_(Eastern_Orthodox_liturgics)"
                out.append(f"- **Wikipedia Orthodox calendar** “{MONTHS[m - 1]} {d}” — text CC BY-SA 4.0 "
                           f"— https://en.wikipedia.org/wiki/{quote(page, safe='()_,')}")
        if s.get("qid"):
            out.append(f"- **Wikidata** {s['qid']} (CC0) — https://www.wikidata.org/wiki/{s['qid']}")
        if art and art.get("text"):
            lang = art.get("lang", "en")
            url = f"https://{lang}.wikipedia.org/wiki/{quote(art['title'].replace(' ', '_'))}"
            out.append(f"- **Wikipedia** “{art['title']}” — text CC BY-SA 4.0 — {url}")
        if ow:
            out.append(f"- **OrthodoxWiki** “{ow['title']}” — GFDL / CC BY-SA 2.5 — {ow['url']}")
        if s.get("icon_url"):
            out.append(f"- Icon: {s.get('icon_credit') or 'image'} — {s['icon_url']}")
        elif s.get("image"):
            out.append(f"- Icon/image on Wikimedia Commons: "
                       f"https://commons.wikimedia.org/wiki/File:{quote(s['image'].replace(' ', '_'))}")
        notes = []
        if s["gender_src"] in ("name", "russian title"):
            notes.append("gender inferred from the commemoration title")
        if s["century_src"] in ("life", "calendar", "azbyka", "ispovednik"):
            russian = s["century_src"] in ("azbyka", "ispovednik")
            notes.append(f"century from the {'Russian calendar' if russian else s['century_src']}")
        if s["gender_src"] == "calendar note":
            notes.append("gender inferred from the calendar note")
        if s["country_src"] in ("name", "life", "calendar"):
            notes.append(f"country inferred from the {s['country_src']}")
        if notes:
            out.append("")
            out.append(f"*Notes: {'; '.join(notes)}.*")
        parts.append(("sources", _lines(out)))
        out = []
        keyed = []
        for k, md in parts:
            if not md.strip():
                continue
            if k == "history" and md.lstrip().startswith("## About this entry"):
                k = "about"
            keyed.append((k, md))
        return keyed



def _lines(lines: list[str]) -> str:
    """One part of the article: its lines, blank lines (paragraph breaks) kept."""
    return "\n".join(lines).strip("\n")


def _join(parts) -> str:
    """Parts of the article, a blank line between them."""
    md = "\n\n".join(x.strip("\n") for x in parts if x and x.strip())
    return (md.strip() + "\n") if md.strip() else ""


def drop_section(md: str, names: tuple[str, ...]) -> str:
    """Remove '### Name' sections (up to the next heading of the same or a higher level)."""
    out, skip_level = [], 0
    for line in md.split("\n"):
        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            level = len(m.group(1))
            if skip_level and level <= skip_level:
                skip_level = 0
            if not skip_level and m.group(2).strip().lower() in names:
                skip_level = level
                continue
        if not skip_level:
            out.append(line)
    return "\n".join(out)


def md_link_text(text: str) -> str:
    return text.replace("[", "(").replace("]", ")")


def htc_day_url(hymn: dict) -> str:
    """The Holy Trinity calendar's page for the day a hymn was found on (kept as 'MM-DD')."""
    try:
        m, d = (int(x) for x in (hymn.get("url") or "").split("-"))
        return htc.day_url(m, d)
    except ValueError:
        return f"{htc.SITE}/calendar/"


def wikipedia_url(s: dict, art: dict | None) -> str | None:
    if art and art.get("title"):
        return f"https://{art.get('lang', 'en')}.wikipedia.org/wiki/{quote(art['title'].replace(' ', '_'))}"
    links = loads(s.get("sitelinks") or "{}", {}) or {}
    if links.get("enwiki"):
        return f"https://en.wikipedia.org/wiki/{quote(links['enwiki'].replace(' ', '_'))}"
    if s.get("qid"):
        return f"https://www.wikidata.org/wiki/{s['qid']}"
    return None


def web_pages(s: dict, art: dict | None, stories: list[dict], isp_page: str = "") -> list[tuple[str, str]]:
    """The saint's pages on the web, best first, as (what the page is, its address): what
    Focus's O offers (isp_page: ArticleBuilder.isp_page)."""
    out: list[tuple[str, str]] = []

    def add(label: str, url: str | None) -> None:
        if url and url.startswith("http") and all(url != u for _, u in out):
            out.append((label, url))

    wiki = wikipedia_url(s, art)
    if wiki and "wikipedia.org" in wiki:
        title = (art or {}).get("title") or wiki.rsplit("/", 1)[-1].replace("_", " ")
        add(f"Wikipedia — {unquote(title)}", wiki)
    by = {}
    for st in stories:
        by.setdefault(st["source"], []).append(st)
    for st in by.get("orthodoxwiki", []):
        add(f"OrthodoxWiki — {st['title']}", st["url"])
    for st in by.get("mystagogy", []):
        add(f"Mystagogy Resource Center — the whole post “{st['title']}”", st["url"])
    for st in by.get("mystagogy-more", []):
        add(f"Mystagogy Resource Center — “{st['title']}”", st["url"])
    for st in by.get("htc", []):
        add(f"Holy Trinity Orthodox Calendar — the life “{st['title'].partition('|')[0]}”", st["url"])
    hymns = [st for st in hymns_of(stories) if st["source"] == "htc-hymn"]
    if hymns:
        add("Holy Trinity Orthodox Calendar — the day, with its troparia and kontakia", htc_day_url(hymns[0]))
    if s.get("az_slug"):
        add("Azbuka Very — the saint's page (in Russian)", L.AZBYKA_DAYS + s["az_slug"])
    add("Ispovednik Orthodox Calendar — the saint's page (in Russian)", isp_page)
    for st in by.get("cow", []):
        add("Cloud of Witnesses — the saint's page", st["url"])
    for st in by.get("hagioi", []):
        add("hagioi — the map of the saints", st["url"])
    if s.get("qid"):
        add(f"Wikidata — {s['qid']}", f"https://www.wikidata.org/wiki/{s['qid']}")
    return out


def web_url(s: dict, art: dict | None, stories: list[dict], isp_page: str = "") -> str | None:
    """The saint's best page on the web."""
    pages = web_pages(s, art, stories, isp_page)
    return pages[0][1] if pages else None
