"""Filing a directory anew that an older saintd filed.

Until 2.11 saints of a like name could share an entry, and one saint could have two. The calendars'
lines stay where they were first filed, so an older directory is not put right by adding to it: this
files all of them again, in a new directory beside the old one, which stays in use meanwhile. What was
found out about its saints since (their Wikidata items, articles, hymns and icons) moves over, and so do
the saved saints; then the new directory takes the old one's place, all at once. When a calendar cannot be
downloaded, the old directory stays, and the next start of saintd tries again."""

from __future__ import annotations

import datetime as dt
import threading
from pathlib import Path

from . import heuristics as H
from . import ispovednik as IS
from . import ru
from . import sources as S
from . import wdsaints as WD
from . import wikical as W
from .db import DB, SHORT_LIVES, cats_to_str, str_to_cats
from .net import NetError
from .owiki import DISAMBIGUATION

FILING = "2.11.1"                               # the rules the calendars' lines are filed by
ORDER = ("orthocal", "orthocal-life", "azbyka", "ispovednik", "wikical")       # as a build files them
PEOPLE = ("saint", "group")
_BUILT = ("orthocal", "wikical", *SHORT_LIVES)  # the stories a build writes; the others are found out later
_OCCUPATIONS = {"Hierarch", "Monastic", "Theologian & Hymnographer", "Soldier", "Royal", "Unmercenary Healer",
                "Prophet", "Apostle", "Equal-to-the-Apostles"}                  # what Wikidata may add


def outdated(db: DB) -> bool:
    """Was the directory filed by an older saintd?"""
    if db.meta("filing") == FILING:
        return False
    with db.lock:
        return db.con.execute("SELECT 1 FROM saints LIMIT 1").fetchone() is not None


def renew(syncer, rep) -> bool:
    """File the directory anew. False when it has to stay as it is for now."""
    old, http = syncer.db, syncer.http
    http.rely_on_kept(True)
    try:
        lost = _on_days(old, _download(syncer, rep))
        if lost:
            rep.log(f"The page{'s' if lost > 1 else ''} of {lost} day{'s' if lost > 1 else ''} could not be downloaded: "
                    "your directory stays as it is, and saintd tries again the next time it starts.")
            return False
        new = DB(Path(":memory:"))
        try:
            fresh = type(syncer)(syncer.cfg, new, http, syncer.tr)
            fresh.anew = True
            fresh.run_stages(rep, before_wikidata=lambda: carry(old, new))
            rep.stage("Moving over what was found out")
            carry(old, new)
            move_in(old, new)
            syncer._failures = fresh._failures
        finally:
            new.close()
    finally:
        http.rely_on_kept(False)
    return True


def _download(syncer, rep) -> set[tuple[str, int, int]]:
    """Get every page a build reads, so that it needs none later: the days that could not be had."""
    cfg, http = syncer.cfg, syncer.http
    missing: set[tuple[str, int, int]] = set()

    def get(source: str, days: list[tuple[int, int]], fetch):
        try:
            return fetch()
        except NetError as e:
            rep.log(f"{source}: {e}")
            missing.update((source, m, d) for m, d in days)

    others = [threading.Thread(target=f, daemon=True) for on, f in (
        (cfg["use_azbyka"], syncer._prefetch_azbyka), (cfg["use_ispovednik"], syncer._prefetch_ispovednik)) if on]
    for t in others:
        t.start()
    rep.stage("Getting the calendars again")
    first = dt.date(S.REF_YEAR, 1, 1)
    year = [(d.month, d.day) for d in (first + dt.timedelta(days=i) for i in range(366))]
    months = [(m, [x for x in year if x[0] == m]) for m in range(1, 13)]
    for t in [None] + (["greek"] if cfg["include_greek"] else []):
        for y in (S.REF_YEAR, S.REF_YEAR + 1):
            for m, days in months:
                get("orthocal", days, lambda: S.orthocal_month(http, y, m, t))
        for i, (m, d) in enumerate(year):
            rep.progress(i, len(year), f"{W.MONTHS[m - 1][:3]} {d}")
            get("orthocal", [(m, d)], lambda: S.orthocal_day(http, S.REF_YEAR, m, d, t))
    for t in others:
        t.join()
    if cfg["use_azbyka"]:
        for m, d in year:
            get("azbyka", [(m, d)], lambda: S.azbyka_day(http, m, d))
    if cfg["use_ispovednik"]:
        for m, days in months:
            get("ispovednik", days, lambda: IS.month(http, m))
    if cfg["use_wikical"]:
        pages = get("wikical", year, lambda: S.wiki_liturgics(http, lambda d, t: rep.progress(d, t, "day pages"))) or {}
        links = [e.link for w in pages.values() for e in W.parse_page(w) if e.link]
        if links and cfg["use_wikimedia"]:
            get("wikical", year, lambda: S.enwiki_qids(http, links, lambda d, t: rep.progress(d, t, "article links")))
    if cfg["use_wikidata_saints"] and cfg["use_wikimedia"]:
        get("wikidata", year, lambda: WD.fetch(http, lambda d, t: rep.progress(d, t, "queries")))
    return missing


