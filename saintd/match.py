"""Telling saints apart: does a commemoration name the saint an entry of the directory has, or
someone else of the same or a like name? The calendars rarely say it the same way ('Serapion the
Martyr', 'Venerable Serapion of Thmuis'), so this weighs what each says: the first name however it
is spelled, surnames and places, titles, numbers and dates."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Hashable, Iterable, Mapping, TypeVar

from . import heuristics as H
from .text import STOPWORDS as _STOP
from .text import _letters, fold, has_cyrillic, unaccent

# ---------------------------------------------------------------- names

_ADJ_SUFFIX = re.compile(r"(?:skaia|skaya|skii|skiy|sky|ski|skoi|skoe|ianin|anin|enin|ian|ensis|ite)$")
_MATCH_STOP = {"fool", "christ", "for", "sake", "hermit", "recluse", "faster", "zatvornik", "abbot", "hieromonk",
               "presbyter", "deacon", "archdeacon", "reader", "wonderworking", "monastery", "church", "with",
               "and", "other", "others", "his", "her", "their", "godbearer", "god", "bearer", "theophorus",
               "theophoros", "all", "praised", "glorious"}
_EPITHETS = {"great", "new", "younger", "elder", "first", "called"}   # tell namesakes apart
_MARTYRISH = {"Martyr", "Hieromartyr", "Great-martyr", "New Martyr"}
_NOT_MARTYR = {"Monastic", "Righteous", "Fool-for-Christ", "Royal", "Prophet"}


# (Evia and Euboea, 'the Athonite' and 'of Mount Athos', 'Eugene of Aitola' and 'Eugenius of Aetolia')
_ONE_PLACE = {"evia": "euboea", "athonite": "athos", "aitola": "aetolia"}


@lru_cache(maxsize=100_000)
def norm_tok(t: str) -> str:
    """One word of a name as the calendars' spellings share it."""
    t = fold(t)
    t = _ONE_PLACE.get(t, t)
    # common transliteration variants: Yelkhovsky/Elkhovsky, Tsitserov/Cicerov, Aleksander/Alexander
    t = re.sub(r"^[iy]e", "e", t).replace("ts", "c").replace("tz", "c").replace("x", "ks")
    t = re.sub(r"(?<=[aeo])j", "i", t)
    t2 = _ADJ_SUFFIX.sub("", t)
    return _letters(t2 if len(t2) >= 3 else t)


def name_parts(text: str) -> tuple[str, list[str]]:
    """(normalised first name, other significant tokens) of a title. Surnames
    in parentheses ('Alexander (Shchukin)') count; dates do not."""
    text = unaccent(text)
    core = H.match_core(text) if not has_cyrillic(text) else text
    paren = " ".join(p for p in re.findall(r"\(([^()]*)\)", H.expand(text)) if not re.search(r"\d", p))
    toks = [t for t in re.findall(r"[A-Za-z][A-Za-z']+", core + " " + paren)]
    fn = H.first_name(core)
    first = norm_tok(fn) if fn else ""
    others = []
    for t in toks:
        ft = fold(t)
        if t == fn or (ft in _STOP and ft not in _EPITHETS) or ft in _MATCH_STOP or len(t) < 3 \
                or re.fullmatch(r"[IVX]+", t):
            continue
        others.append(norm_tok(t))
    return first, list(dict.fromkeys(others))


def names_similar(a: str, b: str) -> bool:
    if a == b:
        return True
    a, b = a.lstrip("h") or a, b.lstrip("h") or b      # Hadrian/Adrian, Hilarion/Ilarion
    if not a or not b or a[0] != b[0]:
        return False
    if len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5]:
        return True
    if SequenceMatcher(None, a, b).ratio() >= 0.75:
        return True
    # Russian renders Greek theta as "f" (Feodor/Theodore, Dosifei/Dositheus)
    a2, b2 = a.replace("f", "t"), b.replace("f", "t")
    return SequenceMatcher(None, a2, b2).ratio() >= 0.8


def greek_key(name: str) -> str:
    """A first name as its Russian and Greek spellings share it, without its ending: Filofei and
    Philothea -> 'filof', Ierofey and Hierotheos -> 'erof', Feona and Theonas -> 'feon' (but
    Feodor 'feodor' and Theodosius 'feodos')."""
    t = fold(name).lower()
    for a, b in (("ph", "f"), ("th", "f"), ("kh", "h"), ("ch", "h"), ("y", "i"), ("j", "i"), ("b", "v"), ("w", "v")):
        t = t.replace(a, b)
    t = re.sub(r"^h?i(?=[aeiou])|^h", "", re.sub(r"[^a-z]", "", t))
    t = re.sub(r"[aeiou]+$", "", re.sub(r"s$", "", t)) or t
    return t[:6]


@lru_cache(maxsize=100_000)
def tok_eq(a: str, b: str) -> bool:
    if len(a) < 3 or len(b) < 3:
        return a == b
    p, alike = min(4, len(a), len(b)), SequenceMatcher(None, a, b).ratio()
    if a[:p] == b[:p] and alike >= 0.6:             # (Bogorodsky is not Bogoyavlensky)
        return True
    # transliteration drift: Diveyevo/Diveevo, Zasyedatelev/Zasedatelev; Tevar/Thievart, Tseitlin/Zeitlin
    least = 0.75 if a[:2] == b[:2] else 0.8 if a[0] == b[0] or min(len(a), len(b)) >= 6 else 0.9
    return len(a) >= 5 and len(b) >= 5 and alike >= least


def cat_conflict(a: set, b: set) -> bool:
    """Is one a martyr and the other a monk, a prophet, a prince who was none (a passion-bearing
    prince is the prince)?"""
    am, bm = bool(a & _MARTYRISH), bool(b & _MARTYRISH)
    return am != bm and bool(((b if am else a) & _NOT_MARTYR) - ((a if am else b) & {"Royal"}))


# words a name may begin with that are not a first name ('Patriarch Methodios I of Constantinople')
RANKS = {"abba", "amma", "venerables", "hieromartyrs", "monastics", "archdeacon", "deaconess", "woman", "women", "wonderworker", "wonderworkers", "unmercenary", "unmercenaries",
         "patriarch", "pope", "king", "queen", "prince", "princess", "tsar", "tsaritsa", "tsarevich", "emperor",
         "empress", "grand", "duke", "duchess", "bishop", "archbishop", "metropolitan", "abbot", "abbess", "elder",
         "father", "mother", "holy", "despot", "voivode", "hieromonk", "archimandrite", "priest", "deacon",
         "protopresbyter", "archpriest", "monk", "nun", "schemamonk", "schemanun", "hegumen", "starets"}

# words of a commemoration that name no one ('Equal-to-the-Apostles', 'Presbyters', 'founder')
NOT_NAMES = {
    "martyr", "martyrs", "hieromartyr", "hieromartyrs", "venerable", "venerables", "venerablemartyr",
    "venerablemartyrs", "greatmartyr", "neomartyr", "neomartyrs", "saint", "saints", "st", "sts", "holy", "new",
    "righteous", "right", "believing", "blessed", "confessor", "confessors", "passion", "bearer", "bearers",
    "passionbearers", "royal", "crown", "princes", "duchesses", "virgin", "apostle", "apostles", "equal", "equals",
    "prophet", "prophetess", "presbyter", "presbyters", "hieromonks", "hieroschemamonk", "schema", "monks", "nuns",
    "deaconess", "founder", "founders", "wonderworker", "wonderworkers", "companions", "synaxis", "relics",
    "uncovering", "translation", "finding", "transfer", "opening", "glorification", "burial", "repose", "commemoration", "memory", "martyrdom", "to", "the", "of", "in", "and",
    "with", "him", "his", "her", "their", "them", "all", "other", "others", "who", "sleepers", "our", "pious", "wife",
    "husband", "newly", "revealed", "physician", "physicians", "sake", "christ", "nameless", "unnamed",
    "innocents", "infants", "slain", "killed", "beheaded", "leader", "leaders", "unmercenaries", "unmercenary",
    "illustrious", "glorious", "laudable", "praised", "elder", "elders", "startsi", "startsy", "proto",
}

_NO_NAMES = {norm_tok(w) for w in NOT_NAMES}

