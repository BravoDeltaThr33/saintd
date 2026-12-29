"""Builds and enriches the local directory from the public APIs."""

from __future__ import annotations

import datetime as dt
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from html import escape
from itertools import combinations
from typing import Callable, Iterable

from . import heuristics as H
from . import ispovednik as IS
from . import match as M
from . import renew
from . import ru
from .lives import roles
from . import sources as S
from . import wdsaints as WD
from . import wikical as W
from .addenda import ADDENDA, SEXES, Addendum
from .db import COLLECTED, DB, NOT_OWN_DAY, SHORT_SQL, cats_to_str, dumps, loads, str_to_cats
from .match import NOT_NAMES as _NOT_NAMES
from .match import PLACE_WORD as _PLACE_WORD
from .match import RANKS as _RANKS
from .match import cat_conflict as _cat_conflict
from .match import greek_key as _greek_key
from .match import name_parts as _name_parts
from .match import names_similar as _names_similar
from .match import norm_tok as _norm_tok
from .match import tok_eq as _tok_eq
from .net import Cancelled, Http, NetError
from .text import _letters, fold, has_cyrillic, html_to_text, sig_tokens, translit
from .translate import TranslationError, Translator

BUILD_VERSION = "6"                     # 3: saints from Wikidata; 4: the Ispovednik calendar; 5, 6: told apart (renew.py)
PARTIAL_BUILD = "partial"              # some downloads failed: finish the build at the next start


@dataclass
class Report:
    """Callbacks the UI (or CLI) passes in to watch progress."""
    stage: Callable[[str], None] = lambda s: None
    progress: Callable[[int, int, str], None] = lambda d, t, msg: None
    log: Callable[[str], None] = lambda m: None


def occasion_of(title: str) -> str:
    t = H.expand(title)
    for rx, lab in ((r"^Repose of", "Repose"), (r"^Translation of the Relics", "Translation of relics"),
                    (r"^Uncovering of the Relics", "Uncovering of relics"), (r"^Relics of", "Relics"),
                    (r"^Finding of the relics", "Uncovering of relics"),
                    (r"^(?:Removal|Transfer|Return) of the (?:\w+ )?relics of", "Translation of relics"),
                    (r"^(?:Burning|Incineration) of the relics of", "Relics"),
                    (r"^Glorification of", "Glorification"), (r"^Burial of", "Burial"),
                    (r"^(?:Birth(?:day)?(?: \([^()]*\))? of|Nativity of St Nicholas)", "Birth"), (r"^Name Day of", "Name day"),
                    (r"^Synaxis of", "Synaxis"), (r"^Commemoration of", "Commemoration"),
                    (r"Перенесение (?:из \w+ в \w+ )?мощей", "Translation of relics"), (r"обретение мощей", "Uncovering of relics"),
                    (r"^Преставление", "Repose")):
        if re.search(rx, t, re.I):
            return lab
    return ""


def _relics_day(title: str | None) -> bool:
    """Is a commemoration the finding or the translation of a saint's relics, or his glorification (not
    his own day, whose date it may give)?"""
    return occasion_of(title or "") in ("Translation of relics", "Uncovering of relics", "Relics", "Glorification")


RUSSIAN_ONLY = ("|azbyka|", "|ispovednik|", "|azbyka|ispovednik|", "|ispovednik|azbyka|")


def russian_only(sources: str | None) -> bool:
    """Known only from the Russian calendars (Azbuka Very, Ispovednik), so named by the glossary."""
    return (sources or "") in RUSSIAN_ONLY


def _tokset(text: str) -> set[str]:
    return set(sig_tokens(text))


def _same_word(a: str, b: str) -> bool:
    """A surname or place spelled alike (Klepinin/Klepenin), not one that only begins the same
    way (Kalyazinsky/Kalita)."""
    return a == b or (len(a) >= 4 and a[:4] == b[:4] and SequenceMatcher(None, a, b).ratio() >= 0.75)


def _close_names(a: str, b: str) -> bool:
    """The same name allowing for spelling (Enravota/Enravot, Timotheus/Timothy), but not just
    alike (Epiphanius/Epitacius, Basil/Basilla)."""
    return a == b or (len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5] and _names_similar(a, b)
                      and abs(len(a) - len(b)) <= 2)


def _plain_key(title: str) -> str:
    """The words two titles of one saint share, without the relatives a saint is told by."""
    return H.dedupe_key(M.without_kin(H.core_name(title)))


def _sounds(words: list[str]) -> list[str]:
    """The words of a name as they sound: 'Constantin Brancoveanu', 'Constantine Brancoveanu'."""
    return [w if re.fullmatch(r"[ivx]+|\d+", w) else M.sound(w) for w in words]


def _first_key(words: list[str], sounds: bool) -> str:
    """Where a name is kept in the index of names: by its first word, as written or as it sounds."""
    return f"~{words[0]}" if sounds else words[0]


def _days_apart(a: tuple[int, int], b: tuple[int, int]) -> int:
    """Between two days of the church year (a leap year's), the short way round."""
    n = abs((dt.date(2024, *a) - dt.date(2024, *b)).days)
    return min(n, 366 - n)


def _core_key(name: str | None) -> str:
    """A saint's name without titles, folded, for "the same saint on another day": only names of
    two words or more ("Pachomius the Great"), as a single name is shared by many."""
    if not name or has_cyrillic(name):
        return ""
    key = " ".join(re.sub(r"[^\w\s]", " ", fold(H.match_core(name))).split())
    return key if len(key.split()) >= 2 else ""


def _members(name: str) -> list[str]:
    """The words of a name that may name someone, normalised, in order: the names in a group,
    surnames in parentheses, places; not titles and ranks."""
    return [_norm_tok(t) for t in re.findall(r"[A-Za-z][A-Za-z']+", H.expand(name))
            if fold(t) not in _NOT_NAMES and fold(t) not in _RANKS]


_SEGMENTS = re.compile(r"[,;&]|\band\b|\bwith\b", re.I)


def _same_first(a: str, b: str) -> bool:
    """The same first name, spelled either way (Sergii/Sergius, Theodoros/Theodorus), but not a
    like one (Theodosius/Theodotus, Peter/Petersburg, Basil/Basilla)."""
    def stem(t: str) -> str:
        t2 = re.sub(r"(?:ius|ios|ii|iy|ij|us|os|as|es|is|y)$", "", t.replace("f", "t"))
        return t2 if len(t2) >= 3 else t
    return stem(a) == stem(b) or (len(a) >= 6 and a[:4] == b[:4] and a.endswith("a") == b.endswith("a")
                                  and SequenceMatcher(None, a, b).ratio() >= 0.85)       # Golinduch/Golinduc


def _group_names(name: str) -> tuple[list[tuple[str, list[str]]], list[str]]:
    """The people a commemoration names, each as (first name, their surname or other words), and
    the words said of them all: what comes before a colon, and phrases with 'of' or 'in'.
    'Venerables Nicephorus and Gennadius, Vazheozersky' -> ([('nicephorus', []), ('gennadius', [])],
    ['bajeozer'])."""
    head, _, rest = H.expand(name).rpartition(":")
    people: list[tuple[str, list[str]]] = []
    shared = [_norm_tok(t) for t in re.findall(r"[A-Za-z][A-Za-z']+", head)
              if fold(t) not in _NOT_NAMES and fold(t) not in _RANKS]
    rest = re.sub(r"\(([^()]*)\)", lambda m: " " if m.group(1).strip() in WD.ENGLISH_NAMES else f" {m.group(1)} ",
                  rest)
    for seg in _SEGMENTS.split(rest):        # '(Theodora)' is another name; '(Bukharin)' a surname
        toks = [t for t in re.findall(r"[A-Za-z][A-Za-z']+", seg)
                if fold(t) not in _NOT_NAMES and fold(t) not in _RANKS and not re.fullmatch(r"[IVX]+", t)]
        if not toks:
            continue
        if re.match(r"\s*(?:of|in|at|from)\b", seg, re.I) or _PLACE_WORD.search(toks[0]):
            shared += [_norm_tok(t) for t in toks]
        else:
            people.append((_norm_tok(toks[0]), [_norm_tok(t) for t in toks[1:]]))
    return people, shared


def _name_then(members: list[str], first: str, others: list[str], within: int = 5) -> bool:
    """Does a name have this first name with this surname or place a few words on, or anywhere
    before it, as a group's place is ('Paul Komelsky (Obnorsky)' has Paul of Obnora, 'Royal
    Martyrs of Russia: ... Anastasia' has Anastasia of Russia; a surname further on, another
    member's, does not count)."""
    for i, t in enumerate(members):
        if _names_similar(first, t) and any(_same_word(o, u) for o in others
                                            for u in members[:i] + members[i + 1:i + 1 + within]):
            return True
    return False


_PATRONYMIC = re.compile(r"(?:ovic|evic|ovich|evich|ovna|evna|ichna)$")


def _plain_name(name: str) -> str:
    """A name without the ranks it begins with ('Patriarch Methodios I'), 'the Neomartyr', or a
    patronymic, the first name first ('Michael Aleksandrovich Berezin', 'Kharitonov Ivan
    Mikhaylovich' -> 'Ivan Kharitonov')."""
    words = re.sub(r"\s+the\s+(?:Neo-?martyr|New[- ]Martyr)\b", "", name, flags=re.I).split()
    while len(words) > 1 and fold(words[0]).strip(",.") in _RANKS:
        words.pop(0)
    plain = [w for w in words if not w.startswith("(")]
    if len(plain) == 3 and _PATRONYMIC.search(fold(plain[2])):
        return f"{plain[1]} {plain[0].rstrip(',')}"
    if len(words) == 3 and _PATRONYMIC.search(fold(words[1])):
        del words[1]
    return " ".join(words)


_GREAT_MARTYR = re.compile(r"great[- ]?martyr", re.I)
UNCOMMON = 12       # saints sharing a first name, at most, for a first name on the same day to tell


def _name_words(*texts: str | None) -> set[str]:
    """The significant words of English names (titles and small words left out), spelled alike."""
    out: set[str] = set()
    for t in texts:
        if t and not has_cyrillic(t):
            out.update(w for w in sig_tokens(t) if len(w) > 2)
    return out


def _named(english: str, kind: str) -> str:
    """The name of an entry: of the saint, also when all the calendar has is a day of the relics."""
    return H.without_occasion(english) if kind in ("saint", "group") else english


def _filed_as(s) -> str:
    """The name an entry was filed under: the glossary's, before _stage_names gave it Wikipedia's."""
    return (_named(s["ru_en"], s["kind"]) if s["ru_en"] and "|orthocal|" not in s["sources"] else "") or s["name"]


def _tells(name: str, kind: str) -> bool:
    """Does a name say more than titles and a first name: a surname, a place, whose son?"""
    who = M.who(name, kind)
    return bool(who.words or who.more or who.houses or re.search(r"\([A-Z]", name) or M.without_kin(name) != name)


def _spelled(name: str, others: list[str], least: int) -> str:
    """A name by the glossary, with first names that it can only spell out as they are in English: 'Akepsim of
    Antioch', whom Wikipedia calls 'Acepsimas'."""
    for first in M.people_in(name):
        if first not in _ENGLISH_NAMES:
            alike = [x for x in others if M.name_level(first, x) >= least]
            if alike:
                best = max(alike, key=lambda x: SequenceMatcher(None, first.lower(), fold(x)).ratio())
                name = re.sub(rf"\b{re.escape(first)}\b", best, name, count=1)
    return name


_ENGLISH_NAMES = set(ru.NAMES.values())


def _english_name(kind: str, lines: list[tuple[bool, str]], russian: str) -> str:
    """What Wikipedia's calendar calls an entry that the OCA's has not: the fullest name of the saint's own day,
    if can be one that the Russian calendars have too (`lines`: is it one, and the text). The glossary's name stays
    when it tells more ('New Hieromartyr Alexander, Priest' is Alexander Telemakov, 'New Hieromartyrs' are twenty)."""
    found, people, mine = [], [], M.people_in(russian)
    # 'Benjamin, Metropolitan of Petrograd, and with him …': Wikipedia lists him below the line that has the others
    leader = mine[0] if mine and re.search(r"\bwith (?:him|her|them)\b", russian) else ""
    many = re.compile(r" \((?:[^(),]+, ){2,}[^(),]+\)")      # 'of Syamzha (Syadem, Syandema, Syandemsk, Syandemsky)'
    for n, (both, text) in enumerate(lines):
        title = W.title_of(text)
        says, full = H.classify_kind(title), H.without_occasion(W.all_named(text))
        if says in ("saint", "group"):
            people += M.people_in(full)
        if says == kind or ((kind, says) == ("group", "saint") and re.search(r"\b(?:and|with)\b", full)):
            name = many.sub("", H.display_name(W.name_of(text) if says == kind else full))
            found.append((occasion_of(title) in NOT_OWN_DAY, not both, -min(len(name), 70), n, name, full))
    for *_order, name, full in sorted(found):
        if not russian or (kind == "saint" and (_tells(name, kind) or not _tells(russian, kind))):
            return name
        named = M.people_named(full) if len(mine) < 3 else M.people_in(full)        # (Bulgaria is no one's name)
        if kind == "group" and (not leader or any(M.name_level(leader, x) for x in named)) \
                and (len(named) >= len(mine) or (not named and not M.names_no_one(name))):
            return name
    return _spelled(russian, people, 1 if kind == "saint" else 2)


_FROM_EVERYWHERE = re.compile(r"(?i)^(?:the )?synaxis of\b.*\b(?:twelve|seventy|military|martyred)\b")
_AROUND_FEAST = re.compile(r"(?:Forefeast|Afterfeast|Leavetaking|Eve) of\b")