def _on_days(db: DB, days: set[tuple[str, int, int]]) -> int:
    """On how many of these days of the calendars the directory has anything."""
    with db.lock:
        had = {tuple(r) for t in ("src_titles", "feasts")
               for r in db.con.execute(f"SELECT DISTINCT source, month, day FROM {t}")}
    return len(days & had)


def homes(old: DB, new: DB) -> dict[int, tuple[int, bool]]:
    """{an entry of the old directory: (its entry in the new one, were all its lines this one's?)}. The line an
    entry has its name from says where it went; one without lines, from Wikidata, is known by its item, and one
    whose lines the calendars have no more, by its key."""
    def named(source: str, title: str, name: str) -> bool:
        if source == "wikical":
            line = title.split(W.BELOW)[0]
            return name in (H.display_name(W.title_of(line)), H.display_name(W.name_of(line)))
        line = {"ru": title}
        return (ru.offline_english(line, ru.kind_of(line)) if source == "azbyka" else H.display_name(title)) == name

    with old.lock:
        rows = old.con.execute("SELECT id, key, name FROM saints").fetchall()
        lines: dict[int, list[tuple]] = {}
        for source, m, d, title, sid in old.con.execute("SELECT source, month, day, title, saint_id FROM src_titles"):
            lines.setdefault(sid, []).append((source, m, d, title))
    now = {tuple(r)[:4]: r[4] for r in new.con.execute("SELECT source, month, day, title, saint_id FROM src_titles")}
    keys = dict(new.con.execute("SELECT key, id FROM saints").fetchall())
    items = {q: r[0] for r in new.con.execute("SELECT id, qid, qid_hint FROM saints") for q in (r[1], r[2]) if q}
    out = {}
    for sid, key, name in rows:
        found = sorted((not named(x[0], x[3], name), ORDER.index(x[0]), x[1:3], now[x]) for x in lines.get(sid, ())
                       if x in now)
        if found:
            out[sid] = (found[0][3], len({to for _named, n, _day, to in found if ORDER[n] != "orthocal-life"}) <= 1)
        elif home := keys.get(key) or items.get(key.removeprefix("wd:")):
            out[sid] = (home, sid not in lines)
    return out


def carry(old: DB, new: DB) -> None:
    """Give the saints of the new directory what was found out about them since the old one was built: their
    Wikidata items, with all these tell, and names translated since. Nothing of an entry that held
    more than one saint: it may be the other's."""
    from .sync import russian_only
    where = homes(old, new)
    taken = {r[0]: r[1] for r in new.con.execute("SELECT qid, id FROM saints WHERE qid!=''")}
    with old.lock:
        rows = [dict(r) for r in old.con.execute("SELECT * FROM saints WHERE enrich_state!=0 OR icon_url!='' "
                                                 "ORDER BY (qid=''), id")]
    done: set[int] = set()
    for o in rows:
        sid, alone = where.get(o["id"], (0, False))
        n = new.get_saint(sid) if alone and sid not in done else None
        if n is None or (n["kind"] in PEOPLE) != (o["kind"] in PEOPLE) or taken.get(o["qid"], sid) != sid:
            continue
        done.add(sid)
        upd = {k: o[k] for k in ("icon_url", "icon_credit") if o[k]}
        if o["qid"]:
            taken[o["qid"]] = sid
            upd |= {k: o[k] for k in ("qid", "enrich_state", "enriched_at", "wikilabel", "description", "aliases",
                                      "born", "died", "image") if o[k]}
            if o["sitelinks"] not in ("", "{}"):
                upd["sitelinks"] = o["sitelinks"]
            for told, src in ((("gender",), "gender_src"), (("century",), "century_src"),
                              (("country", "place"), "country_src")):
                if o[src].startswith("wikidata"):
                    upd |= {k: o[k] for k in (*told, src)}
            more = [c for c in str_to_cats(o["categories"]) if c in _OCCUPATIONS]
            upd["categories"] = cats_to_str([*str_to_cats(n["categories"]), *more])
        elif o["enrich_state"] == 2 and not n["qid_hint"] and n["core"] == o["core"]:
            upd |= {"enrich_state": 2, "enriched_at": o["enriched_at"]}         # looked for, and not found
        if n["ru_text"] == o["ru_text"] and russian_only(n["sources"]) and russian_only(o["sources"]) \
                and (o["ru_mt"] or o["qid"]) and not (n["kind"] == "group" and ru.together_english(n["ru_text"])):
            upd |= {k: o[k] for k in ("name", "core", "ru_en", "ru_mt")}         # named by Wikidata, or translated
        if upd:
            new.update_saint(sid, upd, commit=False)
    new.commit()