_SOUNDS = (("ph", "f"), ("th", "f"), ("kh", "h"), ("ch", "h"), ("rh", "r"), ("ck", "k"), ("qu", "ko"), ("x", "ks"), ("y", "i"),
           ("j", "i"), ("w", "v"), ("b", "v"), ("ou", "u"), ("ae", "e"), ("au", "av"), ("eu", "ev"),
           ("c", "k"), ("nd", "nt"), ("ei", "i"), ("ai", "e"), ("e", "i"))
_ENDING = re.compile(r"(?:ius|ios|iu|io|ias|ia|us|os|as|is|es|s|a|e|i|o|u)$")
_VOWELS = re.compile(r"[aeiou]+$")


@lru_cache(maxsize=100_000)
def sound(name: str) -> str:
    """How a first name sounds without its ending, however Greek, Latin and Russian spell it:
    Auxentius and Avksenty -> 'avksint', Syncletica and Sinklitikya -> 'sinklitik', Hyacinth and
    Iakinf -> 'akinf'."""
    t = re.sub(r"[^a-z]", "", fold(name))
    t = re.sub(r"(?:eus|eos|ew|ey|ei)$", "", t) if len(t) > 5 else t
    t = re.sub(r"(?<=[aeiou])h$", "", t)
    t = re.sub(r"(?<![aeiouyj])oe(?=[a-z])", "i", t)            # Phoebe, Oecumenius; not Joel, Zoe
    for a, b in _SOUNDS:
        t = t.replace(a, b)
    t = re.sub(r"(.)\1+", r"\1", t)
    t = re.sub(r"^h", "", t)
    t = re.sub(r"^i(?=[aou])", "", t)
    for ending in (_ENDING, _VOWELS):                           # Nicholas, Nikolaos
        t2 = ending.sub("", t) if len(t) > 3 else t
        t = t2 if len(t2) >= 3 else t
    return t


_MALE_A = {"sava", "sabba", "savva", "saba", "nikita", "luka", "foma", "kosma", "kuzma", "zosima", "iona", "ilia",
           "ilya", "elia", "elisha", "joshua", "isaia", "jeremia", "ieremia", "zakharia", "zaharia", "anania",
           "azaria", "akila", "aquila", "arefa", "foka", "vavila", "juda", "iuda", "malachia", "sofonia", "gurya",
           "guria", "osia", "avdia", "agabba", "barsaba", "tobia", "antipa", "patapa", "sisa", "koprya"}


# the same name in the forms that share too few letters
_SAME_NAME = """
    john ioan ioann ivan jovan ioannes|james jacob iakov iakovos jakov|elijah elias ilia ilya ilias|isaiah isaias isaia
    jonah jonas iona|hannah anna anne|peter petar petr|paul pavel pavle|george georgi georgiy georgios djordje|
    basil vasily vasilije vasilios vasile|stephen stefan stephan|michael mikhail mihail|theodore feodor teodor todor|
    nicholas nikolai nikola nicolae nikolaos|alexis alexius alexios alexei alexey aleksei aleksey aleksy alexy|nicasius nicaise|catherine katherine ekaterina|luke luka|mark marko marcus markos|
    andrew andrei andreas andrej|job iov jov|joseph iosif josif|joachim ioakim|jeremiah jeremias ieremia|
    zechariah zachariah zacharias zakhariya zaharia|habakkuk abbacum avvakum|obadiah abdias avdiy|hosea osee osiya|
    haggai aggaeus aggeus aggey|zephaniah sophonias sofoniya|micah michaeas mikhey|nahum naum|malachi malachias malakhiya|
    ezekiel iezekiil|caius gaius gay|quadratus codratus kodrat|bibiana viviana vivian|cloud clodoald klod|
    silouan silvanus siluan|jerome ieronim|lawrence laurence lavrenty|eugene eugenius evgeny|susanna sosanna|
    zenaida zenais|helen helena elena|irene irina eirene|moses moisey moise|tryphon trypho trifon|
    therapon therapont therapontus ferapont|speusippus peusippos spevsipp|eleusippus elasippos elevsipp|
    meleusippus mesippos melevsipp|macedonius macedonian makedony makedonij|tycho tychon tikhon tihon|
    jude judas juda iuda|terence terentius terentios terenty|cyrus kyros kir|heliconis helikonis elikonida heliconida|
    theosterictus theocteristos theosteriktos feostirikt|aninus aninas anina ananias ananiya ananya|
    phantinus phantinos fantinus fantin|agape agapia|libya libye liviya|anthony antony antonios antonius antoniy anton|nicetas niketas nikita nikitas""".split("|")
_ALIAS = {n: group.split()[0] for group in _SAME_NAME for n in group.split()}


def _sex_of_name(name: str) -> str:
    """'f' for a woman's name, 'm' for a man's, '' when its ending does not say."""
    n = re.sub(r"[^a-z]", "", fold(name))
    if n in H.FEMALE_NAMES:
        return "f"
    if n in _MALE_A:
        return "m"
    if n.endswith(("a", "ais")):
        return "f"
    if n.endswith("e"):
        return "m" if re.search(r"(?:ore|ome|ude|ose|uke|gene)$", n) else ""
    return "m" if re.search(r"(?:[ueaoi]s|y|ii|n|r|l|d|t|k|m)$", n) else ""


def _sex_known(name: str) -> bool:
    """Is it a first name the app knows?"""
    n = fold(name)
    return n in H.FEMALE_NAMES or n in _MALE_A or n in _ALIAS


def _sexes_differ(a: str, b: str) -> bool:
    """Anysius and Anysia; but not Mausimas and Mavsima, one man's name as Greek and Russian end it."""
    x, y = _sex_of_name(a), _sex_of_name(b)
    if {x, y} != {"m", "f"}:
        return False
    his, hers = (fold(a), fold(b)) if x == "m" else (fold(b), fold(a))
    return hers in H.FEMALE_NAMES or not his.endswith(("as", "es"))


@lru_cache(maxsize=50_000)
def _spelled(name: str) -> tuple[str, str, str, str]:
    """A first name's letters, the common form of its spellings, its sound and whose it is."""
    f = fold(name)
    return _letters(f), _ALIAS.get(f, name), sound(name), _sex_of_name(name)


@lru_cache(maxsize=100_000)
def name_level(a: str, b: str) -> int:
    """How alike two first names are: 3 the same, 2 the same as it sounds, 1 much alike (which
    needs something else to agree), 0 different. A man's name is never a woman's (Anysius, Anysia)."""
    (x, alias, p, sex), (y, alias2, q, sex2) = _spelled(a), _spelled(b)
    if not x or not y:
        return 0
    if x == y or alias == alias2:
        return 3
    if p != q and x.lstrip("h")[:1] != y.lstrip("h")[:1] and _alike_at_most(p, q) < 0.8:
        return 0                                    # (most pairs: the rest takes time)
    if {sex, sex2} == {"m", "f"} and _sexes_differ(a, b):
        return 0
    if p == q:
        return 3 if sex == sex2 != "" else 2        # Sergios, Sergius
    if {p + "in", p + "ian"} & {q} or {q + "in", q + "ian"} & {p}:
        return 0                                    # Marcellus and Marcellinus, Julius and Julian
    if names_similar(x, y) or (_alike_at_most(p, q) >= 0.8 and SequenceMatcher(None, p, q).ratio() >= 0.8):
        return 1
    return 0


def _alike_at_most(p: str, q: str) -> float:
    """The most SequenceMatcher could find two words alike: by the letters they share."""
    return 2 * sum(min(p.count(c), q.count(c)) for c in set(p)) / (len(p) + len(q))


# ---------------------------------------------------------------- dates

_BC = re.compile(r"(?i)\bB\.?\s?C\b\.?|\bдо\s*(?:Р\.?\s*Х|н\.?\s*э)\.?")
_DAY = re.compile(r"(?i)\b(?:jan|feb|mar|apr|may|june?|july?|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b(?!\d)|"
                  r"\b\d{1,2}\s+(?:jan|feb|mar|apr|may|june?|july?|aug|sep|oct|nov|dec)[a-z]*\b")
_ORDINAL = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)\b")
_YEAR = re.compile(r"(?<!\d)(?<!\d\.)(\d{3,4})(?!\d|st|nd|rd|th)")
_SHORT_YEAR = re.compile(r"(?i)^\W*(?:(?:c|ca|circa|ad|about|after|before|ок|около|после|до)\b\.?\s*)*(\d{2})"
                         r"(?:\s*[-–]\s*(\d{2,3}))?(?:\s*ad)?\W*$")