# saints whom the calendars tell by different words, checked by hand: the first name, words one of which
# marks the saint among the namesakes of the day, and the days ('Theodosios of Antioch' is 'Theodosius of
# Skopelos in Cilicia', who came from Antioch; 'Makarios of Chios' is the martyr of Kios in Bithynia)
_ONE_SAINT = [
    ("Euthymius", "Vatopedi", (1, 4)), ("Theodosius", "Antioch Skopelos", (2, 5)), ("Eudokia", "Heliopolis Samaritan", (3, 1)),
    ("Vadim", "", (4, 9)), ("Glaphyra", "", (4, 26)), ("Memnon", "", (4, 28), (4, 29)), ("Hierax", "", (5, 5), (5, 8)),
    ("Bessarion", "Egypt", (6, 6), (6, 17)), ("Barbarus", "Lucan Epirus", (5, 6)), ("Barbarus", "", (5, 15)), ("Vukasin", "", (5, 16)),
    ("Nicodemus", "Albania Elbasan", (7, 11)), ("Theophanes", "Macedonia Docheiariou", (8, 19)),
    ("Nicholas", "Sikelion Sicilian", (8, 23)), ("Ammon", "Egypt Nitria", (10, 4)), ("Macarius", "Chios Athos", (10, 6)),
    ("Alexis", "Urazov Voronezh", (10, 21)), ("Tabitha", "", (10, 25)), ("Paraskeva", "Pyatnitsa Iconium", (10, 28)),
    ("Gregentius", "", (12, 19)), ("Iakovos", "Tsalikis", (11, 22), (11, 8)),
    ("David", "Dvin Echmiadzin", (12, 23)), ("Rostislav", "Moravia", (10, 28), (5, 11)),
    ("Jonah", "Pechenga", (12, 15), (12, 25)), ("Macarius", "Kalogeras", (1, 16), (1, 17)),
]
# and companies of saints whom they call by different names, or keep on different days: words of a line of each
_ONE_GROUP = [[((int(p[:2]), int(p[3:5])), p[6:]) for p in row.split(" ; ")] for row in """\
01-05 Andrei (Andrew) Zimin ; 01-06 Андрея (Зимина)
01-24 новомучеников и исповедников Церкви Русской ; 01-25 Confessors of the Russian Orthodox Church ; 02-07 New Martyrs of Russia
02-06 Faustus, Basil and Lucianus ; 10-25 Faustus, Basil and Lucianus
02-11 Saturninus, Dativus, Felix, Ampelius ; 02-12 Prima, Ampelius, Dativus
02-14 12-ти греков ; 02-27 Greek Architects of the Kiev Caves
03-02 Four Hundred and Forty Martyrs of Lombardy ; 03-02 440 Италийских
03-07 Codratus (Quadratus), Saturninus ; 03-10 Codratus, Saturninus
03-07 Seven Hieromartyrs of Cherson ; 03-07 в Херсонесе епископствовавших
03-11 Trophimus and Thalus ; 03-16 Trophimus and Thalus
03-20 Slain at St Sabbas ; 03-20 во обители св. Саввы убиенных
03-21 Philemon and Domninus ; 03-26 Philemon and Domninus
04-03 Елпидифора, Дия ; 04-03 Dius, Bithonius
04-04 Agathopodes, a deacon, and Theodulus ; 04-05 Agathopedes, Theodulus
04-04 Фервуфы девы ; 04-04 Virgin-martyr Pherbutha
04-04 Theonas, Symeon, and Fervinus ; 04-05 Theonas, Symeon, and Phorbinus
04-05 Theodora and Martyr Didymus ; 05-27 Theodora and Didymus
04-10 Daou Pentelis ; 04-10 в Дау Пендели
04-28 Zeno, Eusebius, Neon ; 04-29 Zeno, Eusebius, Neon
05-07 Fathers of Georgia ; 05-07 Зедазнийского
05-21 King Constantine Brancoveanu ; 08-16 King Constantin Brâncoveanu
06-04 Mary and Martha, sisters of St Lazarus ; 06-04 Марфы и Марии, сестер
06-06 Новидунских ; 06-06 at Noviodunum
06-10 Theophanes & Pansemne ; 06-10 Феофана Антиохийского
06-10 first Chinese priest ; 06-11 222 Chinese New Martyrs
06-25 Леонии (Леониды), Ливии ; 06-25 Libya, Leonis, and Eutropa
06-30 Synaxis of the Twelve Apostles ; 06-30 All-Praised Twelve
07-08 Феодора Распопова ; 07-08 Theodore Raspopov
08-23 38 Martyrs of Thrace ; 08-23 Severus, Memnon the Centurion
09-02 Ammon & Aeithalas ; 09-02 Aeithalas and Ammon
09-02 3628-ми в Никомидии ; 09-04 3608 (or 3628) Martyrs of Nicomedia
09-04 Вавилы, епископа Великой Антиохии ; 09-04 Christodoula and her sons
09-04 Thathuil and Bebaia ; 09-05 Фифаила и сестры его ; 09-05 Sarbel and his sister
09-05 Juventinus and Maximinus ; 10-09 Juventinus and Maximinus
09-05 Prophet Zachariah and Elizabeth ; 09-06 Zacharias and Righteous Elizabeth
09-08 Иоанна (1957) и Георгия, в схиме ; 09-08 Ioane (Maisuradze)
09-11 Serapion, Cronides ; 09-13 Serapion, Cronides
09-20 Hypatius and Andrew, Confessors ; 09-21 Ипатия, епископа, и Андрея
09-25 Испанской и Португальской ; 10-05 in the Iberian Peninsula
10-01 царя Иверского Мириана ; 10-01 King Mirian III
10-01 36-ти преподобномучеников ; 10-02 36 fathers with him
10-07 Ninety-nine Fathers of Crete ; 10-07 98 Venerable Fathers of Crete
10-10 старцев Оптинских ; 10-11 Startsi of Optina
10-25 Мартирия затворника ; 10-25 Saint Martyrius, recluse
10-29 Claudius, Asterius, Neon, and Theonilla ; 10-30 Neon and Neonilla
11-02 Eudoxios (Eudoxius), Agapios ; 11-03 Atticus, Agapius, Eudoxius
11-04 Hermas, Patrobas, Linus ; 11-05 Patrobas, Hermas, Linus
11-12 Anthony, Zevinus, Germanus ; 11-13 Antoninus, Nicephorus
11-14 Justinian ; 11-15 Emperor Justin and Theodora
11-15 Елпидия, Маркелла ; 11-16 Elpidius, Marcellus, Eustochius and Companions
11-17 Ацискла и Виктории ; 11-17 Acisclus and Victoria
11-24 Augusta (Faustina) the Empress ; 11-25 Augusta (Faustina) the Empress
11-24 Greatmartyr Catherine ; 11-25 Most Wise Catherine
11-28 Irenarchus and Seven Women ; 11-28 Иринарха Севастийского ; 11-28 Acacius, Martyr Irenarchus
12-07 Martyrs of Africa ; 12-08 62-х иереев ; 12-08 362 Martyrs of Africa
12-16 Кольских святых ; 12-15 Saints of Kola
12-19 Boniface and Righteous Aglaida ; 12-19 Вонифатия Тарсийского""".splitlines()]
# and saints whom only their days tell apart: Ammonas, the disciple of St Anthony, and Ammon of Nitria
_TWO_SAINTS = [("Ammon", (1, 26), (10, 4))]


def _ru_who(e: dict, kind: str, english: str = "") -> M.Who:
    """What a line of a Russian calendar says of its saint."""
    english = english or ru.offline_english(e, kind)
    who = M.who(english, kind, dated=M.of_first(e["ru"]) if kind == "saint" else e["ru"], sex=ru.gender_of(e, kind),
                relics=_relics_day(e["ru"]),
                event=bool(occasion_of(e["ru"])),
                cats=H.categories_for(f"{ru.title_of(e['ru'])[0]} {english}", kind))
    also = re.search(r"\b([А-ЯЁ][а-яё]+) \(([А-ЯЁ][а-яё]+)\)", e["ru"])          # 'мц. Анфисы (Анфусы) Новой'
    if also and who.firsts:
        first, other = (ru.ru_word_english(x) for x in also.groups())
        if M.name_level(who.firsts[0], first) and M.name_level(first, other) and other not in who.firsts:
            who.firsts.append(other)
    if (e.get("slug") or "").startswith("sv-"):
        who.pages.add(e["slug"])
    return who


def _wc_who(text: str, links: tuple[str, ...] = (), members: Iterable[str] = ()) -> M.Who:
    """What a line of Wikipedia's calendar says of its saint, or of its group and the `members`
    listed under it."""
    first, *told = text.split(W.BELOW)              # 'Nine martyrs at Cyzicus', and the line below it
    title = W.title_of(first)
    relics = _relics_day(title)
    kind = H.classify_kind(title)
    if kind == "memorial" and occasion_of(title) == "Repose":       # 'Repose of Elder Daniel of Katounakia'
        kind = H.classify_kind(re.sub(r"(?i)^repose of (?:the )?", "St ", title))
    who = M.who(title, kind, text=text, dated=text if relics else title, relics=relics,
                event=bool(occasion_of(title)), links=links)
    if kind == "group":
        who.name_members([*told, *members])
    names = M.people_named(H.expand(first))         # 'Emperor Constantine (337), and Empress Helena, his mother',
    if len(names) > 1 >= len(who.names):            # 'Martyrs Theodulus, Reader, and Agathopodes, Deacon'
        who.names = names
    return who


def _pronoun_gender(text: str, default: str) -> str:
    """Female when the description speaks of the saint as 'she'/'her'."""
    t = f" {fold(H.OF_A_WOMAN.sub('', text))} "
    she = len(re.findall(r"\b(she|her|herself|nun|abbess|virgin|widow|wife|daughter|queen|princess|empress)\b", t))
    he = len(re.findall(r"\b(he|his|him|himself|monk|abbot|bishop|priest|husband|son|king|prince|emperor)\b", t))
    return "Female" if she > he else default


def _norm_title(t: str) -> str:
    t = (t or "").replace("_", " ").strip()
    return t[:1].upper() + t[1:]


def _first_tok(text: str) -> str:
    fn = H.first_name(H.core_name(text)) if not has_cyrillic(text) else text.split()[0]
    return _letters(fold(fn))[:4]