def _found_out(old: DB, new: DB, where: dict[int, tuple[int, bool]], ids: dict[int, int]) -> dict[str, list[list]]:
    """The hymns, lives and articles looked up for the saints that are the same as before, under their
    numbers in the new directory (Ispovednik's and Wikipedia's only if they are of the same page still)."""
    def pages(db: DB) -> dict[int, tuple[str, str]]:
        return {r[0]: (r[1], r[2]) for r in db.con.execute("SELECT id, isp_id, qid FROM saints")}
    was, now = pages(old), pages(new)
    same = {sid: to for sid, (to, alone) in where.items() if alone}
    out: dict[str, list[list]] = {"stories": [], "lookups": [], "articles": []}
    for table, data in out.items():
        for r in old.con.execute(f"SELECT * FROM {table}"):
            sid, source = r["saint_id"], r["source"] if table != "articles" else ""
            if sid not in same or (table == "stories" and (source in _BUILT or DISAMBIGUATION in r["html"])):
                continue
            page = 0 if source.startswith("isp") else 1 if table == "articles" else None
            if page is None or was[sid][page] == now[same[sid]][page]:
                data.append([ids[same[sid]], *list(r)[1:]])
    return out


def move_in(old: DB, new: DB) -> None:
    """Put the new directory in the old one's place. A saint keeps the number of its old entry, so that a view
    that is open shows the same saint; and a saved saint the new directory has no entry for stays as it is."""
    where = homes(old, new)
    ids: dict[int, int] = {}
    for was, (sid, alone) in sorted(where.items(), key=lambda x: (not x[1][1], x[0])):
        ids.setdefault(sid, was)

    def rows(table: str) -> tuple[list[str], list[list]]:
        cur = new.con.execute(f"SELECT * FROM {table}")
        return [c[0] for c in cur.description], [list(r) for r in cur]

    with old.lock:
        top = old.con.execute("SELECT MAX(id) FROM saints").fetchone()[0] or 0
        saints, feasts, stories, titles = (rows(t) for t in ("saints", "feasts", "stories", "src_titles"))
        for r in saints[1]:
            if r[0] not in ids:
                top += 1
                ids[r[0]] = top
        kept = _found_out(old, new, where, ids)
        saved = [(ids[where[r[0]][0]], new.get_saint(where[r[0]][0])["key"], r[2]) if r[0] in where else tuple(r)
                 for r in old.con.execute("SELECT saint_id, saint_key, added_at FROM favorites ORDER BY added_at DESC")]
        stay = ",".join(str(r[0]) for r in saved if r[0] not in ids.values())
        try:
            old.con.execute("DELETE FROM src_titles")
            old.con.execute("DELETE FROM favorites")
            old.con.execute(f"DELETE FROM saints WHERE id NOT IN ({stay})")
            for table in ("feasts", "stories", "articles", "lookups"):
                old.con.execute(f"DELETE FROM {table} WHERE saint_id NOT IN ({stay})")
            for table, (cols, data) in (("saints", saints), ("feasts", feasts), ("stories", stories), ("src_titles", titles)):
                at = cols.index("id" if table == "saints" else "saint_id")
                for r in data:
                    r[at] = ids[r[at]]
                old.con.executemany(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})", data)
            for table, data in kept.items():
                for r in data:
                    old.con.execute(f"INSERT OR IGNORE INTO {table} VALUES({','.join('?' * len(r))})", r)
            old.con.executemany("INSERT OR IGNORE INTO favorites VALUES(?,?,?)", saved)
            old.con.commit()
        except BaseException:
            old.con.rollback()
            raise
        old._stats = None