_ROMANS = re.compile(r"(?<![^\W\d_])([IVXLХ]{1,6})(?![^\W\d_])")


def century_span(c: int) -> tuple[int, int]:
    """The first and last year of a century (-9: 900 to 801 BC)."""
    return ((c - 1) * 100 + 1, c * 100) if c > 0 else (c * 100, c * 100 + 99)


_LATER = re.compile(r"(?i)прославлени|обретени|перенесени|возвращени|избрани|освящени|glorif|canoni[sz]|uncover|translat")


def dates_in(text: str, *, later: bool = False) -> list[tuple[int, int]]:
    """The dates a commemoration gives in brackets, each as its first and last year (before Christ:
    below 0): '(609–620)' -> (609, 620), '(6th-8th centuries)' -> (501, 800), '(XIII)' -> (1201,
    1300), '(820 до Р.Х.)' -> (-820, -820); with `later`, those of the finding of the relics or the
    glorification instead: '(прославление 1978)'."""
    out = []
    for inner in re.findall(r"[(\[]([^()\[\]]*)[)\]]", text or ""):
        if bool(_LATER.search(inner)) != later:
            continue
        bc = bool(_BC.search(inner))
        inner = _DAY.sub(" ", _BC.sub(" ", inner))
        years = [int(y) for y in _YEAR.findall(inner) if 100 <= int(y) <= 2100]
        m = _SHORT_YEAR.match(inner)
        if m:
            years = [int(y) for y in m.groups() if y]
        if years:
            lo, hi = min(years), max(years)
        else:
            cents = [int(c) for c in _ORDINAL.findall(inner)] if re.search(r"(?i)\bc(?:ent|\b)", inner) else []
            if not cents and (has_cyrillic(inner) or not re.search(r"[A-Za-z]", _ROMANS.sub("", inner))):
                cents = [H.roman_to_int(r.replace("Х", "X")) or 0 for r in _ROMANS.findall(inner)]
            cents = [c for c in cents if 1 <= c <= 21]
            if not cents:
                continue
            lo, hi = century_span(min(cents))[0], century_span(max(cents))[1]
        out.append((-hi, -lo) if bc else (lo, hi))
    return out


# ---------------------------------------------------------------- who

# titles, ranks and epithets many saints share: they tell namesakes apart, but do not prove two the same
_COMMON = {norm_tok(w) for w in """
    confessor new younger elder great first second third called hermit recluse faster ascetic stylite silent soldier
    warrior general martyr fool christ wonderworker bishop archbishop patriarch metropolitan pope catholicos abbot
    abbess hegumen igumen monk nun hieromonk schemamonk hieroschemamonk schemanun schema presbyter protopresbyter
    archpriest priest deacon archdeacon deaconess reader righteous venerable holy merciful king queen prince princess
    emperor empress virgin founder enlightener missionary apostle disciple disciples companion companions successor
    patron born near under early later ancient old son friend noble tradition death martyred venerated desert hesychast
    philosopher one two man mount mountain monastery monastic convent abbey hermitage lavra laura caves cave pechersk
    pechersky church churches saint saints east eastern west western north northern south southern island isle river
    city village province country land sword beheading beheaded fire burned alive drowned drowning stoned crucified hanged
    scourging scourged cast thrown pit lime boiling sea beasts torture tortured dragged persecution reposed relics
    abba amma stylites teacher teachers attendant noble family brother brothers sister sisters child children youth
    youths infant infants father fathers mother mothers elders monks nuns soldiers women woman men martyrs confessors myriad
    senators sinaites orthodox orthodoxy
    virgins bishops presbyters priests deacons hieromonks archimandrite monkmartyr nunmartyr hieromartyr greatmartyr
    neomartyr protomartyr three four five six seven eight nine ten twelve forty fifty sixty seventy hundred thousand
    """.split()}
# places many saints come from: they count for less
_WIDE = {norm_tok(w) for w in """
    constantinople rome alexandria jerusalem antioch kiev kievo egypt palestine syria persia africa greece italy
    france gaul germany spain ireland england scotland wales britain brittany russia rus georgia serbia bulgaria
    romania cyprus crete athos moscow novgorod asia minor cappadocia sicily armenia siberia thrace macedonia
    russian greek georgian bulgarian serbian romanian irish roman syrian egyptian persian
    """.split()}


# what a saint was, in the calendars' words: more alike than the name alone when both say it
_ROLES = {w: names.split()[0] for names in """deacon deaconess archdeacon|presbyter priest protopresbyter archpriest hieromonk|
    confessor|soldier warrior general|reader|hermit recluse anchorite desert|stylite stylites|abbot abbess hegumen igumen|
    faster|king queen emperor empress tsar tsaritsa|prince princess duke duchess|pope|patriarch|fool|virgin maiden|
    youth child|physician doctor healer|wonderworker|righteous|founder|enlightener|hymnographer melodist|disciple|
    great|new|younger|elder|merciful|silent|synaxis""".split("|") for w in names.split()}


@dataclass
class Who:
    """What one or more commemorations say of a saint, or of a group."""
    kind: str = "saint"
    firsts: list[str] = field(default_factory=list)            # the first names it goes by
    words: set[str] = field(default_factory=set)               # surnames, places, epithets of the name
    surnames: set[str] = field(default_factory=set)            # those of them that are no place
    more: set[str] = field(default_factory=set)                # other words said of it
    kin: set[str] = field(default_factory=set)                 # relatives and teachers it is told by
    cats: set[str] = field(default_factory=set)
    titled: list[set[str]] = field(default_factory=list)       # the categories of each commemoration
    sexes: set[str] = field(default_factory=set)               # Male, Female: when a calendar says so
    numbers: set[str] = field(default_factory=set)             # III of Constantine III
    names: list[str] = field(default_factory=list)             # the first names of all it tells of, if several
    count: int | None = None                                   # how many a group was: the 40 Martyrs
    houses: set[str] = field(default_factory=set)              # John of 'the Monastery of St John the Baptist'
    dates: list[tuple[int, int]] = field(default_factory=list)      # when it lived, first and last year
    relics: list[tuple[int, int]] = field(default_factory=list)     # when its relics were found or moved
    alone: set[str] = field(default_factory=set)               # a title one saint of the name has: Prophet
    roles: set[str] = field(default_factory=set)               # deacon, soldier, recluse
    event: bool = False                                        # kept only for its relics or its repose
    loose: bool = False                                        # a group told by its first: 'and companions'
    listed: bool = False                                       # its names are only a list: 'Fathers slain at Sinai: ...'
    led: bool = True                                           # no one else named: 'X', 'X and his companions'
    company: bool = False                                      # a saint's line that tells of others: 'and his mother'
    links: set[str] = field(default_factory=set)               # its Wikipedia article, its Wikidata item
    pages: set[str] = field(default_factory=set)               # its own page on Azbuka Very

    def name_members(self, lines: Iterable[str]) -> None:
        """The people a list under a group's line names."""
        named = [n for line in map(unaccent, lines) if (told := people_in(line))
                 for n in ([x for x in told if not _is_place(x, line)] or told[:1])]       # ('Rostov Wonderworkers: Bishop ...')
        self.names += [n for n in named if n not in self.names]
        self.listed = self.listed or bool(named and not self.firsts)
        self.firsts = self.firsts or self.names[:1]
        self.words |= {norm_tok(n) for n in named} - {norm_tok(f) for f in self.firsts}
        self.led = self.led and not named
        if named and "seventy" in self.roles:       # 'Holy Apostles of the Seventy:' a few of them
            self.count = None

    def join(self, other: "Who") -> None:
        """Another commemoration of the same saint."""
        self.event = other.event and (self.event or not self.firsts)
        self.loose = self.loose or other.loose
        self.listed = (self.listed or not self.firsts) and (other.listed or not other.firsts)
        self.led = self.led and other.led
        self.company = self.company or other.company
        self.firsts += [f for f in other.firsts if f not in self.firsts]
        self.words |= other.words
        self.surnames |= other.surnames
        self.more |= other.more
        self.kin |= other.kin
        self.cats |= other.cats
        self.titled += [t for t in other.titled if t not in self.titled]
        self.sexes |= other.sexes
        self.numbers |= other.numbers
        self.names += [n for n in other.names if n not in self.names]
        self.count = self.count or other.count
        self.houses |= other.houses
        self.dates += [d for d in other.dates if d not in self.dates]
        self.relics += [d for d in other.relics if d not in self.relics]
        self.alone |= other.alone
        self.roles |= other.roles
        self.links |= other.links
        self.pages |= other.pages