class Syncer:
    def __init__(self, cfg, db: DB, http: Http, translator: Translator) -> None:
        self.cfg = cfg
        self.db = db
        self.http = http
        self.tr = translator
        self.lock = threading.Lock()      # one build/enrich at a time
        self._failures = 0
        self.anew = False                 # filing an older directory anew (renew.py): the calendars' lines tell
        #                                   who is who, whatever items were found for its entries
        self._labels: dict[str, str] = {}
        self._day_names: dict[tuple[int, int], dict[str, int]] = {}
        self._book: dict[int, M.Who] = {}
        self._said: list[tuple] = []                 # Wikipedia's lines: the day, the line, whom it names
        self._bridges: list[tuple[int, int]] = []    # pairs of entries that one of its lines names both
        self._joined: set[int] = set()               # the entries that others became part of

    # ============================================================ who is who
    @staticmethod
    def _line_who(source: str, title: str) -> M.Who | None:
        """What a calendar line the directory remembers says of its saint."""
        if source in ("orthocal", "orthocal-life"):
            return M.who(title, H.classify_kind(title), relics=_relics_day(title), event=bool(occasion_of(title)))
        if source == "azbyka":
            e = {"ru": title}
            return _ru_who(e, ru.kind_of(e))
        if source == "wikical":
            return _wc_who(title)
        return None                                 # (Ispovednik's lines are numbers)

    def _load_book(self) -> None:
        """What every calendar line says of the saint it is filed under, for telling a namesake
        from the same saint: in the lines' own words, or, without any, the entry's."""
        self._book = {}
        with self.db.lock:
            lines = self.db.con.execute("SELECT source, title, saint_id FROM src_titles").fetchall()
            linked = self.db.con.execute("SELECT id, qid, qid_hint, sitelinks, az_slug FROM saints WHERE qid!='' "
                                         "OR qid_hint!='' OR az_slug LIKE 'sv-%' OR sitelinks LIKE '%enwiki%'"
                                         ).fetchall()
            grouped = self.db.con.execute("SELECT id, members FROM saints WHERE kind='group' AND members!=''").fetchall()
        for r in lines:
            self._note(r["saint_id"], self._line_who(r["source"], r["title"]))
        for r in grouped:
            self._who(r["id"]).name_members(r["members"].split(" | "))
        for r in linked:
            en = _norm_title((loads(r["sitelinks"] or "{}", {}) or {}).get("enwiki") or "")
            self._who(r["id"]).links |= {x for x in (r["qid"], r["qid_hint"], en) if x}
            self._who(r["id"]).pages |= {r["az_slug"]} if r["az_slug"].startswith("sv-") else set()

    def _note(self, sid: int, who: M.Who | None) -> None:
        """One more commemoration of an entry."""
        if who is None:
            return
        book = self._book.get(sid) or M.Who(kind=(self.db.get_saint(sid) or {}).get("kind") or who.kind)
        if M.same_kind(book, who) or book.kind == "group":
            book.join(who)                          # ('Sava I, Arsenius I ... of Serbia' is not all Sava's)
            self._book[sid] = book

    def _who(self, sid: int) -> M.Who:
        """What is known of an entry."""
        if sid not in self._book:
            for source in ("orthocal", "azbyka", "wikical"):
                for _m, _d, title in self.db.src_days(sid, source):
                    self._note(sid, self._line_who(source, title))
        if sid not in self._book:
            s = self.db.get_saint(sid) or {}
            who = M.who(s.get("name") or "", s.get("kind") or "saint", text=s.get("ru_en") or "",
                        sex=s.get("gender") or "")
            if not who.dates and s.get("year_hint"):
                who.dates = [(s["year_hint"], s["year_hint"])]
            elif not who.dates and s.get("century") and s.get("century_src") != "life":
                who.dates = [M.century_span(s["century"])]
            self._book[sid] = who
        return self._book[sid]

    # ============================================================ helpers
    def _day_index(self) -> dict[tuple[int, int], list[dict]]:
        idx: dict[tuple[int, int], list[dict]] = {}
        with self.db.lock:
            rows = self.db.con.execute(
                "SELECT s.id, s.key, s.name, s.core, s.kind, s.az_slug, s.ru_text, s.isp_id, f.month, f.day "
                "FROM saints s JOIN feasts f ON f.saint_id=s.id").fetchall()
        for r in rows:
            idx.setdefault((r["month"], r["day"]), []).append(dict(r))
        return idx

    def _find_same_person(self, title: str, month: int, day: int, who: M.Who, by_first: dict[str, list],
                          sure: bool = True, but: int | None = None) -> int | None:
        """The entry of the same saint kept on another day (other than `but`): of the same name, or of
        one that says less or more ('Gregory Palamas', 'Gregory Palamas, Archbishop of Thessalonica');
        of a name that only sounds the same when both give the same year ('Constantin Brancoveanu').
        Without `sure`, a name kept on days near each other, or for its relics, is enough."""
        key, plain = H.dedupe_key(title), _plain_key(title).split()
        if who.kind not in ("saint", "group") or not plain or M.names_no_one(" ".join(plain)):
            return None                             # ('New Hieromartyrs (1937)': on many days)
        found = set()
        for sounds, mine in ((False, plain), (True, _sounds(plain))):
            for other_key, other, sid in by_first.get(_first_key(mine, sounds), []):
                small, big = sorted((set(mine), other), key=len)
                same = small == big if sounds else other_key == key
                if sid != but and (same or (who.kind == "saint" and len(small) >= 2 and small <= big)):
                    found.add((sounds, not same, sid, len(small) < 2))
        for sounds, _less, sid, bare in sorted(found):
            other = self._who(sid)
            near = any(_days_apart((month, day), d) <= 7 for d in self._days_of(sid))
            if sounds and not M.same_late_year(who, other):
                continue
            if M.told_alike(who, other) if sure and not who.event else M.one_saint(who, other, near=near, bare=bare):
                return sid
        return None

    @staticmethod
    def _index_name(by_first: dict[str, list], key: str, name: str, sid: int) -> None:
        """Keep an entry for _find_same_person, by the first word of a name it goes by, as it is
        written and as it sounds."""
        base = re.sub(r"^wc:", "", key.split("#")[0].rstrip("+"))
        if not base or ":" in base:                 # az:..., isp:..., wd:...: a page or a number, not a name
            base = H.dedupe_key(name)
        plain = _plain_key(name).split() if M.without_kin(name) != name else base.split()
        for sounds, words in ((False, plain), (True, _sounds(plain))):
            if words:
                entry, kept = (base, set(words), sid), by_first.setdefault(_first_key(words, sounds), [])
                if entry not in kept:
                    kept.append(entry)

    def _days_of(self, sid: int) -> list[tuple[int, int]]:
        return [(f["month"], f["day"]) for f in self.db.feasts(sid)]

    def upsert(self, month: int, day: int, title: str, source: str, keys: dict, by_first: dict,
               extra: dict | None = None) -> int:
        name = H.display_name(title)
        kind = H.classify_kind(title)
        key = H.dedupe_key(title) or name.lower()
        if kind in ("feast", "icon", "memorial"):
            key = f"{kind}:{key}"
        occ = occasion_of(title)
        sid = self.db.src_title(source, month, day, title)
        if sid is None:
            sid = keys.get(key) if kind not in ("saint", "group") else self._find_same_person(
                title, month, day, self._line_who(source, title) or M.who(title, kind), by_first, sure=False)
        if sid is None:                     # same name already filed on this day (earlier build)
            sid = self._day_names.get((month, day), {}).get(name)
        if sid is None:
            cnt = H.country_from_name(title)
            cent = H.century_from_title(title) if occ in ("", "Repose") else None
            fields = {
                "key": key, "name": name, "core": H.core_name(title), "kind": kind,
                "gender": H.gender_guess(title, kind), "gender_src": "name",
                "century": cent, "century_src": "calendar" if cent is not None else "",
                "year_hint": None if occ and occ != "Repose" else H.year_from_title(title),
                "country": cnt[0] if cnt else "Unknown", "country_src": "name" if cnt else "",
                "place": cnt[1] if cnt else "",
                "categories": cats_to_str(H.categories_for(title, kind)),
                "sources": f"|{source}|",
            }
            if extra:
                fields.update(extra)
            if self.db.saint_by_key(key):
                key = f"{key}#{month}-{day}"
                fields["key"] = key
            sid = self.db.insert_saint(fields)
            keys[key] = sid
            if kind in ("saint", "group"):
                self._index_name(by_first, key, name, sid)
        else:
            cur = self.db.get_saint(sid) or {}
            upd: dict = {}
            if not occ:
                labels = [f["label"] for f in self.db.feasts(sid)]
                if labels and all(labels):          # so far only known from relics/repose feasts
                    upd["name"] = name
                    upd["core"] = H.core_name(title)
                if cur.get("year_hint") is None:
                    yh = H.year_from_title(title)
                    if yh:
                        upd["year_hint"] = yh
            if cur.get("century") is None and occ in ("", "Repose"):
                c = H.century_from_title(title)
                if c is not None:
                    upd["century"], upd["century_src"] = c, "calendar"
            cats = str_to_cats(cur.get("categories", "")) + H.categories_for(title, kind)
            upd["categories"] = cats_to_str(cats)
            if f"|{source}|" not in cur.get("sources", "|"):
                upd["sources"] = cur.get("sources", "|") + f"{source}|"
            self.db.update_saint(sid, upd, commit=False)
        self.db.add_feast(sid, month, day, occ, source, commit=False)
        self.db.put_src_title(source, month, day, title, sid)
        self._day_names.setdefault((month, day), {}).setdefault(name, sid)
        self._note(sid, self._line_who(source, title))
        return sid

    def _indexes(self) -> tuple[dict, dict]:
        keys: dict[str, int] = {}
        by_first: dict[str, list] = {}
        self._day_names = {}
        with self.db.lock:
            for r in self.db.con.execute("SELECT s.id, s.name, f.month, f.day FROM saints s "
                                         "JOIN feasts f ON f.saint_id=s.id").fetchall():
                self._day_names.setdefault((r["month"], r["day"]), {}).setdefault(r["name"], r["id"])
            people = {}
            for r in self.db.con.execute("SELECT id, key, name, kind, ru_en, sources FROM saints").fetchall():
                keys[r["key"]] = r["id"]
                if r["kind"] in ("saint", "group"):
                    people[r["id"]] = r["name"]
                    self._index_name(by_first, r["key"], r["name"], r["id"])
                    if (english := _filed_as(r)) != r["name"]:
                        self._index_name(by_first, "", english, r["id"])
            for r in self.db.con.execute("SELECT DISTINCT source, title, saint_id FROM src_titles "
                                         "WHERE source IN ('orthocal', 'wikical')").fetchall():
                title = W.title_of(r["title"].split(W.BELOW)[0]) if r["source"] == "wikical" else r["title"]
                if r["saint_id"] in people and title != people[r["saint_id"]]:
                    self._index_name(by_first, "", title, r["saint_id"])
        return keys, by_first

    # ============================================================ build
    def build(self, rep: Report) -> None:
        with self.lock:
            self.http.stop.clear()
            if renew.outdated(self.db):              # filed by an older saintd: anew, beside the old one
                if not renew.renew(self, rep):
                    self.db.set_meta("build_version", PARTIAL_BUILD)
                    return
            else:
                self.db.set_meta("filing", renew.FILING)
                self.run_stages(rep)
            with self.db.lock:
                people = self.db.con.execute("SELECT COUNT(*) FROM saints").fetchone()[0]
            if not people:
                raise NetError("no calendar could be downloaded. Check the internet connection; the build "
                               "starts again the next time you open saintd (or press Ctrl+B).")
            # a build with failed downloads is completed at the next start
            self.db.set_meta("filing", renew.FILING)
            self.db.set_meta("build_version", BUILD_VERSION if not self._failures else PARTIAL_BUILD)
            self.db.set_meta("built_at", time.time())
            self.db.relink_favorites()              # saved saints survive a rebuild
            if self._failures:
                rep.log(f"{self._failures} downloads failed; they are tried again the next time saintd starts "
                        f"(or press Ctrl+B).")
            rep.stage("Directory ready")

    def run_stages(self, rep: Report, before_wikidata: Callable[[], None] = lambda: None) -> None:
        """File the calendars' lines, one calendar after the other."""
        self._failures = 0                           # downloads that failed (counted by the stages)
        self._said, self._bridges = [], []
        self._load_book()
        trads: list[str | None] = [None] + (["greek"] if self.cfg["include_greek"] else [])
        self._stage_calendar(rep, trads)
        pre = pre_isp = None
        if self.cfg["use_azbyka"]:
            # fetch the Russian calendar in parallel (different host) while lives download
            pre = threading.Thread(target=self._prefetch_azbyka, daemon=True)
            pre.start()
        if self.cfg["use_ispovednik"]:
            pre_isp = threading.Thread(target=self._prefetch_ispovednik, daemon=True)
            pre_isp.start()
        self._stage_lives(rep, trads)
        if self.cfg["use_azbyka"]:
            if pre:
                pre.join()
            self._stage_azbyka(rep)
        if self.cfg["use_ispovednik"]:
            if pre_isp:
                pre_isp.join()
            self._stage_ispovednik(rep)
        if self.cfg["use_wikical"]:
            self._stage_wikical(rep)
        self._stage_merge(rep)
        self._stage_names()
        before_wikidata()
        if self.cfg["use_wikidata_saints"] and self.cfg["use_wikimedia"] and (new := self._stage_wikidata(rep)):
            if self._stage_merge(rep, new):         # ('Peter Atroeli' is Peter of Atroa)
                self._stage_names()
        if self.cfg["use_collections"]:
            self._stage_addenda(rep)

    def _stage_merge(self, rep: Report, among: set[int] | None = None) -> int:
        """One saint in three calendars, or on several days, becomes one entry (only the entries `among`,
        and others with them, if given). What is known of two together may tell that a third is the same
        saint, so this goes on until nothing more is joined. Returns how many entries are no more."""
        rep.stage("Merging duplicates")
        self._joined = set()
        merged = self._join_known() + self._join_days() + self._join_twins(self._bridges, lambda a, b: not M.clash(a, b)) \
            + self._join_same_day(among)
        while True:
            if self.http.stop.is_set():
                raise Cancelled()
            if not self._joined:                    # the rule that knows least comes when the others are done
                merged += self._join_namesakes()
                if not self._joined:
                    break
            changed, self._joined = self._joined, set()
            merged += self._join_days()
            merged += self._join_same_day(changed | self._joined)
        if merged:
            rep.log(f"Merged {merged:,} entries kept twice.")
        return merged

    def _stage_names(self) -> None:
        """Wikipedia's calendar has the English names of the saints that the OCA's has not (the glossary makes
        'Gregory Tursky' of Gregory of Tours), and Search finds each saint by all the names it gives."""
        lines: dict[int, list[tuple[bool, str]]] = {}
        with self.db.lock:
            russian = {tuple(r) for r in self.db.con.execute(
                "SELECT saint_id, month, day FROM src_titles WHERE source IN ('azbyka', 'ispovednik')")}
            for r in self.db.con.execute("SELECT saint_id, month, day, title FROM src_titles WHERE source='wikical' "
                                         "ORDER BY month, day, title"):
                lines.setdefault(r["saint_id"], []).append((tuple(r)[:3] in russian, r["title"].split(W.BELOW)[0]))
        for sid, told in lines.items():
            s = self.db.get_saint(sid) or {}
            if s.get("kind") not in ("saint", "group"):
                continue
            upd: dict = {}
            if "|orthocal|" not in s["sources"]:
                name = ru.together_english(s["ru_text"]) if s["kind"] == "group" else ""       # (a synaxis)
                name = name or _english_name(s["kind"], told, _named(s["ru_en"], s["kind"])) or s["name"]
                if name != s["name"]:
                    upd = {"name": name, "core": H.core_name(name)}
            known, called = set(sig_tokens(upd.get("name", s["name"]))), []
            for full in dict.fromkeys(H.display_name(W.all_named(text)) for _both, text in told):
                if not known.issuperset(words := sig_tokens(full)):
                    known.update(words)
                    called.append(full)
            if " | ".join(called) != s["called"]:
                upd["called"] = " | ".join(called)
            if upd:
                self.db.update_saint(sid, upd, commit=False)
        self.db.commit()

    def _join_known(self) -> int:
        """Join the entries of each saint that _ONE_SAINT names, and of each group in _ONE_GROUP."""
        merged, days, known = 0, self._day_index(), []
        for name, marks, *on in _ONE_SAINT:
            told = [M.norm_tok(w) for w in marks.split()]
            known.append([c["id"] for day in on for c in days.get(day, ()) if c["kind"] in ("saint", "memorial")
                          and self._told_by(c["id"], name, told)])
        for one in _ONE_GROUP:
            known.append([c["id"] for day, words in one for c in days.get(day, ()) if c["kind"] in ("saint", "group")
                          and self._said_of(c, day, words)])
        for ids in known:
            for sid in list(dict.fromkeys(ids))[1:]:
                gone = self._merge(ids[0], sid)
                if gone is not None:
                    merged += 1
                    ids[0] = sid if gone == ids[0] else ids[0]
        return merged

    def _said_of(self, c: dict, day: tuple[int, int], words: str) -> bool:
        """Has an entry a line of a day with these words (Ispovednik's are kept with the entry)?"""
        return words in c["ru_text"] or any(words in t for src in ("orthocal", "azbyka", "wikical")
                                            for m, d, t in self.db.src_days(c["id"], src) if (m, d) == day)

    def _known_apart(self, a: int, b: int) -> bool:
        """Are they two whom _TWO_SAINTS names?"""
        for name, *on in _TWO_SAINTS:
            if self._told_by(a, name, []) and self._told_by(b, name, []):
                days, others = self._days_of(a), self._days_of(b)
                if (on[0] in days and on[1] in others) or (on[1] in days and on[0] in others):
                    return True
        return False

    def _told_by(self, sid: int, name: str, words: list[str]) -> bool:
        """Has an entry this first name, and one of these words (if any)?"""
        who = self._who(sid)
        return any(M.name_level(name, first) == 3 for first in who.firsts) \
            and (not words or any(_tok_eq(x, y) for x in words for y in who.words | who.more | {M.norm_tok(f) for f in who.firsts}))

    def _join_same_day(self, among: set[int] | None = None) -> int:
        """Entries of one day whose names, titles, places and dates agree ("Martyr", "Venerable-martyr"
        and "Virgin-martyr Anastasia the Roman") become one entry, and so do the only two of a name on a
        day, from different calendars. Not two saints that a calendar lists side by side, and never two
        different Wikidata items. Only on the days of the entries `among`, if given."""
        merged, collected = 0, self._collected()
        for (m, d), day in self._day_index().items():
            if among is not None and not any(c["id"] in among for c in day):
                continue
            ids = list(dict.fromkeys(c["id"] for c in day if c["kind"] in ("saint", "group") and c["id"] not in collected))
            entries = {sid: self._who(sid) for sid in ids}
            fits = {(a, b): M.fit(entries[a], entries[b], only=True) for i, a in enumerate(ids) for b in ids[i + 1:]}
            while True:
                gone = kept = None
                for f, a, b in sorted((-f, *ab) for ab, f in fits.items() if f is not None):
                    x, y, twice = entries[a], entries[b], self._both_orthocal(a, b, m, d)
                    if self._saint_and_group(a, b):
                        continue
                    if (((M.fit(x, y) or 0) >= M.SURE or -f >= M.SURE + 2) and (M.plainly(x, y) or not twice)) \
                            or (not twice and M.alone_of_name(a, b, entries)):
                        gone = self._join(a, b)
                    if gone is not None:
                        kept = a if gone == b else b
                        break
                if gone is None:
                    break
                del entries[gone]
                entries[kept] = self._who(kept)
                fits = {ab: M.fit(entries[ab[0]], entries[ab[1]], only=True) if kept in ab else f
                        for ab, f in fits.items() if gone not in ab}
                merged += 1
            angels = {c["id"]: c["name"] for c in day if c["kind"] == "angel"}
            for a, b in combinations(angels, 2):
                if a in angels and b in angels and M.same_angels(angels[a], angels[b]) \
                        and (gone := self._merge(a, b)) is not None:
                    del angels[gone]
                    merged += 1
        self.db.commit()
        return merged

    def _both_orthocal(self, a: int, b: int, m: int, d: int) -> bool:
        return all(any((mm, dd) == (m, d) for mm, dd, _t in self.db.src_days(x, "orthocal")) for x in (a, b))

    def _saint_and_group(self, a: int, b: int) -> bool:
        """Does orthocal have both a saint and, on another day, a group he is in ('Juvenaly', 'Juvenaly and
        Peter the Aleut')?"""
        x, y = self._who(a), self._who(b)
        return x.kind != y.kind and not any(w.led or w.loose for w in (x, y) if w.kind == "group") \
            and all(self.db.src_days(sid, "orthocal") for sid in (a, b))

    def _join(self, a: int, b: int) -> int | None:
        """Make two entries one, unless a calendar lists both on a day or something it says of them
        makes them two people. Returns the entry that is no more."""
        if a == b or M.clash(self._who(a), self._who(b)) or self._listed_together(a, b) or self._known_apart(a, b):
            return None
        # a saint only Wikidata has is there because no calendar's seemed to be the same: its dates count
        if (M.years_apart(self._who(a), self._who(b)) or 0) > 100 \
                and any((self.db.get_saint(x) or {}).get("sources") == "|wikidata|" for x in (a, b)):
            return None
        return self._merge(a, b)

    def _merge(self, a: int, b: int) -> int | None:
        """Make two entries one (unless Wikidata has an item for each); returns the one that is no more."""
        x, y = self.db.get_saint(a), self.db.get_saint(b)
        if not x or not y or (x["qid"] and y["qid"] and x["qid"] != y["qid"] and not self.anew):
            return None
        keep, drop = sorted((x, y), key=lambda s: ("|orthocal|" not in s["sources"], not s["qid"], s["id"]))
        self.db.merge_into(keep["id"], drop["id"])
        self._note(keep["id"], self._book.pop(drop["id"], None))
        self._joined.add(keep["id"])
        return drop["id"]

    def _listed_together(self, a: int, b: int) -> bool:
        """Does a calendar list both entries on one day (orthocal, which joins two, may)?"""
        days = [{(src, m, d) for src in ("azbyka", "ispovednik", "wikical") for m, d, _t in self.db.src_days(x, src)}
                for x in (a, b)]
        return bool(days[0] & days[1])

    def _join_twins(self, twins: list[tuple[int, int]], same: Callable[[M.Who, M.Who], bool]) -> int:
        """Join the pairs of entries that prove to be one saint on two days."""
        gone: dict[int, int] = {}
        for a, b in twins:
            while a in gone:
                a = gone[a]
            while b in gone:
                b = gone[b]
            if a != b and same(self._who(a), self._who(b)):
                drop = self._join(a, b)
                if drop is not None:
                    gone[drop] = b if drop == a else a
        return len(gone)

    def _stage_calendar(self, rep: Report, trads) -> None:
        rep.stage("Calendar of saints (orthocal)")
        months: dict[tuple, list] = {}
        jobs = [(t, y, m) for t in trads for y in (S.REF_YEAR, S.REF_YEAR + 1) for m in range(1, 13)]
        for i, (t, y, m) in enumerate(jobs):
            rep.progress(i, len(jobs), f"{t or 'slavic'} {y}-{m:02d}")
            try:
                months[(t, y, m)] = S.orthocal_month(self.http, y, m, t)
            except NetError as e:
                rep.log(f"orthocal month {y}-{m:02d} ({t or 'slavic'}): {e}")
                months[(t, y, m)] = []
                self._failures += 1
        rep.progress(len(jobs), len(jobs), "")
        keys, by_first = self._indexes()
        n = 0
        for t in trads:
            for m in range(1, 13):
                cur = {(d.get("month"), d.get("day")): d for d in months.get((t, S.REF_YEAR, m), [])}
                nxt = {(d.get("month"), d.get("day")): d for d in months.get((t, S.REF_YEAR + 1, m), [])}
                for (mm, dd), d in cur.items():
                    if not mm or not dd:
                        continue
                    for title in d.get("saints") or []:
                        self.upsert(mm, dd, title, "orthocal", keys, by_first)
                        n += 1
                    fixed = set((nxt.get((mm, dd)) or {}).get("feasts") or [])
                    for title in d.get("feasts") or []:
                        if title in fixed:          # same date next year => fixed feast, not movable
                            self.upsert(mm, dd, title, "orthocal", keys, by_first)
                            n += 1
        self.db.commit()
        rep.log(f"Calendar: {n} commemorations read from orthocal")

    def _assign_day(self, lines: dict, day: list[dict], filed: dict) -> tuple[dict, list[tuple[int, int]]]:
        """Which entries kept on a day the commemorations of another calendar's day name (`filed`:
        those already known), and the entries that turn out to be one saint."""
        entries = {c["id"]: self._who(c["id"]) for c in day if c["kind"] in ("saint", "group")}
        return M.assign({k: w for k, w in lines.items() if w.kind in ("saint", "group")}, entries, filed)

    def _match_on_day(self, title: str, cands: list[dict]) -> int | None:
        """Find the entry among `cands` (same church date) that names the same
        saint as `title`, tolerating transliteration and wording differences."""
        names = {H.expand(title), H.display_name(title)}
        key = H.dedupe_key(title)
        for c in cands:
            if c["name"] in names or c["key"].split("#")[0] == key:
                return c["id"]
        fx, ox = _name_parts(title)
        if not fx:
            return None
        cats_x = set(H.categories_for(title, "saint"))
        best, best_score = None, 0
        for c in cands:
            fc, oc = _name_parts(c["core"] or c["name"])
            if not fc or not _names_similar(fx, fc):
                continue
            if _cat_conflict(cats_x, set(H.categories_for(c["name"], "saint"))):
                continue
            overlap = sum(1 for t in ox if any(_tok_eq(t, u) for u in oc))
            if ox and oc and overlap == 0:
                continue
            if bool(ox) != bool(oc):           # one name says more: only if no other namesake that day
                same_first = [c2 for c2 in cands if _names_similar(fx, _name_parts(c2["core"] or c2["name"])[0])]
                if len(same_first) > 1:
                    continue
            score = 1 + overlap
            if score > best_score:
                best, best_score = c["id"], score
        return best

    def _stage_lives(self, rep: Report, trads) -> None:
        rep.stage("Lives of the saints (orthocal)")
        dates = [dt.date(S.REF_YEAR, 1, 1) + dt.timedelta(days=i) for i in range(366)]
        jobs = [(t, d) for t in trads for d in dates]
        keys, by_first = self._indexes()
        idx = self._day_index()
        added = 0
        for i, (t, d) in enumerate(jobs):
            rep.progress(i, len(jobs), f"{d.strftime('%b %d')} {t or ''}".strip())
            try:
                day = S.orthocal_day(self.http, d.year, d.month, d.day, t)
            except NetError as e:
                rep.log(f"orthocal {d.isoformat()}: {e}")
                self._failures += 1
                continue
            for st in day.get("stories") or []:
                title, body = st.get("title") or "", st.get("story") or ""
                if not title or not body:
                    continue
                cands = idx.get((d.month, d.day), [])
                sid = self.db.src_title("orthocal-life", d.month, d.day, title)
                if sid is None:
                    sid = self._match_on_day(title, cands)
                if sid is None:
                    sid = self.upsert(d.month, d.day, title, "orthocal", keys, by_first)
                    s = self.db.get_saint(sid)
                    if s:
                        idx.setdefault((d.month, d.day), []).append(
                            {"id": sid, "key": s["key"], "name": s["name"], "core": s["core"], "kind": s["kind"],
                             "az_slug": ""})
                self.db.add_story(sid, "orthocal", title, body, commit=False)
                self.db.put_src_title("orthocal-life", d.month, d.day, title, sid)
                added += 1
                self._facts_from_text(sid, title, html_to_text(body))
            if i % 20 == 0:
                self.db.commit()
        self.db.commit()
        rep.progress(len(jobs), len(jobs), "")
        rep.log(f"Lives: {added} lives stored")

    def _facts_from_text(self, sid: int, title: str, text: str) -> None:
        s = self.db.get_saint(sid)
        if not s:
            return
        upd = {}
        if s["century"] is None and occasion_of(title) in ("", "Repose"):
            # (a relics translation's date is not the saint's own)
            c, src = H.century_from_title(title), "calendar"
            if c is None:
                c, src = H.century_from_text(text), "life"
            if c is not None:
                upd["century"], upd["century_src"] = c, src
        if s["country"] == "Unknown" and not _FROM_EVERYWHERE.search(s["name"]):
            got, century = H.country_from_text(text), upd.get("century", s["century"])
            # (of Moses, Ezekiel and Joshua it tells where their relics or their church were)
            elsewhere = got and century is not None and (century < 4 and got[1] == "Constantinople"
                                                         or century < 0 and got[0] in ("Greece", "Turkey"))
            if got and not elsewhere:
                upd["country"], upd["place"], upd["country_src"] = got[0], got[1], "life"
        if upd:
            self.db.update_saint(sid, upd, commit=False)

    # ------------------------------------------------------------ azbyka
    def _prefetch_azbyka(self) -> None:
        for i in range(366):
            if self.http.stop.is_set():
                return
            d = dt.date(S.REF_YEAR, 1, 1) + dt.timedelta(days=i)
            try:
                S.azbyka_day(self.http, d.month, d.day)
            except (NetError, Cancelled):
                if self.http.stop.is_set():
                    return
            except Exception:
                pass

    def _stage_azbyka(self, rep: Report) -> None:
        rep.stage("Russian calendar (Azbuka Very)")
        dates = [dt.date(S.REF_YEAR, 1, 1) + dt.timedelta(days=i) for i in range(366)]
        keys, by_first = self._indexes()
        idx = self._day_index()
        by_slug: dict[str, int] = {}
        with self.db.lock:
            for r in self.db.con.execute("SELECT id, key, az_slug FROM saints WHERE az_slug!='' "
                                         "AND kind IN ('saint','group')").fetchall():
                if r["az_slug"] not in by_slug or r["key"] == f"az:{r['az_slug']}":
                    by_slug[r["az_slug"]] = r["id"]

        def on_page(e: dict, who: M.Who) -> int | None:
            """The entry known by the line's Azbuka page (not that of Marinus for 'Marinus and Asterius')."""
            sid = by_slug.get(e.get("slug") or "-")
            if sid is None or M.other_company(who, self._who(sid)):
                return None
            kinds = [x.kind in ("saint", "group") for x in (who, self._who(sid))]
            if kinds[0] != kinds[1] or (all(kinds) and not M.same_kind(who, self._who(sid))):
                return None                         # (nor is the miracle of a saint the saint)
            return sid

        twins: list[tuple[int, int]] = []
        matched = added = 0
        for i, d in enumerate(dates):
            rep.progress(i, len(dates), d.strftime("%b %d"))
            try:
                data = S.azbyka_day(self.http, d.month, d.day)
            except NetError as e:
                rep.log(f"Azbuka {d.isoformat()}: {e}")
                self._failures += 1
                continue
            day = (d.month, d.day)
            lines = []
            for e in ru.parse_widget(data.get("presentations", ""), data.get("imgs") or []):
                kind = ru.kind_of(e)
                english = ru.offline_english(e, kind)
                if kind == "feast" and _AROUND_FEAST.match(english):
                    e = {**e, "slug": ""}           # its page is the feast's: 'Forefeast' and 'Afterfeast' are two
                if english:
                    lines.append((e, kind, english, _ru_who(e, kind, english)))
            whos = {n: x[3] for n, x in enumerate(lines)}
            filed: dict[int, int] = {}
            paged: dict[int, int] = {}
            for n, (e, _kind, _english, _w) in enumerate(lines):
                # filed on an earlier build, or known by its Azbuka page (another feast date)?
                sid = self.db.src_title("azbyka", *day, e["ru"])
                if sid is not None:
                    filed[n] = sid
                elif (known := on_page(e, whos[n])) is not None:
                    paged[n] = known
            got, bridges = self._assign_day(whos, idx.get(day, []), filed)
            filed.update(got)
            twins += bridges
            for n, sid in paged.items():
                if n in filed and filed[n] != sid:
                    twins.append((sid, filed[n]))           # the day's entry is that saint's too
                filed[n] = sid
            for n, (e, kind, english, who) in enumerate(lines):
                ru_fields = {"ru_text": e["ru"], "ru_nominative": e.get("ru_nominative", ""),
                             "az_slug": e.get("slug", ""), "ru_en": english}
                occ = occasion_of(e["ru"])
                sid = filed.get(n)
                if sid is None:
                    sid = on_page(e, who)
                if sid is None and kind == "feast":     # the same feast of the day in orthocal
                    sid = next((c["id"] for c in idx.get(day, []) if c["kind"] == kind
                                and H.dedupe_key(c["name"]) == H.dedupe_key(english)), None)
                if sid is not None:
                    s = self.db.get_saint(sid) or {}
                    upd = {k: v for k, v in ru_fields.items() if v and not s.get(k)}
                    relics = _relics_day(e["ru"])
                    if kind in ("saint", "group") and not relics and _relics_day(s.get("ru_text")):
                        # the saint's own day says who he was better than the finding of his relics
                        upd.update(ru_text=e["ru"], ru_nominative=e.get("ru_nominative", ""))
                    known = kind == "group" and ru.together_english(e["ru"]) is not None    # (better than a translator)
                    if (s.get("ru_en") and s["ru_en"] != english and (known or not s.get("ru_mt"))
                            and (kind in ("feast", "icon") or not relics or _relics_day(s.get("ru_text")))):
                        upd["ru_en"] = english          # the glossary improves from version to version
                        if russian_only(s.get("sources")) and s.get("name") in (s["ru_en"], _named(s["ru_en"], kind)):
                            upd["name"], upd["core"] = _named(english, kind), H.core_name(english)  # by the glossary
                    if s.get("century") is None and e["century"] is not None and not relics:
                        upd["century"], upd["century_src"] = e["century"], "azbyka"
                    if s.get("year_hint") is None and e.get("year") and kind == "saint" and not occ:
                        upd["year_hint"] = e["year"]
                    if "|azbyka|" not in s.get("sources", "|"):
                        upd["sources"] = s.get("sources", "|") + "azbyka|"
                    self.db.update_saint(sid, upd, commit=False)
                    self.db.add_feast(sid, d.month, d.day, occ, "azbyka", commit=False)
                    matched += 1
                else:
                    cnt = H.country_from_name(english)
                    gender = ru.gender_of(e, kind)
                    title = ru.title_of(e["ru"])[0]
                    cent = None if _relics_day(e["ru"]) else e["century"]
                    key = ("az:" + e["slug"]) if e.get("slug") else ("az:" + (H.dedupe_key(english) or english.lower()))
                    if e.get("slug") in by_slug or (key in keys and kind in ("saint", "group") and not M.one_saint(
                            who, self._who(keys[key]))):    # the page of one it names is another entry's
                        key += f"#{d.month}-{d.day}"
                    if key in keys:
                        sid = keys[key]
                    else:
                        fields = {
                            "key": key, "name": _named(english, kind), "core": H.core_name(english), "kind": kind,
                            "gender": gender, "gender_src": "russian title",
                            "century": cent, "century_src": "azbyka" if cent is not None else "",
                            "year_hint": e.get("year") if kind == "saint" and not occ else None,
                            "country": cnt[0] if cnt else "Unknown", "country_src": "name" if cnt else "",
                            "place": cnt[1] if cnt else "",
                            "categories": cats_to_str(H.categories_for(f"{title} {english}", kind)),
                            "sources": "|azbyka|", **ru_fields,
                        }
                        sid = self.db.insert_saint(fields)
                        keys[key] = sid
                        added += 1
                    self.db.add_feast(sid, d.month, d.day, occ, "azbyka", commit=False)
                    idx.setdefault((d.month, d.day), []).append(
                        {"id": sid, "key": key, "name": _named(english, kind), "core": H.core_name(english),
                         "kind": kind, "az_slug": e.get("slug", "")})
                if e.get("slug") and kind in ("saint", "group"):
                    by_slug.setdefault(e["slug"], sid)
                self.db.put_src_title("azbyka", d.month, d.day, e["ru"], sid)
                self._note(sid, who)
                self._note(sid, self._line_who("azbyka", e["ru"]))      # (the page may call him by another name)
            if i % 10 == 0:
                self.db.commit()
        self.db.commit()
        self._join_twins(twins, lambda a, b: not M.clash(a, b))
        rep.progress(len(dates), len(dates), "")
        rep.log(f"Azbuka Very: {matched} matched to known saints, {added} new saints added")

    # ------------------------------------------------------------ ispovednik
    def _prefetch_ispovednik(self) -> None:
        for m in range(1, 13):
            if self.http.stop.is_set():
                return
            try:
                IS.month(self.http, m)
            except (NetError, Cancelled):
                if self.http.stop.is_set():
                    return
            except Exception:
                pass

    def _stage_ispovednik(self, rep: Report) -> None:
        """The Russian calendar of the Ispovednik API: each commemoration is linked to the saint
        the directory already has (by its Russian name where Azbuka Very gave one, else by the
        English rendering), which gives that saint the API's id for its hymns, life and icon;
        saints no other calendar lists are added. Feasts, icons and days of remembrance that
        match nothing are left out."""
        rep.stage("Russian calendar (Ispovednik)")
        found: list[dict] = []
        for m in range(1, 13):
            rep.progress(m - 1, 24, f"month {m}")
            try:
                found += IS.entries(IS.month(self.http, m))
            except NetError as e:
                rep.log(f"Ispovednik month {m}: {e}")
                self._failures += 1
        # a commemoration kept for several days (a forefeast) is filed on its first
        seen: set[tuple[str, int, int]] = set()
        todo = []
        rows: dict[str, dict] = {}
        for e in found:
            k = (e["id"], e["month"], e["day"])
            if k not in seen:
                seen.add(k)
                todo.append(e)
                rows.setdefault(e["id"], e)
        # a saint's own day first, then the finding and translation of the relics
        todo.sort(key=lambda e: bool(occasion_of(e["ru"])))
        keys, by_first = self._indexes()
        idx = self._day_index()
        by_isp: dict[str, int] = {}
        with self.db.lock:
            for r in self.db.con.execute("SELECT id, isp_id FROM saints WHERE isp_id!=''").fetchall():
                by_isp[r["isp_id"]] = r["id"]
        # every saint with a Russian name, by its first name, for a row this calendar keeps on another day
        pool: dict[str, list[dict]] = {}
        pooled: set[int] = set()
        for day in idx.values():
            for c in day:
                if c.get("ru_text") and c["kind"] in ("saint", "group") and c["id"] not in pooled:
                    pooled.add(c["id"])
                    first = IS.caps(c["ru_text"])[:1]
                    if first:
                        pool.setdefault(first[0], []).append(c)
        by_day: dict[tuple[int, int], list[dict]] = {}
        for e in todo:
            if not IS.is_memorial(e["ru"]):
                by_day.setdefault((e["month"], e["day"]), []).append(e)
        picks: dict[tuple[int, int], dict[str, int]] = {}
        matched = added = skipped = 0
        for i, e in enumerate(todo):
            if i % 50 == 0:
                if self.http.stop.is_set():
                    raise Cancelled()
                rep.progress(12 + i * 12 // max(1, len(todo)), 24, f"{e['month']:02d}-{e['day']:02d}")
            m, d = e["month"], e["day"]
            if IS.is_memorial(e["ru"]):
                skipped += 1
                continue
            kind = IS.kind_of(e)
            english = ru.offline_english(e, kind)
            occ = occasion_of(e["ru"])
            sid = self.db.src_title("ispovednik", m, d, e["id"]) or by_isp.get(e["id"])
            cands = [c for c in idx.get((m, d), []) if c["kind"] == kind]
            if sid is None:                 # by the Russian names, the day's rows together
                if (m, d) not in picks:
                    picks[(m, d)] = self._isp_russian_day(by_day.get((m, d), []), idx.get((m, d), []), by_isp)
                sid = picks[(m, d)].get(e["id"])
                if sid is not None and M.among_others(_ru_who(e, kind, english), self._who(sid)):
                    sid = None                  # the elders of Optina are not Ambrose of Optina
            if sid is None and english and kind in ("saint", "group"):
                # by the English names, among the saints whose Russian name nobody gave
                sid = self._isp_english(english, [c for c in idx.get((m, d), [])
                                                  if c["kind"] in ("saint", "group") and not c.get("ru_text")])
                if sid is not None and M.clash(_ru_who(e, kind, english), self._who(sid)):
                    sid = None                  # Constantine of Constantinople is not Constantine III
            if sid is None and kind in ("saint", "group"):
                # the same saint on another day: the other calendars keep them there
                today = {c["id"] for c in idx.get((m, d), [])}
                first = IS.caps(e["ru"])[:1]
                if first:
                    sid = IS.same_elsewhere(e, [c for c in pool.get(first[0], []) if c["id"] not in today])
                line = _ru_who(e, kind, english)
                if sid is not None and (M.other_times(line, self._who(sid)) or M.among_others(line, self._who(sid))):
                    sid = None
            if sid is None and english and kind in ("feast", "icon"):
                want = f"{kind}:{H.dedupe_key(english)}"
                sid = next((c["id"] for c in cands if c["key"].split("#")[0] == want or c["name"] == english), None)
            if sid is not None:
                s = self.db.get_saint(sid) or {}
                upd: dict = {}
                held = rows.get(s.get("isp_id") or "")
                if not s.get("isp_id") or (held and not occ and occasion_of(held["ru"]) in (
                        "Translation of relics", "Uncovering of relics")):
                    # the saint's own day gives the hymns and the life, not the finding of the relics
                    upd["isp_id"] = e["id"]
                if not s.get("ru_text"):
                    upd["ru_text"], upd["ru_nominative"] = e["ru"], e["ru_nominative"]
                if english and not s.get("ru_en"):
                    upd["ru_en"] = english
                elif (english and s.get("sources") == "|ispovednik|" and s.get("ru_en") != english
                      and not s.get("ru_mt") and s.get("name") == s.get("ru_en") and s.get("ru_text") == e["ru"]):
                    # named by the glossary, which improves from version to version (by its own row)
                    upd.update(ru_en=english, name=english, core=H.core_name(english))
                if s.get("century") is None and e["century"] is not None and not _relics_day(e["ru"]):
                    upd["century"], upd["century_src"] = e["century"], "ispovednik"
                if s.get("year_hint") is None and e.get("year") and kind == "saint" and not occ:
                    upd["year_hint"] = e["year"]
                if "|ispovednik|" not in s.get("sources", "|"):
                    upd["sources"] = s.get("sources", "|") + "ispovednik|"
                self.db.update_saint(sid, upd, commit=False)
                self.db.add_feast(sid, m, d, occ, "ispovednik", commit=False)
                matched += 1
            elif kind in ("saint", "group") and english and IS.has_title(e["ru"]) and not occ:
                # (the relics of a saint the directory cannot find are left out with the feasts)
                key = f"isp:{e['id']}"
                if key in keys:
                    sid = keys[key]
                else:
                    cnt = H.country_from_name(english)
                    title = ru.title_of(e["ru"])[0]
                    sid = self.db.insert_saint({
                        "key": key, "name": english, "core": H.core_name(english), "kind": kind,
                        "gender": ru.gender_of(e, kind), "gender_src": "russian title",
                        "century": e["century"], "century_src": "ispovednik" if e["century"] is not None else "",
                        "year_hint": e.get("year") if kind == "saint" and not occ else None,
                        "country": cnt[0] if cnt else "Unknown", "country_src": "name" if cnt else "",
                        "place": cnt[1] if cnt else "",
                        "categories": cats_to_str(H.categories_for(f"{title} {english}", kind)),
                        "sources": "|ispovednik|", "ru_text": e["ru"], "ru_nominative": e["ru_nominative"],
                        "ru_en": english, "isp_id": e["id"],
                    })
                    keys[key] = sid
                    added += 1
                self.db.add_feast(sid, m, d, occ, "ispovednik", commit=False)
                row = {"id": sid, "key": key, "name": english, "core": H.core_name(english), "kind": kind,
                       "az_slug": "", "ru_text": e["ru"], "isp_id": e["id"]}
                idx.setdefault((m, d), []).append(row)
                first = IS.caps(e["ru"])[:1]
                if first and sid not in pooled:
                    pooled.add(sid)
                    pool.setdefault(first[0], []).append(row)
            else:
                skipped += 1
                continue
            by_isp.setdefault(e["id"], sid)
            self.db.put_src_title("ispovednik", m, d, e["id"], sid)
            self._note(sid, _ru_who(e, kind, english))
            if i % 100 == 0:
                self.db.commit()
        self.db.commit()
        rep.progress(24, 24, "")
        rep.log(f"Ispovednik: {matched} matched to known saints, {added} new saints added, "
                f"{skipped} feasts, icons, days of remembrance and relics of unknown saints left out")

    def _isp_english(self, english: str, cands: list[dict]) -> int | None:
        """The saint among `cands` that the glossary's English for an Ispovednik row names: as the
        other stages match, or by the first name as Russian and Greek spell it (Filofei / Philothea)
        with a place or an epithet in common."""
        sid = self._match_on_day(english, cands)
        if sid is not None or not cands:
            return sid
        key = _greek_key(H.first_name(H.match_core(english)))
        if len(key) < 3:
            return None
        _f, others = _name_parts(english)
        same = [c for c in cands if _greek_key(H.first_name(H.match_core(c["name"]))) == key]
        hits = [c for c in same if any(_tok_eq(t, u) for t in others for u in _name_parts(c["name"])[1])]
        return hits[0]["id"] if len(hits) == 1 else None

    def _isp_russian_day(self, ents: list[dict], day: list[dict], by_isp: dict[str, int]) -> dict[str, int]:
        """{Ispovednik id: saint} for one day's rows not linked yet, matched by their Russian names to
        the saints that have one (a saint there may be a group here)."""
        people = {"saint", "group"}
        pairs = []
        for e in ents:
            if e["id"] in by_isp or self.db.src_title("ispovednik", e["month"], e["day"], e["id"]):
                continue
            kind = IS.kind_of(e)
            # (a line of Azbuka Very that names two saints is kept with the first)
            pairs.append((e, [c if c["kind"] != "saint" else {**c, "ru_text": M.of_first(c["ru_text"])} for c in day
                              if c.get("ru_text") and (c["kind"] == kind or {c["kind"], kind} <= people)]))
        return IS.assign_russian(pairs)

    # ------------------------------------------------------------ wikipedia calendar
    def _stage_wikical(self, rep: Report) -> None:
        rep.stage("Orthodox calendar on Wikipedia")
        try:
            pages = S.wiki_liturgics(self.http, lambda d, t: rep.progress(d, t, "day pages"))
        except NetError as e:
            rep.log(f"Wikipedia calendar pages: {e}")
            self._failures += 1
            return
        entries = [(m, d, e) for (m, d), w in sorted(pages.items()) for e in W.parse_page(w)]
        qids: dict[str, str] = {}
        links = [e.link for _, _, e in entries if e.link]
        if links and self.cfg["use_wikimedia"]:
            try:
                qids = S.enwiki_qids(self.http, links, lambda d, t: rep.progress(d, t, "article links"))
            except NetError as e:
                rep.log(f"Could not resolve all Wikipedia links: {e}")
        keys, by_first = self._indexes()
        idx = self._day_index()
        by_qid, by_link = self._by_article()
        collected = self._collected()
        by_day: dict[tuple[int, int], list] = {}
        for m, d, e in entries:
            by_day.setdefault((m, d), []).append(e)
        matched = added = done = 0
        for (m, d), lines in by_day.items():
            if self.http.stop.is_set():
                raise Cancelled()
            rep.progress(done, len(entries), f"{W.MONTHS[m - 1][:3]} {d}")
            known = [qids.get(e.link, "") if e.link else "" for e in lines]
            whos = {n: _wc_who(e.text, (known[n], _norm_title(e.link)), e.members) for n, e in enumerate(lines)}
            filed = {}
            for n, e in enumerate(lines):
                sid = self.db.src_title("wikical", m, d, e.text)
                if sid is not None:
                    filed[n] = sid
            # the names of the day first, all together
            got, pairs = self._assign_day(whos, idx.get((m, d), []), filed)
            filed.update(got)
            self._bridges += pairs
            for n, e in enumerate(lines):
                title, kind, qid = e.title, H.classify_kind(e.title), known[n]
                occ = occasion_of(title)
                sid = filed.get(n)
                if whos[n].kind in ("saint", "group"):
                    if kind != "memorial":
                        self._said.append((m, d, e.text, title, whos[n]))
                    if sid is None:         # kept on another day (an article may be about several), or his relics
                        there = self._linked(e, qid, whos[n], by_qid, by_link, collected)
                        if there is None or there in filed.values() or not M.same_article(whos[n], self._who(there)):
                            there = self._find_same_person(title, m, d, whos[n], by_first)
                        sid = there if there not in filed.values() else None
                if sid is None and kind not in ("saint", "group"):
                    want = f"{kind}:{H.dedupe_key(title)}"
                    names = {H.display_name(title)}
                    for c in idx.get((m, d), []):
                        if c["kind"] == kind and (c["key"].split("#")[0] == want or c["name"] in names):
                            sid = c["id"]
                            break
                    else:       # kept on several days ('Afterfeast of the Theophany'); not another year's earthquake
                        sid = keys.get(f"wc:{want}")
                        if sid is not None and (M.years_apart(whos[n], self._who(sid)) or title.startswith("Icons ")):
                            sid = None
                if sid is None:
                    sid = self._insert_wikical(m, d, e, kind, occ, qid, keys)
                    added += 1
                    s = self.db.get_saint(sid) or {}
                    idx.setdefault((m, d), []).append({"id": sid, "key": s.get("key", ""), "name": s.get("name", ""),
                                                       "core": s.get("core", ""), "kind": kind, "az_slug": ""})
                    if kind in ("saint", "group"):
                        self._index_name(by_first, s.get("key", ""), s.get("name", ""), sid)
                else:
                    self._merge_wikical(sid, e, kind, qid)
                    matched += 1
                    if whos[n].kind in ("saint", "group"):
                        self._index_name(by_first, "", title, sid)
                filed[n] = sid
                if qid:
                    by_qid.setdefault(qid, sid)
                if e.link:
                    by_link.setdefault(_norm_title(e.link), sid)
                self.db.add_feast(sid, m, d, occ, "wikical", commit=False)
                self.db.add_story(sid, "wikical", f"{m:02d}-{d:02d} {e.text[:160]}", self._wikical_html(m, d, e),
                                  commit=False)
                self.db.put_src_title("wikical", m, d, e.text, sid)
                self._note(sid, whos[n])
                self._facts_from_text(sid, title, " ".join([e.text, *e.notes]))
            done += len(lines)
            self.db.commit()
        rep.progress(len(entries), len(entries), "")
        rep.log(f"Wikipedia calendar: {len(entries):,} commemorations \u2014 {matched:,} matched to known "
                f"entries, {added:,} new")

    def _by_article(self) -> tuple[dict[str, int], dict[str, int]]:
        """The entries by their Wikidata item, and by their English Wikipedia article."""
        by_qid: dict[str, int] = {}
        by_link: dict[str, int] = {}
        with self.db.lock:
            rows = self.db.con.execute("SELECT id, qid, qid_hint, sitelinks FROM saints").fetchall()
        for r in rows:
            for q in (r["qid"], r["qid_hint"]):
                if q:
                    by_qid.setdefault(q, r["id"])
            en = (loads(r["sitelinks"] or "{}", {}) or {}).get("enwiki")
            if en:
                by_link.setdefault(_norm_title(en), r["id"])
        return by_qid, by_link

    def _linked(self, e, qid: str, who: M.Who, by_qid: dict, by_link: dict, collected: set[int]) -> int | None:
        """The entry that the article a line of Wikipedia's calendar links to is about."""
        sid = by_qid.get(qid) if qid else None
        if sid is None and e.link:
            sid = by_link.get(_norm_title(e.link))
        if sid in collected and self._mislinked(who, sid):
            return None
        return sid

    def _mislinked(self, who: M.Who, sid: int) -> bool:
        """Does a calendar's page link a saint to the article of a namesake that only a collection has?"""
        other = self._who(sid)
        return M.clash(who, other, day=False) or M.bishop_and_martyr(who, other)

    def _join_days(self) -> int:
        """Join the entries of one saint kept on several days: of the same article, or of the same name."""
        articles: dict[str, set[int]] = {}
        for sid, who in self._book.items():
            for x in who.links if who.kind in ("saint", "group") else ():
                articles.setdefault(x, set()).add(sid)
        linked = {ab for ids in articles.values() for ab in combinations(sorted(ids), 2)}
        collected = self._collected()
        linked = [(a, b) for a, b in sorted(linked)
                  if not {a, b} & collected or not M.bishop_and_martyr(self._who(a), self._who(b))]
        _keys, by_first = self._indexes()
        with self.db.lock:
            at = {tuple(r)[:3]: r["saint_id"] for r in self.db.con.execute(
                "SELECT month, day, title, saint_id FROM src_titles WHERE source='wikical'")}
            people = self.db.con.execute("SELECT s.id, s.name, s.kind, s.ru_en, s.sources, f.month, f.day FROM saints s "
                                         "JOIN feasts f ON f.saint_id=s.id WHERE s.kind IN ('saint','group') "
                                         "GROUP BY s.id").fetchall()
        said = [(at.get((m, d, text)), title, m, d, who) for m, d, text, title, who in self._said]
        said += [(r["id"], _filed_as(r), r["month"], r["day"], self._who(r["id"])) for r in people]
        named = {}
        for sid, title, m, d, who in said:
            other = self._find_same_person(title, m, d, who, by_first, but=sid)
            if not {None, *collected} & {sid, other}:
                named[sid, other] = None
        return self._join_twins(linked, M.same_article) + self._join_twins(list(named), M.told_alike)

    def _join_namesakes(self) -> int:
        """Join the entries of one saint whose names on two days have only a word or a year in common
        (match.one_namesake says which)."""
        with self.db.lock:
            pages = {r["id"]: r["az_slug"] or "" for r in self.db.con.execute(
                "SELECT id, az_slug FROM saints WHERE kind='saint'")}
        others = pages.keys() - self._collected()
        people = {sid: who for sid, who in self._book.items() if who.kind == "saint" and sid in others}
        heard = Counter(word for who in people.values() for word in who.words)
        alike: dict[tuple, set[int]] = {}
        for sid, who in people.items():
            for key in {key for first in who.firsts for key in M.name_keys(first)}:
                for tag in (*M.exact_years(who), *(word[:4] for word in who.words)):
                    alike.setdefault((key, tag), set()).add(sid)
        pairs = {(a, b) for ids in alike.values() if len(ids) > 1 for a, b in combinations(sorted(ids), 2)
                 if not (pages[a] and pages[b] and pages[a] != pages[b])}       # Azbuka Very has a page for each
        return self._join_twins(sorted(pairs), lambda a, b: M.one_namesake(a, b, heard))

    def _insert_wikical(self, m: int, d: int, e, kind: str, occ: str, qid: str, keys: dict) -> int:
        title = e.title
        name = H.display_name(title)
        key0 = H.dedupe_key(title) or name.lower()
        if kind in ("feast", "icon", "memorial"):
            key0 = f"{kind}:{key0}"
        key = f"wc:{key0}"
        if key in keys or len(key0.split()) < 2:     # a bare single name: keep namesakes apart
            key = f"{key}#{m}-{d}"
        while key in keys or self.db.saint_by_key(key):
            key += "+"
        everything = " ".join([e.text, *e.notes])
        cnt = H.country_from_name(e.text)
        dated = occ in ("", "Repose", "Birth", "Name day")          # (by the saint's own date, not the relics')
        cent = H.century_from_title(title) if dated else None
        gender = H.gender_guess(title, kind)
        if kind == "saint" and gender == "Male" and not H.is_man(title):
            gender = _pronoun_gender(everything, gender)
        cats = H.categories_for(f"{title} {e.text}", kind)
        sec = W.CATEGORY_FOR_SECTION.get(e.section)
        if sec and kind in ("saint", "group"):
            cats.append(sec)
        fields = {
            "key": key, "name": name, "core": H.core_name(title), "kind": kind,
            "gender": gender, "gender_src": "name",
            "century": cent, "century_src": "calendar" if cent is not None else "",
            "year_hint": H.year_from_title(title) if dated else None,
            "country": cnt[0] if cnt else "Unknown", "country_src": "calendar" if cnt else "",
            "place": cnt[1] if cnt else "",
            "categories": cats_to_str(cats), "sources": "|wikical|",
            "sitelinks": self._wc_links(e),
            "qid_hint": qid, "members": " | ".join(e.members),
        }
        sid = self.db.insert_saint(fields)
        keys[key] = sid
        return sid

    def _merge_wikical(self, sid: int, e, kind: str, qid: str) -> None:
        s = self.db.get_saint(sid)
        if not s:
            return
        upd: dict = {}
        if "|wikical|" not in s["sources"]:
            upd["sources"] = s["sources"] + "wikical|"
        told = [x for x in (s["members"] or "").split(" | ") if x]
        same = set(M.people_in(" ".join(told))) & set(M.people_in(" ".join(e.members)))
        if not same and any(x not in told for x in e.members):
            upd["members"] = " | ".join(dict.fromkeys([*told, *e.members]))
        if (e.link or e.foreign) and s["sitelinks"] in ("", "{}"):
            upd["sitelinks"] = self._wc_links(e)
        if qid and not s["qid"] and not s["qid_hint"]:
            upd["qid_hint"] = qid
            if s["enrich_state"] == 2:      # not found by name before: try again with the link
                upd["enrich_state"] = 0
        sec = W.CATEGORY_FOR_SECTION.get(e.section)
        if sec and kind in ("saint", "group"):
            cats = str_to_cats(s["categories"])
            if sec not in cats:
                upd["categories"] = cats_to_str(cats + [sec])
        if kind == "saint" and s["gender"] == "Male" and s["gender_src"] != "wikidata" \
                and not (H.is_man(s["name"]) or H.is_man(e.title)):
            g = _pronoun_gender(" ".join([e.text, *e.notes]), "Male")
            if g == "Female":
                upd["gender"], upd["gender_src"] = g, "calendar note"
        if upd:
            self.db.update_saint(sid, upd, commit=False)

    # ------------------------------------------------------------ wikidata
    def _stage_wikidata(self, rep: Report) -> set[int]:
        """The Eastern Orthodox saints Wikidata gives a feast day, that no calendar here has: the new ones."""
        rep.stage("Saints from Wikidata")
        try:
            items = WD.fetch(self.http, lambda d, t: rep.progress(d, t, "queries"))
        except NetError as e:
            rep.log(f"Wikidata saints: {e}")
            self._failures += 1
            return set()
        found = []
        for it in items.values():
            if WD.orthodox(it):
                days, named = WD.church_days(it), WD.english_name(it)
                if days and named:
                    found.append((it, days, *named))
        keys, _ = self._indexes()
        # those an earlier build added come in their turn, as they did then: a name is as rare as it was
        later = {keys[k] for it, *_ in found if (k := f"wd:{it['qid']}") in keys} | self._collected()
        idx = {day: [c for c in cands if c["id"] not in later] for day, cands in self._day_index().items()}
        known = self._known_saints(later)
        new: set[int] = set()
        present = 0
        for n, (it, days, name, kind) in enumerate(found):
            rep.progress(n, len(found), "")
            key = f"wd:{it['qid']}"
            sid = keys.get(key)                      # added on an earlier build
            if sid is None:
                if self._has_saint(it, name, kind, days, idx, known):
                    present += 1
                    continue
                sid = self._insert_wikidata(it, name, kind, key)
                keys[key] = sid
                new.add(sid)
            else:
                present += 1
            # known from now on: Wikidata has some saints twice
            known["qids"].add(it["qid"])
            if it["enwiki"]:
                known["links"].add(_norm_title(it["enwiki"]))
            for t in _name_words(name):
                known["by_tok"].setdefault(t, set()).add(sid)
            members = _members(name)
            for t in members:
                known["by_stem"].setdefault(t[:5], set()).add(sid)
            known["info"][sid] = (H.core_name(name), WD.century(it), members)
            if _core_key(name):
                known["cores"].add(_core_key(name))
            for m, d in days:
                self.db.add_feast(sid, m, d, "", "wikidata", commit=False)
                idx.setdefault((m, d), []).append({"id": sid, "key": key, "name": name, "core": H.core_name(name),
                                                   "kind": kind, "az_slug": ""})
            if n % 50 == 0:
                self.db.commit()
        self.db.commit()
        rep.progress(len(found), len(found), "")
        rep.log(f"Wikidata: {len(found):,} Eastern Orthodox saints with a feast day — {present:,} known, "
                f"{len(new):,} new saints added")
        return new

    def _known_saints(self, later: set[int]) -> dict:
        """What the directory already has, to tell a Wikidata saint from one it knows: Wikidata ids,
        English Wikipedia articles, and the saints (but those that come `later`) by the words of their
        English names."""
        qids: set[str] = set()
        links: set[str] = set()
        by_tok: dict[str, set[int]] = {}
        info: dict[int, tuple[str, int | None, list[str]]] = {}
        cores: set[str] = set()
        by_stem: dict[str, set[int]] = {}
        great: dict[str, set[int]] = {}
        with self.db.lock:
            rows = self.db.con.execute("SELECT id, name, core, aliases, wikilabel, ru_en, qid, qid_hint, sitelinks, "
                                       "century FROM saints WHERE kind IN ('saint','group')").fetchall()
        for r in rows:
            qids.update(q for q in (r["qid"], r["qid_hint"]) if q)
            en = (loads(r["sitelinks"] or "{}", {}) or {}).get("enwiki")
            if en:
                links.add(_norm_title(en))
            cores.update(k for k in (_core_key(r["name"]), _core_key(r["wikilabel"])) if k)
            if r["id"] in later:
                continue
            for t in _name_words(r["name"], r["core"], r["aliases"], r["wikilabel"], r["ru_en"]):
                by_tok.setdefault(t, set()).add(r["id"])
            members = _members(f"{r['name']} {r['wikilabel'] or ''}")
            for t in members:
                by_stem.setdefault(t[:5], set()).add(r["id"])
            info[r["id"]] = (r["core"] or r["name"], r["century"], members)
            if _GREAT_MARTYR.search(r["name"]):
                first = _name_parts(r["core"] or r["name"])[0]
                if first:
                    great.setdefault(first[:5], set()).add(r["id"])
        return {"qids": qids, "links": links, "by_tok": by_tok, "info": info, "cores": cores, "by_stem": by_stem,
                "great": great}

    @staticmethod
    def _wikidata_names(it: dict, name: str) -> list[str]:
        """The names a Wikidata saint may go by in English: the one we give it, its English label
        and Wikipedia title, its Russian name, its English and Russian aliases, and its Russian,
        Ukrainian and Bulgarian names spelled out in Latin letters, without titles or patronymics."""
        female = it["gender"] == "Q6581072"
        names = [name]
        en = it["labels"].get("en")
        if en and not has_cyrillic(en):
            names.append(WD.english_first(en))
        if it["enwiki"]:
            names.append(WD.english_first(WD.wiki_title(it["enwiki"])))
        if it["labels"].get("ru"):
            ru_en = WD.russian_name(it["labels"]["ru"], female=female)
            names.append(ru_en if female else WD.english_first(ru_en))
        names += [WD.english_first(a) for lang, a in it["aliases"] if lang == "en" and not has_cyrillic(a)][:6]
        names += [WD.english_first(WD.russian_name(a, female=female))
                  for lang, a in it["aliases"] if lang == "ru"][:4]
        for lang in ("ru", "uk", "bg"):            # as a calendar's English spells it ('Ilya Muromets')
            plain = WD.spelled(it["labels"].get(lang, ""))
            if plain and not has_cyrillic(plain):
                names.append(WD.english_first(plain))
        return list(dict.fromkeys(_plain_name(WD.plain_name(n)) for n in names if n and WD.plain_name(n)))

    def _has_saint(self, it: dict, name: str, kind: str, days: list, idx: dict, known: dict) -> str:
        """Is this Wikidata saint one the directory already has? Returns how it was known (empty:
        it is new). When in doubt, known: a saint left out is better than the same saint twice."""
        if it["qid"] in known["qids"]:
            return "same Wikidata item"
        if it["enwiki"] and _norm_title(it["enwiki"]) in known["links"]:
            return "same Wikipedia article"
        names = self._wikidata_names(it, name)
        # the same name as a saint kept on another day ("Pachomius the Great": May 9 in the West)
        same = {_core_key(n) for n in names} & known["cores"]
        if same:
            return f"same name on another day: {min(same)}"
        all_parts = [_name_parts(n) for n in names]
        parts = [(f, os_) for f, os_ in all_parts if f and f not in _RANKS]
        places = [_norm_tok(w) for w in re.findall(r"\b[A-Z][a-z]{3,}\b", it["descs"].get("en", ""))]
        firsts = {f for f, _ in parts}
        by_stem, info = known["by_stem"], known["info"]
        # first names few saints have, however they are spelled (Theodoros is Theodore, Gavriil
        # is Gabriel: common): the rarest tell on any day near, the uncommon on the day itself
        rare_first = {f for f in firsts if 0 < len(by_stem.get(f[:5], ())) <= 3}
        uncommon = {f for f in firsts if 0 < len(by_stem.get(f[:5], ())) <= UNCOMMON}
        few = {f for f in firsts if 0 < len(by_stem.get(f[:5], ())) <= 40}
        bare = not _name_parts(_plain_name(WD.plain_name(name)))[1]      # known by a first name alone
        kinds = ("saint", "group") if kind == "saint" else ("group",)
        # on the feast day (or a day either side), or 13 days away, when Wikidata or the directory
        # gives the civil date
        exact = {WD.shift_day(m_d, k) for m_d in it["feasts"] | set(days)
                 for k in (0, -S.JULIAN_OFFSET, S.JULIAN_OFFSET)}
        cent, year = WD.century(it), it["died"] or it["born"] or 0
        cats = set(H.categories_for(name, kind))
        near = {WD.shift_day(m_d, k) for m_d in exact for k in (-1, 0, 1)}
        for day in sorted(near):
            # (Nicholas the Deacon, martyred in 1463, is not a martyr of 1938)
            cands = [c for c in idx.get(day, []) if c["kind"] in kinds
                     and not (year >= 1800 and M.lived_before(self._who(c["id"]), year - 150))]
            if not cands:
                continue
            for nm in (names if bare else [n for n, (_, os_) in zip(names, all_parts) if os_]):
                sid = self._match_on_day(nm, cands)
                if sid is not None:
                    return f"same day: {next(c['name'] for c in cands if c['id'] == sid)}"
            # the matcher reads a name without what is in parentheses, only a group's first
            # name, and will not choose between namesakes
            for c in cands:
                members = _members(c["name"])
                if rare_first and any(_close_names(f, t) for f in rare_first for t in members):
                    return f"same day, the same rare name: {c['name']}"
                if any(os_ and _name_then(members, f, os_) for f, os_ in parts):
                    return f"same day, the same name and surname or place: {c['name']}"
                if day not in exact:
                    continue
                if bare and any(_close_names(f, t) for f in firsts for t in members):
                    return f"same day, {'in a group' if c['kind'] == 'group' else 'a namesake'}: {c['name']}"
                if uncommon and any(_same_first(f, t) for f in uncommon for t in members):
                    return f"same day, an uncommon name: {c['name']}"
                if _cat_conflict(cats, set(H.categories_for(c["name"], c["kind"]))) or \
                        (cent and info.get(c["id"], ("", None))[1] and abs(info[c["id"]][1] - cent) > 1):
                    continue
                # one of those a commemoration names with nothing more said of them, or with
                # nothing against ours ('Martyrs Eustathius, Thespesius and Anatolius' has
                # Anatolius of Nicaea, 'St Bassian, founder' has Vassian of Uglich; 'Venerables
                # Nicephorus and Gennadius, Vazheozersky' has not Nicephorus of Borovsk)
                people, shared = _group_names(c["name"])
                alone = len(people) == 1 and not people[0][1] and not shared
                if c["kind"] == "group" or (alone and any(f in few for f in firsts)):
                    for f, os_ in parts:
                        if not (bare or os_):
                            continue                # 'Paul IV' when it is 'Paul IV of Constantinople'
                        for g, theirs in people:
                            against = theirs + shared
                            if _same_first(f, g) and (not os_ or not against or
                                                      any(_same_word(o, t) for o in os_ for t in against)):
                                how = "in a group" if c["kind"] == "group" else "alone"
                                return f"same day, named {how}: {c['name']}"
                if c["kind"] != "group" and places and any(_name_then(members, f, places) for f in firsts):
                    return f"same day, the same name and the place its description gives: {c['name']}"

        number = re.search(r"\b([IVX]+)\b", name)

        def fits(sid: int) -> bool:
            """No dates against it, no other number (Flavian I is not Flavian II), and the same
            first name."""
            other, c2, members = info[sid]
            if cent is not None and c2 is not None and not (-1 <= c2 - cent <= (1 if it["died"] is not None else 2)):
                return False                         # (with only a birth year, death may be two centuries on)
            theirs = re.search(r"\b([IVX]+)\b", other)
            if number and theirs and number.group(1) != theirs.group(1):
                return False
            return any(_names_similar(f, t) for f in firsts for t in members)

        # a great-martyr: there are few, and the West keeps some of them on other days and by
        # other names (Margaret is Marina), which its labels in other languages give
        if WD.GREAT_MARTYR in it["titles"]:
            labels = [it["labels"].get(lang, "") for lang in ("ru", "bg", "uk", "sr", "ro")]
            greats = set(firsts) | {_name_parts(WD.english_first(translit(lb) if has_cyrillic(lb) else lb))[0]
                                    for lb in labels if lb}
            for first in greats:
                for sid in known["great"].get(first[:5] if first else "", ()):
                    return f"a great-martyr kept on another day: {info[sid][0]}"
        # kept on another day: the same first name and a surname or place few saints have, spelled
        # alike (Klepinin, Klepinine), or a one-word name few saints have
        for o in {o for _, os_ in parts for o in os_ if len(o) >= 4}:
            having = [sid for sid in by_stem.get(o[:5], ()) if any(_same_word(o, t) for t in info[sid][2])]
            both = [sid for sid in having if fits(sid)]
            if both and len(having) <= 8:
                return f"same names: {info[both[0]][0]}"
        words = _name_words(*names)
        if len(words) == 1:
            sids = known["by_tok"].get(next(iter(words)), set())
            if len(sids) <= 3:
                sid = next((sid for sid in sids if fits(sid)), None)
                if sid is not None:
                    return f"same rare name: {info[sid][0]}"
        return ""

    def _insert_wikidata(self, it: dict, name: str, kind: str, key: str) -> int:
        cent = WD.century(it)
        cnt = H.country_from_name(name)
        gender = WD.GENDERS.get(it["gender"], "") if kind == "saint" else ""
        ru_label = it["labels"].get("ru", "")
        m = re.match(r"^([^,()]+),\s*(\S+)", ru_label)
        fields = {
            "key": key, "name": name, "core": H.core_name(name), "kind": kind,
            "gender": gender or H.gender_guess(name, kind), "gender_src": "wikidata" if gender else "name",
            "century": cent, "century_src": "wikidata" if cent is not None else "",
            "year_hint": it["died"] if kind == "saint" else None,
            "country": cnt[0] if cnt else "Unknown", "country_src": "name" if cnt else "",
            "place": cnt[1] if cnt else "",
            "categories": cats_to_str(H.categories_for(name, kind)),
            "description": it["descs"].get("en", ""),
            "ru_nominative": f"{m.group(2)} {m.group(1).strip()}" if m else ru_label,
            "sources": "|wikidata|",
            "sitelinks": dumps({"enwiki": it["enwiki"]}) if it["enwiki"] else "{}",
            "qid_hint": it["qid"],                   # the background linking takes it from here
        }
        return self.db.insert_saint(fields)

    def _collected(self) -> set[int]:
        """The entries that only a collection of saints has (addenda.py)."""
        with self.db.lock:
            return {r[0] for r in self.db.con.execute(f"SELECT id FROM saints WHERE sources IN ({COLLECTED})")}

    def _stage_addenda(self, rep: Report) -> None:
        """The saints that only a collection has: each gets an entry, or the one the directory has by
        now for the same saint."""
        rep.stage("Saints no calendar has")
        keys, by_first = self._indexes()
        collected, day = self._collected(), self._day_index()
        items: dict[str, set[int]] = {}
        with self.db.lock:
            for r in self.db.con.execute("SELECT id, qid, qid_hint FROM saints WHERE kind!='group'"):
                for q in {r["qid_hint"], r["qid"]} - {""}:
                    items.setdefault(q, set()).add(r["id"])
            told = {(r["source"], r["title"]): r["saint_id"] for r in self.db.con.execute(
                f"SELECT source, title, saint_id FROM stories WHERE source IN ({SHORT_SQL})")}
        added = 0
        for a in ADDENDA:
            kind = "group" if a.who == "g" else "saint"
            who = M.who(a.name, kind, sex=SEXES[a.who], cats=a.kinds.split(", "))
            who.dates = [M.century_span(a.century)] if a.century else []
            sid, linked = keys.get(a.key) or told.get((a.source, a.id)), None
            for other in items.get(a.item, set()) - {sid}:      # an entry with the same Wikidata item
                if self._mislinked(who, other):
                    self._unlink(self.db.get_saint(other))      # (a calendar page's link to the wrong article)
                else:
                    linked = other
            sid = sid or linked or self._addendum_known(a, who, by_first, day, collected)
            s = self.db.get_saint(sid) if sid else None
            cats = a.kinds.split(", ")
            if s is None:
                sid = self._insert_addendum(a, cats)
                added += 1
            elif sid not in collected:              # a calendar has the saint by now
                upd = {"categories": cats_to_str([*str_to_cats(s["categories"]), *cats])}
                if f"|{a.source}|" not in s["sources"]:
                    upd["sources"] = f"{s['sources']}{a.source}|"
                for col, value in (("moves", a.moves), ("qid_hint", "" if s["qid"] else a.item)):
                    if value and not s[col]:
                        upd[col] = value
                if s["century"] is None and a.century:
                    upd |= {"century": a.century, "century_src": a.source}
                self.db.update_saint(sid, upd, commit=False)
            for m, d in a.fixed:
                self.db.add_feast(sid, m, d, "", a.source, commit=False)
            self.db.add_story(sid, a.source, a.id, f"<p>{escape(a.life)}</p>", commit=False, url=a.url)
        self.db.commit()
        rep.log(f"Cloud of Witnesses and hagioi: {len(ADDENDA)} saints that no calendar has, {added} of them added")

    def _addendum_known(self, a: Addendum, who: M.Who, by_first: dict, day: dict, collected: set[int]) -> int | None:
        """The entry a calendar (or Wikidata) gave this saint since the collections were compared."""
        fits = {c["id"]: f for m_d in a.fixed for c in day.get(m_d, ())
                if c["kind"] in ("saint", "group") and c["id"] not in collected
                and (f := M.fit(who, self._who(c["id"]))) is not None}
        sid = max(fits, key=fits.get) if fits else \
            self._find_same_person(a.name, *(a.fixed or [(1, 1)])[0], who, by_first)
        return None if sid in collected else sid

    def _insert_addendum(self, a: Addendum, cats: list[str]) -> int:
        return self.db.insert_saint({
            "key": a.key, "name": H.display_name(a.name), "kind": "group" if a.who == "g" else "saint",
            "core": H.core_name(re.sub(r"\b(?:Patriarch|Foremother) (?!of\b)", "", a.name)),
            "gender": SEXES[a.who], "gender_src": a.source, "century": a.century,
            "century_src": a.source if a.century else "", "country": a.country or "Unknown",
            "country_src": a.source if a.country else "", "place": a.place, "categories": cats_to_str(cats),
            "aliases": a.also, "moves": a.moves, "sources": f"|{a.source}|",
            "qid_hint": a.item, "enrich_state": 0 if a.item else 2,         # (one without an item was looked for)
        })

    @staticmethod
    def _wc_links(e) -> str:
        if e.link:
            return dumps({"enwiki": e.link})
        if e.foreign:
            return dumps({f"{e.foreign[0]}wiki": e.foreign[1]})
        return "{}"

    @staticmethod
    def _wikical_html(m: int, d: int, e) -> str:
        parts = [f"<p><b>{W.MONTHS[m - 1]} {d}.</b> {escape(e.text)}</p>"]
        if e.members:
            parts.append("<ul>" + "".join(f"<li>{escape(x)}</li>" for x in e.members) + "</ul>")
        parts += [f"<p>{escape(n)}</p>" for n in e.notes if n]
        return "".join(parts)

    def polish_names(self, rep: Report) -> int:
        """Background step: machine-translate the Russian titles of entries that
        only the Russian calendars (Azbuka Very, Ispovednik) know and Wikidata could
        not name in English."""
        if not ((self.cfg["use_azbyka"] or self.cfg["use_ispovednik"]) and self.tr.available()):
            return 0
        only = ",".join(f"'{x}'" for x in RUSSIAN_ONLY)
        with self.db.lock:
            rows = [dict(r) for r in self.db.con.execute(
                "SELECT id, name, ru_text, sources, kind FROM saints WHERE ru_text!='' AND ru_mt=0 "
                f"AND sources IN ({only}) AND enrich_state=2 AND kind IN ('saint','group')").fetchall()]
        if not rows:
            return 0
        rep.stage(f"Translating Russian names ({self.tr.backend})")
        done = 0
        for i, r in enumerate(rows):
            rep.progress(i, len(rows), "")
            if r["kind"] == "group" and ru.together_english(r["ru_text"]):
                self.db.update_saint(r["id"], {"ru_mt": 2}, commit=False)       # (a synaxis would come out as a cathedral)
                continue
            try:
                out = self.tr.translate(r["ru_text"], "ru", "en")
            except TranslationError as e:
                rep.log(f"Translation stopped: {e}. Remaining names keep the built-in English rendering.")
                break
            if self.http.stop.is_set():
                raise Cancelled()
            if not out or has_cyrillic(out):
                self.db.update_saint(r["id"], {"ru_mt": 2}, commit=False)
                continue
            clean = re.sub(r"\s*\([^)]*\d[^)]*\)\s*$", "", out).strip()
            clean = re.sub(r"\b(st|pr|prp|sv|sschmch|mch|ven)\.\s",
                           lambda m: {"st": "St ", "ven": "Venerable "}.get(m.group(1).lower(), ""), clean, flags=re.I)
            clean = clean[:1].upper() + clean[1:]
            upd = {"ru_en": clean, "ru_mt": 1, "name": H.without_occasion(clean), "core": H.core_name(clean)}
            self.db.update_saint(r["id"], upd, commit=False)
            done += 1
            if i % 25 == 0:
                self.db.commit()
        self.db.commit()
        rep.progress(len(rows), len(rows), "")
        rep.log(f"Translated {done} Russian names")
        return done

    # ============================================================ enrich
    def enrich(self, rep: Report, limit: int | None = None, priority: list[int] | None = None) -> int:
        """Match pending saints to Wikidata. Returns how many were processed."""
        if not self.cfg["use_wikimedia"]:
            return 0
        if not self.lock.acquire(blocking=False):
            return 0
        try:
            self.http.stop.clear()
            st = self.db.stats()
            total = st["enrichable"]
            processed = 0
            rep.stage("Matching saints to Wikidata")
            if not self.db.meta("text_search_retry"):
                # saints not found by name before 1.3 get one Wikipedia text search
                self.db.retry_unmatched_with_text_search()
                self.db.set_meta("text_search_retry", 1)
            if priority:
                todo = [s for s in (self.db.get_saint(i) for i in priority) if s and s["enrich_state"] in (0, 4)
                        and s["kind"] in ("saint", "group")]
                if todo:
                    self._enrich_batch(todo, rep)
                    processed += len(todo)
            while True:
                if self.http.stop.is_set():
                    raise Cancelled()
                batch = self.db.pending_enrichment(20)
                if not batch:
                    break
                self._enrich_batch(batch, rep)
                processed += len(batch)
                st = self.db.stats()
                rep.progress(st["enriched"], total, f"{st['matched']} matched")
                if limit and processed >= limit:
                    break
            if not limit:
                self.polish_names(rep)
            return processed
        finally:
            self.lock.release()

    def enrich_one(self, sid: int, rep: Report | None = None) -> None:
        s = self.db.get_saint(sid)
        if not s or s["enrich_state"] not in (0, 4) or not self.cfg["use_wikimedia"]:
            return
        self._enrich_batch([s], rep or Report())

    def _queries(self, s: dict) -> list[str]:
        qs: list[str] = []
        core = re.sub(r"\([^)]*\)", " ", H.RELATION_TAIL.sub("", s["core"] or s["name"])).strip(" ,")
        if s.get("ru_nominative") and "|orthocal|" not in s["sources"]:
            qs.append(re.sub(r"\([^)]*\)", " ", s["ru_nominative"]).strip())
        if core:
            qs.append(core)
        head = H._name_head(core)
        if head and head != core and s["kind"] != "group":
            place = H.country_from_name(s["name"])
            qs.append(f"{head} {place[1]}" if place else head)
        if s.get("ru_en") and "|orthocal|" not in s["sources"]:
            qs.append(H.core_name(s["ru_en"]))
        return list(dict.fromkeys(q for q in qs if q and len(q) > 2))

    _SAINTLY = re.compile(r"saint|martyr|monk|\bnun\b|bishop|hermit|abbot|abbess|ascetic|priest|venerable|"
                          r"confessor|hierarch|patriarch|святой|святая|мученик|мученица|преподоб|священ|"
                          r"епископ|монах|монахиня|исповедни|праведн", re.I)

    def _choose(self, s: dict, ents: list[dict], strict: bool = False) -> dict | None:
        """The candidate that is this saint, or None. `strict` is for candidates
        found by a full-text search, which can be anyone mentioning the name."""
        core = s["core"] or s["name"]
        want = _tokset(core) | _tokset(s.get("ru_en") or "")
        f_en = _first_tok(core)
        f_ru = fold(s["ru_nominative"].split()[0])[:4] if s.get("ru_nominative") else ""
        best, best_score = None, -1.0
        for rank, ent in enumerate(ents):
            names = [S.label(ent, "en"), S.label(ent, "ru"), *S.aliases(ent, "en"), *S.aliases(ent, "ru")]
            blob = " ".join(n for n in names if n)
            toks_lat = {_letters(fold(t))[:4] for t in re.findall(r"[A-Za-z]+", blob)}
            toks_cyr = {fold(t)[:4] for t in re.findall(r"[Ѐ-ӿ]+", blob)}
            if not ((f_en and f_en in toks_lat) or (f_ru and f_ru in toks_cyr)):
                continue
            have = _tokset(blob + " " + S.description(ent, "en"))
            score = len(want & have) - rank * 0.25
            died = S.claim_time(ent, "P570") or S.claim_time(ent, "P569")
            year_close = False
            if s.get("year_hint") and died and died[1] >= 9:
                gap = abs(died[0] - s["year_hint"])
                if gap > 12:
                    continue                    # a different saint of the same name
                if gap <= 3:
                    score += 2
                    year_close = True
            elif died and s.get("century") is not None and s.get("century_src") in ("calendar", "azbyka", "ispovednik"):
                if abs(H.year_to_century(died[0]) - s["century"]) >= 2:
                    continue
            if strict:
                desc = f"{S.description(ent, 'en')} {S.description(ent, 'ru')}"
                if not (S.claim_ids(ent, "P411") or self._SAINTLY.search(desc)):
                    continue                    # an article that only mentions the saint
                ru_want = {fold(t)[:5] for t in re.findall(r"[Ѐ-ӿ]{3,}", s.get("ru_nominative") or "")}
                ru_have = {fold(t)[:5] for t in re.findall(r"[Ѐ-ӿ]{3,}", f"{blob} {S.description(ent, 'ru')}")}
                if len(want & have) + len(ru_want & ru_have) < 2 and not year_close:
                    continue                    # one shared name is not enough
                mine, theirs = roles(s["name"]), roles(f"{blob} {desc}")
                if mine and theirs and not (mine & theirs):
                    continue                    # a monk is not the martyr of the same name
            is_group = "Q16334295" in S.claim_ids(ent, "P31")
            if s["kind"] == "group":
                if not is_group and len(want & have) < 2:
                    continue
            elif is_group:
                score -= 2
            if score > best_score:
                best, best_score = ent, score
        return best

    def _label_for(self, qids: list[str]) -> dict[str, str]:
        need = [q for q in dict.fromkeys(qids) if q and q not in self._labels]
        if need:
            ents = S.wd_entities(self.http, need, props="labels", languages="en")
            for q in need:
                self._labels[q] = S.label(ents.get(q, {}), "en") or ""
        return {q: self._labels.get(q, "") for q in qids}

    _OCC_CATS = [
        (r"bishop|archbishop|patriarch|metropolitan|pope|catholicos|hierarch", "Hierarch"),
        (r"\bmonk|\bnun\b|hermit|abbot|abbess|hegumen|ascetic|anchorite|hieromonk|archimandrite|stylite", "Monastic"),
        (r"theologian|hymnographer|hymnwriter|poet|writer|philosopher", "Theologian & Hymnographer"),
        (r"soldier|military|warrior|general", "Soldier"),
        (r"monarch|\bking\b|queen|prince|princess|emperor|empress|tsar|grand duke|ruler", "Royal"),
        (r"physician|healer", "Unmercenary Healer"),
        (r"prophet", "Prophet"),
        (r"apostle|evangelist", "Apostle"),
        (r"missionary", "Equal-to-the-Apostles"),
    ]

    def _search_ids(self, s: dict, rep: Report) -> list[str] | None:
        """Wikidata candidates for a saint by name; None if the search failed."""
        if self.http.stop.is_set():
            raise Cancelled()
        try:
            for q in self._queries(s):
                ids = S.wd_search(self.http, q)
                if ids:
                    return ids
            return []
        except NetError as e:
            rep.log(f"Wikidata search failed for {s['name'][:40]}: {e}")
            self.db.update_saint(s["id"], {"enrich_state": 3}, commit=False)
            return None

    def _text_search(self, s: dict, rep: Report) -> dict | None:
        """Last resort when Wikidata's name search found no match: Wikipedia's
        full-text search, in Russian for names from the Russian calendar."""
        if s["kind"] not in ("saint", "group"):
            return None
        tried: set[tuple[str, str]] = set()
        for q in self._queries(s):
            lang = "ru" if has_cyrillic(q) else "en"
            if (lang, q.lower()) in tried:
                continue
            if len(tried) >= 2:
                break
            tried.add((lang, q.lower()))
            if self.http.stop.is_set():
                raise Cancelled()
            try:
                ids = S.wiki_search_qids(self.http, lang, q)
                ents = S.wd_entities(self.http, ids) if ids else {}
            except NetError as e:
                rep.log(f"Wikipedia search failed for {s['name'][:40]}: {e}")
                return None
            best = self._choose(s, [ents[i] for i in ids if i in ents], strict=True)
            if best:
                return best
        return None

    def _hint_ok(self, s: dict, ent: dict) -> bool:
        """Is the item a calendar entry's Wikipedia link points to really this saint?"""
        types = set(S.claim_ids(ent, "P31"))
        if not (types & {"Q5", "Q16334295", "Q14756018"} or S.claim_ids(ent, "P411")):
            return False                      # a place, a title, an event...
        died = S.claim_time(ent, "P570") or S.claim_time(ent, "P569")
        if s.get("year_hint") and died and died[1] >= 9 and abs(died[0] - s["year_hint"]) > 15:
            return False
        if s["kind"] == "saint" and "Q5" not in types:
            return False                      # e.g. an article about a pair of saints
        return True

    def _enrich_batch(self, batch: list[dict], rep: Report) -> None:
        cands: dict[int, list[str]] = {}
        unresolved: list[dict] = []
        for s in batch:
            if s.get("qid_hint"):
                cands[s["id"]] = [s["qid_hint"]]
                continue
            if s["enrich_state"] == 4:          # searched by name before: only the text search is new
                unresolved.append(s)
                continue
            ids = self._search_ids(s, rep)
            if ids is not None:
                cands[s["id"]] = ids
        try:
            all_ids = [q for ids in cands.values() for q in ids]
            ents = S.wd_entities(self.http, all_ids) if all_ids else {}
        except NetError as e:
            rep.log(f"Wikidata fetch failed: {e}")
            for sid in cands:
                self.db.update_saint(sid, {"enrich_state": 3}, commit=False)
            self.db.commit()
            return
        chosen: dict[int, dict] = {}
        retry: list[dict] = []
        for s in batch:
            if s["id"] not in cands:
                continue
            if s.get("qid_hint"):
                ent = ents.get(s["qid_hint"])
                if ent and self._hint_ok(s, ent):
                    chosen[s["id"]] = ent
                else:
                    retry.append(s)
                continue
            best = self._choose(s, [ents[q] for q in cands[s["id"]] if q in ents])
            if best:
                chosen[s["id"]] = best
            else:
                unresolved.append(s)
        for s in retry:                        # the link was no good: fall back to a name search
            self.db.update_saint(s["id"], {"qid_hint": ""}, commit=False)
            ids = self._search_ids(s, rep)
            if ids is None:
                continue
            try:
                more = S.wd_entities(self.http, ids) if ids else {}
            except NetError as e:
                rep.log(f"Wikidata fetch failed: {e}")
                self.db.update_saint(s["id"], {"enrich_state": 3}, commit=False)
                continue
            best = self._choose(s, [more[q] for q in ids if q in more])
            if best:
                chosen[s["id"]] = best
            else:
                unresolved.append(s)
        for s in unresolved:                   # Wikidata knows no such name: try Wikipedia's text search
            best = self._text_search(s, rep)
            if best:
                chosen[s["id"]] = best
            else:
                self.db.update_saint(s["id"], {"enrich_state": 2, "enriched_at": time.time()}, commit=False)
        # resolve birthplaces -> countries, citizenship and occupation labels
        place_ids = [q for e in chosen.values() for q in S.claim_ids(e, "P19")[:1]]
        try:
            places = S.wd_entities(self.http, place_ids, props="labels|claims", languages="en") if place_ids else {}
            country_ids = [q for p in places.values() for q in S.claim_ids(p, "P17")[:1]]
            extra = [q for e in chosen.values() for q in S.claim_ids(e, "P27")[:1] + S.claim_ids(e, "P106")[:4]
                     + S.claim_ids(e, "P39")[:3]]
            labels = self._label_for(country_ids + extra)
        except NetError as e:
            rep.log(f"Wikidata label lookup failed: {e}")
            places, labels = {}, {}
        for sid, ent in chosen.items():
            self._apply(sid, ent, places, labels)
        self.db.commit()

    def _namesakes(self, a: int, b: int) -> bool:
        """Do the calendars tell two entries that Wikidata has one item for apart? (A saint that only a
        collection has was compared with all the others.)"""
        if {a, b} & self._collected():
            return True
        x, y = self._who(a), self._who(b)
        return M.clash(x, y, day=False) or M.other_times(x, y) or M.other_company(x, y) or self._listed_together(a, b)

    def _unlink(self, s: dict) -> None:
        """Take the Wikidata item of a namesake from an entry, and what it told."""
        upd: dict = {"qid": "", "qid_hint": "", "sitelinks": "{}"}
        if s["qid"]:
            upd |= {"enrich_state": 2,
                    **dict.fromkeys(("wikilabel", "description", "aliases", "born", "died", "image"), "")}
        if s["century_src"] == "wikidata":
            dates = self._who(s["id"]).dates
            upd["century"], upd["century_src"] = (H.year_to_century(dates[0][1]), "calendar") if dates else (None, "")
        if s["country_src"].startswith("wikidata"):
            upd |= {"country": "Unknown", "country_src": "", "place": ""}
        self.db.update_saint(s["id"], upd, commit=False)
        self.db.drop_article(s["id"])

    def _apply(self, sid: int, ent: dict, places: dict, labels: dict) -> None:
        s = self.db.get_saint(sid)
        if not s:
            return
        qid = ent.get("id", "")
        other = self.db.saint_by_qid(qid, exclude=sid) if s["kind"] != "group" else None
        if other and self._namesakes(sid, other["id"]):
            # the item of someone of the same name: it is the saint's whose calendar links to it, or who had it first
            if s["qid_hint"] != qid or other["qid_hint"] == qid:
                self.db.update_saint(sid, {"qid_hint": "", "enrich_state": 2, "enriched_at": time.time()}, commit=False)
                return
            self._unlink(other)
        elif other:
            sid = other["id"] if self._merge(sid, other["id"]) == sid else sid
            s = self.db.get_saint(sid)
            if not s:
                return
        upd: dict = {"qid": qid, "enrich_state": 1, "enriched_at": time.time()}
        en_label = S.label(ent, "en")
        if en_label and not has_cyrillic(en_label):
            upd["wikilabel"] = en_label
        desc = S.description(ent, "en")
        if desc and not has_cyrillic(desc):
            upd["description"] = desc[:300]
        al = [a for a in S.aliases(ent, "en") if not has_cyrillic(a)][:8]
        if al:
            upd["aliases"] = " | ".join(al)
        if s["kind"] != "group":
            g = next((S.GENDERS[q] for q in S.claim_ids(ent, "P21") if q in S.GENDERS), None)
            if g:
                upd["gender"], upd["gender_src"] = g, "wikidata"
        born, died = S.claim_time(ent, "P569"), S.claim_time(ent, "P570")
        if born:
            upd["born"] = born[2]
        if died:
            upd["died"] = died[2]
        ref = died or born
        if ref and s["kind"] != "group":
            upd["century"], upd["century_src"] = H.year_to_century(ref[0]), "wikidata"
        pl = S.claim_ids(ent, "P19")[:1]
        country = None
        if pl and pl[0] in places:
            p = places[pl[0]]
            plabel = S.label(p, "en")
            cq = S.claim_ids(p, "P17")[:1]
            country = H.normalize_country(labels.get(cq[0], "")) if cq else None
            if plabel:
                upd["place"] = plabel
            if country:
                upd["country"], upd["country_src"] = country, "wikidata: birthplace"
        if not country:
            cz = S.claim_ids(ent, "P27")[:1]
            c2 = H.normalize_country(labels.get(cz[0], "")) if cz else None
            if c2 and s["country"] == "Unknown":
                upd["country"], upd["country_src"] = c2, "wikidata: citizenship"
        occ = " ".join(labels.get(q, "") for q in S.claim_ids(ent, "P106")[:4] + S.claim_ids(ent, "P39")[:3])
        occ += " " + (desc or "")
        cats = str_to_cats(s["categories"])
        for rx, cat in self._OCC_CATS:
            if re.search(rx, occ, re.I) and cat not in cats:
                cats.append(cat)
        upd["categories"] = cats_to_str(cats)
        img = S.claim_string(ent, "P18")
        if img:
            upd["image"] = img
        upd["sitelinks"] = dumps(S.sitelinks(ent))
        # Russian-only entries: replace the rough rendering with Wikidata's English name
        if russian_only(s["sources"]) and en_label and not has_cyrillic(en_label) and not s["ru_mt"]:
            title = ru.title_of(s["ru_text"])[0]
            if s["kind"] != "group":
                upd["name"] = f"{title} {en_label}".strip()
                upd["core"] = en_label
        self.db.update_saint(sid, upd, commit=False)


def church_date_today(calendar: str) -> tuple[int, int]:
    today = dt.date.today()
    if calendar == "old":
        return S.civil_to_church(today)
    return today.month, today.day