_CAPITAL = re.compile(r"[A-Z][A-Za-z']{2,}")
_NUMBER = re.compile(r"\b([IVX]+)\b(?!\.)")
_SURNAME = re.compile(r"(?:[oe]v|[iy]n|sk[iy]y?|ts[iy]|ich|[iyu]uk|uk|ko|yan|shvili|dze|ava|escu|eanu|aru|oglou|akis|idis)$")
_KIN = (r"(?:father|mother(?! of God)|brother|sister|son|daughter|disciple|wife|husband|widow|grandson|granddaughter|nephew|niece|"
        r"uncle|aunt|cousin|teacher|mentor|successor|companion|friend|attendant|pupil|follower|contemporary|relative) "
        r"(?:of|to)\b.*$")
_RELATIVE = re.compile(r"(?:,\s+(?:the\s+)?(?:[\w-]+\s+){0,2}?|\s+(?:the\s+(?:[\w-]+\s+){0,2}?)?)" + _KIN, re.I)


def without_kin(name: str) -> str:
    """A name without the relatives and teachers it is told by: 'Caesaria, the gifted sister of
    Caesarius of Arles' -> 'Caesaria'."""
    return _RELATIVE.sub("", name).strip(" ,.") or name


_SEVENTY = re.compile(r"\b(?:one )?(?:of|from) (?:the )?(?:70|Seventy)\b(?: Apostles)?", re.I)
_HOUSES = r"(?:monastery|convent|church|cathedral|skete|lavra|cell|chapel|hermitage|abbey)"
_TITLED = r"(?:the )?(?:(?:holy|prophet|apostles?|archangels?|forerunner|(?:great )?martyrs?|saints?|sts?)\.? )+"
_MORE = r"(?: (?!(?:in|at|near|on|of|under|by)\b)[\w'-]+)"
_HOUSE = re.compile(rf"\b{_HOUSES} of {_TITLED}([a-z][\w'-]+){_MORE}{{0,4}}|"           # (not 'of the Saints of Valaam Monastery')
                    rf"\b(?:of|at|in|from|near) {_TITLED}(?!of\b)([a-z][\w'-]+){_MORE}{{0,3}}? {_HOUSES}\b", re.I)
_BETWEEN = re.compile(r"([,;:&]|\b(?:and|with)\b)", re.I)
_PLACED = re.compile(r"\b(?:of|in|at|from|near|by|under|on|(?<!-)to(?!-))\b.*$|\b(?:who|whose|whom|which|where|during)\b.*$", re.I)
PLACE_WORD = re.compile(r"(?:sky|skiy|skii|ski|skaya|skaia|ensis)$", re.I)
_COUNTS = dict(zip("""one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen
    seventeen eighteen nineteen twenty""".split(), range(1, 21))) | dict(zip(
        "thirty forty fifty sixty seventy eighty ninety".split(), range(30, 100, 10)))


def _names_no_one(word: str) -> bool:
    w = fold(word)
    return any(x in NOT_NAMES or x in RANKS or x in _COUNTS or norm_tok(x) in _COMMON for x in (w, w.rstrip("s")))


def people_in(title: str) -> list[str]:
    """The first names a group's title gives: 'Martyrs Meletius Stratelates, Stephen, and John' ->
    ['Meletius', 'Stephen', 'John']."""
    parts = _BETWEEN.split(re.sub(r"\([^()]*\)", " ", title))
    out, place = [], False
    for part, sep in zip(parts[::2], ["", *parts[1::2]]):
        head = _PLACED.sub("", part)
        names = [t for t in re.findall(r"\b[A-Z][a-z'\u2019]\w*", head) if not _names_no_one(t)]
        if names and not PLACE_WORD.search(names[0]) \
                and not (place and not out and sep.lower() == "and" and part.split()[0] == names[0]):
            out.append(names[0])                    # (not the Raithu of 'Fathers slain at Sinai and Raithu')
        place = head != part
    return list(dict.fromkeys(out))


def people_named(text: str) -> list[str]:
    """The first names of all the people a commemoration tells of, places left out (but 'Virgin-martyrs
    Libya, Leonis and Eutropa')."""
    return [n for i, n in enumerate(people_in(text)) if not i or not _is_place(n, text)]


def _count(title: str) -> int | None:
    """How many a group's title says they were: 'The Forty-two Martyrs of Amorium' -> 42."""
    t = re.sub(r"\([^()]*\)", " ", fold(title)).replace("-", " ")
    m = re.search(r"(?<![\d,])(\d{1,3}(?:[ ,]\d{3})+|\d{1,6})(?![\d,]*\d|\s*(?:st|nd|rd|th|ad|am)\b)", t)
    if m:
        return int(re.sub(r"\D", "", m.group(1)))
    total = n = 0
    for w in re.findall(r"[a-z]+", t):
        if w in _COUNTS:
            n += _COUNTS[w]
        elif w == "hundred" and n:
            n *= 100
        elif w == "thousand" and n:
            total, n = total + n * 1000, 0
        elif n or total:
            break
    return total + n or None


_NEXT_SAINT = re.compile(r"(?:[,;]| и)\s+(?:и\s+)?(?:(?:пр|с?в|с?щ?|в|прп|но?в|перво)?мч?ч?ц?ц?|прп+|свт+|ап+|прав+|блж+|блгв+|"
                         r"св+|равноап+|исп+|прор+)\.\s")


def of_first(text: str) -> str:
    """What a Russian line says of the first saint it names: 'Прп. Онуфрия Великого (IV), прп. Петра
    Афонского (734)' -> 'Прп. Онуфрия Великого (IV)'."""
    m = _NEXT_SAINT.search(text)
    return text[:m.start()] if m and dates_in(text[:m.start()]) else text


_ALONE = re.compile(r"(?i)\b(great-?\s?martyr|protomartyr|prophet(?:ess)?|apostle(?!s)|forerunner|evangelist)\b")
_MASCULINE = re.compile(r"(?i)\b(?:(?:arch|metro|chor)?bishop|metropolitan|patriarch|pope|abbot|hegumen|(?:hiero|schema)?monk|"
                        r"priest|(?:proto)?presbyter|(?:arch)?deacon|hieromartyr|king|prince|emperor|tsar|duke|soldier|"
                        r"father|brother|son|archimandrite)\b")


def _sex(title: str, kind: str) -> str:
    """Male or Female where a title says so ('' for the many that do not)."""
    if kind != "saint":
        return ""
    if H.gender_guess(title, kind) == "Female":
        return "Female"
    return "Male" if _MASCULINE.search(without_kin(H.expand(title))) else ""


def who(title: str, kind: str = "saint", *, text: str = "", dated: str | None = None, sex: str = "",
        cats: Iterable[str] = (), relics: bool = False, event: bool = False, links: Iterable[str] = ()) -> Who:
    """What a commemoration says: `title` its English name, `text` all it says in English, `dated`
    the words its date stands in (the title's own if None), `relics` when it keeps the finding or
    the moving of the relics, whose date is not the saint's, `event` when it is that or his repose,
    not his own day, `links` the article it links to."""
    dated = title if dated is None else dated
    title, text = H.expand(unaccent(title)).replace(" & ", " and "), H.expand(unaccent(text))
    title = H.the_forerunner(title)
    seventy = bool(_SEVENTY.search(title))
    title = re.sub(r"\s+", " ", _SEVENTY.sub("", title))
    houses = {norm_tok(a or b) for t in (title, text) for a, b in _HOUSE.findall(t)}
    kin = {norm_tok(t) for m in (_RELATIVE.search(title), _RELATIVE.search(text)) if m
           for t in _CAPITAL.findall(m.group()) if fold(t) not in _STOP}
    title = _HOUSE.sub("", title)
    core = without_kin(re.sub(r"\s*\([^()]*\d[^()]*\)", "", title))
    core = H.core_name(core) if not has_cyrillic(core) else core
    toks = core.split()
    while len(toks) > 1 and (fold(toks[0]).strip(",.") in RANKS or toks[0] == "and"):       # 'Empress and Wonderworker Theophano'
        toks.pop(0)
    core = " ".join(toks)
    names = [n for n in people_in(H.without_titles(title)) if not _is_place(n, title)]
    first = names[0] if kind == "group" and names else H.first_name(core)
    firsts = [first] if first and fold(first) not in NOT_NAMES and (names or kind != "group") else []
    parts = first.split("-")
    if firsts and len(parts) == 2 and all(re.fullmatch(r"[A-Z][a-z']{2,}", p) for p in parts):
        firsts = parts + ["".join(parts).capitalize()]                  # Boris-Michael; Kir-Anna, Kyranna
    alts = _other_names(first, _BETWEEN.split(title)[0] if kind == "group" else title) if firsts else []
    head, words = name_parts(title if len(without_kin(title)) == len(title) else core)
    if not firsts and kind == "group":
        words = [w for w in (head, *words) if w and w not in _NO_NAMES]  # Ryazan, whose saints they are
    own = {norm_tok(f) for f in firsts}
    others = {norm_tok(a) for a in alts}
    more = {norm_tok(t) for t in _CAPITAL.findall(_HOUSE.sub("", text)) if fold(t) not in _STOP}
    placed = {norm_tok(t) for t in _CAPITAL.findall(re.sub(r"\b(?:of|in|at|from|near|by)\b[^,;()]*", " ", core))}
    found = dates_in(dated)
    lived, moved = found if kind == "group" else found[-1:], []
    if relics:                                      # 'Translation (1087) of the relics of St Nicholas (343)'
        lived = [d for d in found if d == min(found) and max(found)[0] - d[1] > 10]
        moved = [d for d in found if d not in lived]
    sex = sex if sex in ("Male", "Female") else _sex(title, kind)
    cats = set(cats) or set(H.categories_for(title, "saint"))
    return Who(kind=kind, firsts=firsts + [a for a in alts if a not in firsts],
               words=set(words) - own - others, more=(more | others) - own - set(words), kin=kin,
               surnames={w for w in words if w in placed} - own - others - _COMMON - _WIDE - _GAZETTEER,
               cats=cats, titled=[cats], sexes={sex} if sex else set(),
               numbers=set(_NUMBER.findall(core)) if kind == "saint" else set(),
               names=names if kind == "group" else _names_of_saint(names, title),
               count=(_count(title) or (70 if seventy and not names else None)) if kind == "group" else None,
               houses=houses, company=kind == "saint" and bool(_COMPANY.search(title)),
               dates=lived, relics=moved + dates_in(dated, later=True), event=event or relics,
               alone={re.sub(r"[^a-z]", "", t.lower()) for t in _ALONE.findall(without_kin(title))},
               roles=_roles(title) | ({"seventy"} if seventy else set()),
               loose=kind == "group" and bool(_LOOSE.search(title)), led=kind != "group" or _led(title),
               listed=kind == "group" and ":" in title and not people_in(H.without_titles(title.split(":")[0])),
               links={x for x in links if x})


def _other_names(first: str, title: str) -> list[str]:
    """Other names of a saint in brackets: 'Zenaida (Zenais)', 'Cloud (Clodoald)', 'Cainnech of Aghaboe
    (Canice, Kenneth, Kenny)'; not the surname in 'Alexander (Shchukin)', nor the place in 'of
    Euboea (Evia)'."""
    out = []
    for before, inner in re.findall(r"([^()]*)\(([^()]*)\)", title):
        found = [re.sub(r"\s+(?:of|the|in)\b.*$", "", x.strip()) for x in inner.split(",")]
        found = [x for x in found if re.fullmatch(r"[A-Z][a-z']{2,}", x) and not _SURNAME.search(x)]
        place = re.search(r"\b(?:of|in|at|near|from)\s+(?!the (?:Twelve|Seventy))(?:the\s+)?[\w-]+(?:\s+[A-Z][\w-]+)*\s*$", before) \
            and not re.search(r"\bof\b", inner)
        if any(name_level(first, x) for x in found):
            out += found
        elif not place:
            out += found[:1]
    return out


_LOOSE = re.compile(r"(?i)\b(?:companions?|and \d+(?! others)|(?:those|others?|them) with (?:him|her|them)|with (?:him|her|them)|and (?:the )?others|"
                    r"(?:his|her|their) (?:[\w-]+ ){0,2}(?:disciples|sons|daughters|children|sisters|brothers|nuns|monks))\b")


_COMPANY = re.compile(r"(?i)\b(?:and|with) (?:his|her|their|the|those|others|companions)\b")
def _names_of_saint(names: list[str], title: str) -> list[str]:
    """The people a saint's line names, if several: not the Mozhaisk of 'Therapont, Abbot of Belozersk
    and Mozhaisk'."""
    if len(names) < 2:
        return []
    placed = {w for words in _AT.findall(title) for w in re.findall(r"[\w'-]+", words)}
    named = [n for i, n in enumerate(names) if not i or _sex_known(n) or n not in placed]
    return named if len(named) > 1 else []


_AT = re.compile(r"\b(?:of|in|at|near|from) ([\w' -]*)")
_OF_PLACE = re.compile(r"(?i)\b(?:saints|fathers|mothers|martyrs|confessors|elders|monks|nuns|hierarchs|youths|children)"
                       r"(?: and [\w-]+)? of (?:the )?([\w'-]+)")


_MEN_TOO = {"Vladimir", "Milan", "Roman"}           # places, and names of men


def _is_place(name: str, title: str) -> bool:
    """Is a name in a group's title that of their place: 'the Saints of Ryazan', 'the Kiev Cave Fathers'?"""
    if name in _MEN_TOO:                            # 'Hieromartyr Vladimir Dzhurinsky', not 'Bishop of Vladimir'
        return not re.search(rf"\b{name}\b", re.sub(rf"\b(?:of|in|at|near|from) (?:[\w'-]+ and )?{name}\b", " ", title))
    return norm_tok(name) in _WIDE or (norm_tok(name) in _GAZETTEER and not _sex_known(name)) \
        or name in _OF_PLACE.findall(title)


def _led(title: str) -> bool:
    """Does a group's name name only one of them: 'Martyr Agathonicus and his companions'?"""
    m = _LOOSE.search(title)
    head = re.sub(r"(?i)[\s,]*(?:\b(?:and|with)\b[\s,]*)*$", "", title[:m.start()]) if m else ""
    head = re.sub(r"\bMartyrs\b", "Martyr", head)
    return bool(head) and H.classify_kind(head) == "saint"


def _roles(title: str) -> set[str]:
    words = {fold(w) for w in re.findall(r"[A-Za-z]+", without_kin(H.expand(title)))}
    return {_ROLES[w] for w in words if w in _ROLES} | ({"man of god"} if {"man", "god"} <= words else set())


def lived_before(a: Who, year: int) -> bool:
    """Do all the dates it has, but those of its relics, come before a year?"""
    return bool(a.dates) and max(end for _start, end in a.dates) < year


def years_apart(a: Who, b: Who) -> int | None:
    """How many years apart their dates are at the least (0: they agree); None when they cannot be
    compared. The year the relics were found speaks only when both give it."""
    def gap(xs, ys) -> int | None:
        return min((max(0, y[0] - x[1], x[0] - y[1]) for x in xs for y in ys), default=None)
    own = gap(a.dates, b.dates)
    if own == 0 or (own is not None and not (a.relics or b.relics)):
        return own
    event = gap(a.relics, b.relics + b.dates)
    other = gap(a.dates, b.relics)
    if 0 in (event, other):
        return 0
    return own


def _shared(a: Iterable[str], b: Iterable[str]) -> set[str]:
    b = list(b)
    return {x for x in a if any(tok_eq(x, y) for y in b)}


def in_common(a: Who, b: Who) -> tuple[int, int]:
    """How many telling words (surnames, places, rare epithets, a relative) and how many of the wide
    places (Rome, Constantinople) both are told by."""
    own = {norm_tok(f) for f in (*a.firsts, *b.firsts, *a.names, *b.names)}
    both = {t for t in _shared(a.words, b.words | b.more) | _shared(a.more, b.words)
            if t not in _COMMON and not any(t.startswith(f) or f.startswith(t) for f in own)}
    wide = {t for t in both if t in _WIDE}
    houses = _shared(a.houses, b.houses | b.words | b.more) or _shared(b.houses, a.words | a.more)
    kin = {t for t in a.kin & b.kin if t not in _COMMON and t not in _WIDE and t not in _GAZETTEER}   # 'mother of Samuel'
    return len(both - wide) + len(houses - both) + bool(kin - both), len(wide)


def _differ(a: Who, b: Who) -> bool:
    """Is each told by words of its own (a surname, a place) and neither by one of the other's?"""
    mine, theirs = a.words - _COMMON, b.words - _COMMON
    if not mine or not theirs or any(in_common(a, b)) or _shared(a.words, b.words | b.more) \
            or a.alone & b.alone & {"apostle", "prophet"} or _names_shared(a, b) > 1 or _two_names(a, b):
        return False
    # 'Meletios the Commander and his companions': the other line may name them
    return not (a.loose and len(mine) <= 2 or b.loose and len(theirs) <= 2)


def _names_shared(a: Who, b: Who) -> int:
    """How many of the people they tell of both name, whatever other spellings each knows: names that
    are only much alike count beside one that is the same, or when there are three of them."""
    if not a.names or not b.names:
        return 0
    same, alike = (min(sum(any(name_level(x, y) >= least for y in v.names) for x in w.names)
                       for w, v in ((a, b), (b, a))) for least in (2, 1))
    return alike if same or alike > 2 else 0


def _same_company(a: Who, b: Who) -> bool:
    """Do two groups name mostly the same people?"""
    return _names_shared(a, b) >= max(2, 0.6 * min(len(a.names), len(b.names)))


def _others_differ(a: Who, b: Who) -> bool:
    """Do two groups led by one name each name others, none of them the same ('Abdas and Benjamin',
    'Abda and Abdjesus')?"""
    return len(a.names) > 1 and len(b.names) > 1 and _names_shared(a, b) < 2 \
        and not (_same_year(a, b) and in_common(a, b)[0])


def _two_names(a: Who, b: Who) -> bool:
    """Do both give the same two names of one saint: 'Boris-Michael' and 'Boris (Michael)'?"""
    both = [x for x in a.firsts if any(name_level(x, y) >= 2 for y in b.firsts)]
    if both:                                        # 'Peter Yaropolk' and 'Yaropolk (Peter)'
        both += [x for w, v in ((a, b), (b, a)) for x in w.firsts if norm_tok(x) in v.words]
    return any(not name_level(x, y) for x in both for y in both)


def _lead(a: Who, b: Who) -> int:
    """How alike the names they go by are (as name_level)."""
    level = max((name_level(x, y) for x in a.firsts for y in b.firsts), default=0)
    if level < 3 and "saint" in (a.kind, b.kind) and (_named_apart(a, b) or _named_apart(b, a)):
        return 0
    return level


def _level(a: Who, b: Who) -> int:
    """How alike the names of two commemorations are (as name_level): the first names they go by, or
    two more that both give; groups without names are alike when they were as many."""
    level = _lead(a, b)
    if level < 2 and _names_shared(a, b) > 1:
        return 2
    nameless = [w.kind == "group" and (w.listed or not w.firsts) for w in (a, b)]
    if level or a.kind != "group" or b.kind != "group" or not any(nameless):
        return level
    if a.count and b.count:
        return 3 if a.count == b.count else 0
    if a.cats and b.cats and not a.cats & b.cats:
        return 0                                    # the hierarchs of Serbia are not its new martyrs
    return 2 if all(nameless) and any(in_common(a, b)) else 0


def _named_apart(a: Who, b: Who) -> bool:
    """Does `b` name the saint `a` as someone else ('Dositheus, attendant to Abba Dorotheus')?"""
    return any(norm_tok(f) in b.kin for f in a.firsts)


def _titles_clash(a: Who, b: Who) -> bool:
    """A martyr is not the monk of the same name: whichever calendar's titles are compared (unless the
    place and the year say so, or one calendar has 'the Confessor' for a martyr of that place and time)."""
    if not (a.titled and b.titled) or not all(cat_conflict(x, y) for x in a.titled for y in b.titled):
        return False
    same = _same_year(a, b) or ("Confessor" in a.cats | b.cats and years_apart(a, b) == 0)
    return not (same and in_common(a, b)[0])


def same_kind(a: Who, b: Who, *, day: bool = True) -> bool:
    """Two saints, two groups, or a saint and the group told by his name alone ('Martyr Agathonicus',
    'Martyr Agathonicus and his companions') or by the same names ('Emperor Constantine (337), and
    Empress Helena (327)', 'Constantine and Helen'); on one `day` of the year also the group that he
    leads, when more than his name agrees."""
    if a.kind == b.kind or {a.kind, b.kind} != {"saint", "group"}:
        return a.kind == b.kind
    if (a.led and b.led) or _names_shared(a, b) >= 2:
        return True
    if not day or _lead(a, b) < 2:
        return False
    apart = years_apart(a, b)
    if (a if a.kind == "saint" else b).company or (a.alone & b.alone) - {"apostle", "evangelist"}:
        return apart is None or apart <= 100        # 'Eleutherius and his mother', 'Eleutherius, and Evanthia'
    group = a if a.kind == "group" else b           # (not 'Synaxis of the First Martyrs of America: ...')
    return "synaxis" not in group.roles and in_common(a, b)[0] > 0 and (apart == 0 or _same_year(a, b))


def _numbers_differ(a: Who, b: Who) -> bool:
    """Callistus I is not Callistus II (unless both died in the same year in the same place: the
    calendars number some patriarchs differently)."""
    if not (a.numbers and b.numbers) or a.numbers & b.numbers:
        return False
    return not (_same_year(a, b) and any(in_common(a, b)))


def _same_year(a: Who, b: Who) -> bool:
    """Do both give the same year, or years next to each other (not just the same century)?"""
    def years(w: Who) -> list[tuple[int, int]]:
        return [(lo, hi) for lo, hi in w.dates + w.relics if hi - lo <= 25]
    return years_apart(a, b) in (0, 1, 2) and any(lo - hi2 <= 2 and lo2 - hi <= 2
                                                  for lo, hi in years(a) for lo2, hi2 in years(b))


def same_late_year(a: Who, b: Who) -> bool:
    """Do both give the same year, after the first thousand? (Older years are often a guess.)"""
    return _same_year(a, b) and all(any(lo > 1000 for lo, _ in w.dates + w.relics) for w in (a, b))


def fit(a: Who, b: Who, *, only: bool = False) -> float | None:
    """How well a commemoration fits an entry the calendar keeps on the same day: None when they
    are two people, else the higher the surer (from SURE on, more than the bare name agrees). With
    `only`, when they are the only two of the name that day, one may be told by a place or a surname
    and the other by another ('of Chalcedon', 'of the Euphrates')."""
    if not same_kind(a, b, day=only):
        return None
    level = _level(a, b)
    if not level and a.kind == b.kind == "group" and any(in_common(a, b)) \
            and (not a.firsts or a.listed) and (not b.firsts or b.listed):
        level = 1                                   # '1,015 Martyrs in Pisidia', '15,000 Martyrs of Pisidia'
    if not level or _numbers_differ(a, b):
        return None
    if level < 3 and a.sexes and b.sexes and not a.sexes & b.sexes:
        return None                                 # Anysius is not Anysia
    telling, wide = in_common(a, b)
    if a.kind == b.kind == "group" and not telling and a.firsts and b.firsts and _new_era(a) and _new_era(b) \
            and not _same_company(a, b):
        return None                                 # two lists of new martyrs share first names, not surnames
    telling += bool(a.numbers & b.numbers) + _two_names(a, b) + max(0, _names_shared(a, b) - 1)
    apart, same_year = years_apart(a, b), _same_year(a, b)
    if _titles_clash(a, b):
        return None
    if _pages_differ(a, b):
        return None
    new = _modern(a) and _modern(b)
    differ = _differ(a, b)
    if (differ and not (same_year or only)) or (new and _surnames_differ(a, b)):
        return None                                 # (two new martyrs of one name and year: two surnames)
    if new and apart is not None and apart > (10 if telling else 3):
        return None
    if apart is not None and apart > 150 and not telling:
        return None
    if apart is None and not telling and not wide and (_modern(a) != _modern(b) or _new_era(a) != _new_era(b)):
        return None                                 # a new martyr's line has his surname, or his year
    score = {3: 4.0, 2: 3.0, 1: 1.5}[level] + min(4, 2 * telling) + min(1, wide)
    if differ and not same_year:
        score -= 1.5
    company = a.firsts and b.firsts and _lead(a, b) < 2 <= level
    if company:
        score -= 1.5                                # they share names, but not the first
    if a.kind == b.kind == "group" and "synaxis" in a.roles | b.roles:      # all the saints of a place
        score += (5 if a.count and a.count == b.count else 1) if "synaxis" in a.roles & b.roles else -1
    if same_year:
        score += 2.5
    elif apart is not None:
        score += 1 if apart <= 30 else 0 if apart <= 150 else -2
    if a.alone & b.alone:
        score += 1.5                                # Prophet Joel is Prophet Joel
    elif a.alone or b.alone:
        score -= 2                                  # Philip of Irap is not the Apostle Philip
    score += min(1, 0.5 * len(a.roles & b.roles))
    if a.cats & b.cats:
        score += 0.5
    if a.words == b.words:
        score += 0.5 if a.firsts or b.firsts else 3     # 'the Holy, Glorious and All-Praised Twelve Apostles'
    if a.links & b.links:
        score += 3
    if company:
        score = min(score, SURE)                    # (the line that names the first one goes before)
    return score if score >= 3 else None


SURE = 5.5


def _exact(w: Who) -> bool:
    """Is one of its dates a year, or a few?"""
    return any(hi - lo <= 25 for lo, hi in w.dates + w.relics)


def _modern(w: Who) -> bool:
    """A new martyr or confessor: hundreds died in the same few years."""
    return any(1900 <= lo <= 1955 for lo, _ in w.dates) and bool(w.cats & (_MARTYRISH | {"Confessor"}))


def _new_era(w: Who) -> bool:
    return any(lo >= 1900 for lo, _ in w.dates)


def _surnames_differ(a: Who, b: Who) -> bool:
    """Has each a surname (or a see of its own) that the other lacks?"""
    return bool(a.surnames and b.surnames) and not _shared(a.surnames, b.words | b.more) \
        and not _shared(b.surnames, a.words | a.more)


def _pages_differ(a: Who, b: Who) -> bool:
    """Has Azbuka Very a page for each?"""
    return a.kind == b.kind == "saint" and bool(a.pages and b.pages) and not a.pages & b.pages


def _found_before(a: Who, b: Who) -> bool:
    """Were the relics of one found, or was he glorified or did he repose, before the other lived?"""
    return a.event and bool(a.relics and b.dates and not a.dates) \
        and max(hi for _lo, hi in a.relics) + 10 < min(lo for lo, _hi in b.dates)


def bishop_and_martyr(a: Who, b: Who, *, martyred: bool = False) -> bool:
    """Is one told of as a bishop (even one `martyred`), the other as a martyr who was none?"""
    return any("Hierarch" in x.cats and (martyred or not x.cats & _MARTYRISH) and y.cats & _MARTYRISH
               and not y.cats & {"Hierarch", "Hieromartyr"} for x, y in ((a, b), (b, a)))


def clash(a: Who, b: Who, *, day: bool = True) -> bool:
    """Does something the calendars say of two saints of a like name make them two people? (`day`: they
    are kept on one day.)"""
    level = _level(a, b)
    if not same_kind(a, b, day=day) or not level or (level < 3 and a.sexes and b.sexes and not a.sexes & b.sexes):
        return True
    apart = years_apart(a, b)
    if _numbers_differ(a, b) or _pages_differ(a, b) or _found_before(a, b) or _found_before(b, a):
        return True
    if not day and apart is not None and apart > 100 and bishop_and_martyr(a, b, martyred=True):
        return True                                 # Eleutherius of Byzantium, its bishop, and the chamberlain
    telling, _wide = in_common(a, b)
    if _modern(a) and _modern(b) and (_surnames_differ(a, b) or (apart is not None and apart > (10 if telling else 3))):
        return True                                 # two new martyrs
    if (a.numbers | b.numbers) - {"I"} and not (a.numbers and b.numbers) and (apart is None or apart > 50) \
            and not telling:
        return True                                 # Constantine III is not every Constantine
    if _titles_clash(a, b):
        return True
    return apart is not None and apart > (150 if day else 60) and not telling


def other_times(a: Who, b: Who) -> bool:
    """Do the dates given on two days of the year make them two saints of one name: more than 150
    years apart, or two years more than 50 apart (10, if only one is the second of the name; 5, for
    new martyrs: Nicholas Vinogradov of 1931, and the one of 1948)?"""
    apart = years_apart(a, b)
    if apart is None:
        return False
    lone = bool((a.numbers ^ b.numbers) - {"I"}) and not a.numbers & b.numbers
    return apart > 150 or (_exact(a) and _exact(b)
                           and apart > (10 if lone else 5 if _modern(a) and _modern(b) else 50))


def told_alike(a: Who, b: Who) -> bool:
    """Is a saint of the same name and own day elsewhere in the year surely the same: by a surname, a
    place few share or a rare epithet, by the year he died, or by a title only one has?"""
    if clash(a, b, day=False) or other_times(a, b) or _others_differ(a, b) or bishop_and_martyr(a, b):
        return False
    telling, _wide = in_common(a, b)
    if a.kind == "group" and b.kind == "group":
        return telling >= 2 and bool(_places(a) & _places(b)) or bool(telling) and _same_company(a, b) \
            and (same_late_year(a, b) or (a.words == b.words and _same_year(a, b)))
    if telling or _modern(a) or _modern(b):
        return bool(telling)                        # (hundreds of new martyrs died in one year)
    return (_same_year(a, b) and not _differ(a, b)) or bool(
        a.alone & b.alone and a.words == b.words and not {"seventy"} & (a.roles ^ b.roles))


def one_saint(a: Who, b: Who, *, near: bool = False, bare: bool = False) -> bool:
    """Is a name kept on two days of the year one saint? The same words are not enough when many
    share them ('John the Hermit', 'Theophanes the Confessor', 'Marinos the Martyr'): a place, a
    surname, a rare epithet, a title only one has, or the same year must say so, or the days are
    `near` each other, or one of them keeps the relics or the repose of a saint kept elsewhere
    (but not of a `bare` name)."""
    if clash(a, b, day=False) or (not near and (other_times(a, b) or _others_differ(a, b) or bishop_and_martyr(a, b))):
        return False
    telling, wide = in_common(a, b)
    if _modern(a) and _modern(b) and not telling:
        return near and _same_year(a, b) and not _differ(a, b)
    if near or (not bare and (a.event or b.event)):
        return True
    if a.kind == "group":                           # Cosmas and Damian of Rome, and of Asia Minor
        return bool(_places(a) & _places(b))
    if bool(a.cats & _MARTYRISH) != bool(b.cats & _MARTYRISH):
        wide = 0                                    # 'Monastic Martyr Andrew of Crete', 'St Andrew of Crete'
    return bool(telling or wide or a.alone & b.alone) or (years_apart(a, b) == 0 and _exact(a) and _exact(b))


def exact_years(w: Who) -> set[int]:
    """The years it says someone died in ('1937', not '1937-1938' or '4th century')."""
    return {start for start, end in w.dates if start == end}


def name_keys(name: str) -> tuple[str, str]:
    """What two spellings of one first name have in common (one of these, when name_level is 3)."""
    _name, alias, heard, _sex_of = _spelled(name)
    return f"={alias}", f"~{heard}"


def _office(w: Who) -> str:
    """Bishop, priest or deacon, when it says so."""
    return "bishop" if "Hierarch" in w.cats else next((x for x in ("presbyter", "deacon") if x in w.roles), "")


RARE = 3                # a word that no more entries than this have in their names tells who is meant


def one_namesake(a: Who, b: Who, heard: Mapping[str, int]) -> bool:
    """Are two saints of one first name, kept on days whose titles have little else in common, surely one?
    They are when both died in the same year and share a surname, a place or a rare epithet ('Jacob of
    Evia'; 'Elder Iakovos (Tsalikis), of the Monastery of Venerable David, in Euboea'), or when both names
    have a word that hardly any other has and nothing else sets them apart. `heard`: how many entries have
    a word. Not a bishop and a priest, or a priest and a deacon ('John Smirnov, Deacon')."""
    if not told_alike(a, b) or not in_common(a, b)[0] or _lead(a, b) < 3 or (
            _office(a) != _office(b) and _office(a) and _office(b)):
        return False
    both = [(x, y) for x in a.words | a.more for y in b.words | b.more
            if (x in a.words or y in b.words) and x[0] == y[0] and tok_eq(x, y) and not {x, y} & (_COMMON | _WIDE)
            and SequenceMatcher(None, x, y).ratio() >= 0.7]                 # (Nikonov is not Nikolsky)
    if any(year >= 1000 for year in exact_years(a) & exact_years(b)):       # (old martyrs often have a reign's)
        return bool(both)
    apart, places, others = years_apart(a, b), _places(a), _places(b)
    known, known2 = a.roles - {"new"}, b.roles - {"new"}
    if (apart is not None and apart > 3) or (places and others and not _shared(places, others)) \
            or _numbers_differ(a, b) or _surnames_differ(a, b) or (known ^ known2) & {"younger", "elder"} \
            or (known and known2 and not known & known2):       # Paul the Physician, Paul the Fool, both of Corinth
        return False
    return any(x in a.words and y in b.words and min(heard.get(x, 0), heard.get(y, 0)) <= RARE for x, y in both)


def _places(w: Who) -> set[str]:
    return {t for t in w.words if t in _WIDE or t in _GAZETTEER}


_GAZETTEER = {norm_tok(p) for p in H._GAZ if " " not in p}


def same_article(a: Who, b: Who) -> bool:
    """Two commemorations link to one Wikipedia article: are they one saint? They are, unless their
    dates, titles or places say that the article is only of a namesake, or of several."""
    if clash(a, b, day=False) or (a.kind == b.kind == "group" and (other_times(a, b) or (
            len(a.names) > 1 and len(b.names) > 1 and not _same_company(a, b)))):       # ('the Seventy': many groups)
        return False
    telling, wide = in_common(a, b)
    if telling or wide or a.event or b.event:
        return True
    names = {norm_tok(n) for n in (*a.names, *b.names)}
    mine, theirs = (w.words - _COMMON - names for w in (a, b))
    return not (mine and theirs) or (a.kind == "saint" and years_apart(a, b) == 0)


T = TypeVar("T", bound=Hashable)


def assign(lines: dict[T, Who], entries: dict[int, Who],
           sure: dict[T, int] | None = None) -> tuple[dict[T, int], list[tuple[int, int]]]:
    """One church day: which entry each commemoration of a calendar names. The surest pairs come
    first and no two lines get the same entry, since a calendar lists a saint once (unless both plainly
    say the same). `sure` holds the lines whose entry is known already.

    Also the pairs of entries that one line names both, when no other line names the second better:
    'Xenia (Eusebia) of Rome' is orthocal's Xenia of Rome and Azbuka's Xenia (Eusebia) of Mylasa. A
    line of which only the name agrees, with two entries that cannot be one saint, gets neither."""
    out: dict[T, int] = dict(sure or {})
    known = set(out)
    held: dict[int, list[T]] = {}
    for k, sid in out.items():
        held.setdefault(sid, []).append(k)
    scores = {k: {sid: f for sid, w in entries.items() if (f := fit(line, w)) is not None}
              for k, line in lines.items()}
    bridges = [(sid, x) for k, sid in out.items() for x in _also(k, sid, scores, entries, held)]
    todo = {k: by for k, by in scores.items() if k not in out}
    order = {k: i for i, k in enumerate(lines)}
    while True:
        best = None
        for k, by in todo.items():
            free = sorted((-f, sid) for sid, f in by.items() if sid not in held)
            if not free or (len(free) > 1 and free[0][0] == free[1][0] and -free[0][0] < SURE
                            and clash(entries[free[0][1]], entries[free[1][1]])):
                continue
            cand = (-free[0][0], -order[k], k, free[0][1])
            if best is None or cand[:2] > best[:2]:
                best = cand
        if best is None:
            break
        _f, _o, k, sid = best
        out[k] = sid
        held[sid] = [k]
        del todo[k]
        for other in _also(k, sid, scores, entries, held):
            bridges.append((sid, other))
            held[other] = [k]
    for k, by in todo.items():                      # the same saint twice on a page
        for sid in sorted(by, key=by.get, reverse=True):
            if any(twice(lines[k], lines[k2]) for k2 in held.get(sid, ()) if k2 in lines):
                out[k] = sid
                held[sid].append(k)
                break
    return {k: sid for k, sid in out.items() if k not in known}, bridges


def _also(k: T, sid: int, scores: dict[T, dict[int, float]], entries: dict[int, Who],
          held: dict[int, list[T]]) -> list[int]:
    """The other entries of the day that a line names as well as its own (`sid`), better than any
    other line of its calendar does."""
    by = scores.get(k, {})
    return [other for other, f in by.items()
            if other not in held and f >= 4 and sid in entries and not clash(entries[sid], entries[other])
            and (not entries[sid].firsts or not entries[other].firsts or _lead(entries[sid], entries[other]))
            and all(scores[k2].get(other, 0) < f for k2 in scores if k2 != k)]


def alone_of_name(a: int, b: int, entries: dict[int, Who]) -> bool:
    """Are two entries of a day the only ones of their name, however it is spelled, or at least the
    only ones that can be the same saint?"""
    x, y = entries[a], entries[b]
    apart = _differ(x, y)
    return not any(_level(w, z) and (apart or fit(w, z, only=True) is not None)
                   for sid, w in entries.items() if sid not in (a, b) for z in (x, y))


def plainly(a: Who, b: Who) -> bool:
    """Do two entries agree in more than a name and a century, or than the companions of the first?"""
    same = _names_shared(a, b)
    return (not a.firsts or not b.firsts or _lead(a, b) >= 2 or same == len(a.names) == len(b.names) > 1) \
        and (in_common(a, b)[0] > 0 or a.words == b.words or _same_year(a, b))


def other_company(a: Who, b: Who) -> bool:
    """Are two groups of different people, though the first has the same name?"""
    return a.kind == b.kind == "group" and _others_differ(a, b)


def names_no_one(title: str) -> bool:
    """Does a title only say what its people were ('New Hieromartyrs')?"""
    return all(_names_no_one(w) for w in re.findall(r"[A-Za-z]{3,}", title))


_ARCHANGELS = {norm_tok(n) for n in "Michael Gabriel Raphael Uriel Selaphiel Jegudiel Barachiel Jeremiel".split()}
_ANGELIC = {norm_tok(w) for w in """synaxis commemoration miracle appearance feast holy great archangel archangels angel
    angels bodiless powers power heaven heavenly host hosts chief captains commander taxiarch taxiarchs other others
    all and the""".split()}


def same_angels(a: str, b: str) -> bool:
    """Do two titles name one day of the angels: of the same archangel, and at the same place if they
    name one ('Miracle of Archangel Michael at Colossae', 'Synaxis of the Archangel Michael at Symi')?"""
    def read(title: str) -> tuple[set[str], set[str]]:
        words = {norm_tok(w) for w in re.findall(r"[A-Za-z][a-z]{2,}", unaccent(H.expand(title)))}
        return words & _ARCHANGELS, words - _ARCHANGELS - _ANGELIC
    (names, rest), (names2, rest2) = read(a), read(b)
    return bool(names & names2) and (bool(_shared(rest, rest2)) or not (rest or rest2))


def among_others(group: Who, saint: Who) -> bool:
    """Does a group's line name a saint only among others, of whom the saint's entry says nothing?"""
    return group.kind == "group" and saint.kind == "saint" and bool(group.firsts) and not _lead(group, saint) \
        and _names_shared(group, saint) < 2


def twice(a: Who, b: Who) -> bool:
    """Do two lines of one calendar's day plainly name the same saint (his repose, say, and his
    relics)?"""
    telling, wide = in_common(a, b)
    if not (telling or wide) or _level(a, b) < 2:
        return False
    if (a.numbers and b.numbers and a.numbers != b.numbers) or _titles_clash(a, b):
        return False
    left = (a.words - _shared(a.words, b.words | b.more), b.words - _shared(b.words, a.words | a.more))
    if all({t for t in x if t not in _COMMON and t not in _WIDE} for x in left):
        return False                                # each has a place or surname the other lacks
    return (years_apart(a, b) or 0) <= 1
