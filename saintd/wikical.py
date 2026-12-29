"""Parser for Wikipedia's "<Month> <day> (Eastern Orthodox liturgics)" pages.

Each of the 366 pages lists that day's commemorations from the Great
Synaxaristes, the Russian calendar and the Latin saints of the undivided
Church, usually linking each saint to their own Wikipedia article."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field

from . import heuristics as H
from .match import people_in, without_kin
from .text import fold

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]


def page_title(month: int, day: int) -> str:
    return f"{MONTHS[month - 1]} {day} (Eastern Orthodox liturgics)"


def parse_title(title: str) -> tuple[int, int] | None:
    m = re.match(r"^(\w+) (\d{1,2}) \(Eastern Orthodox liturgics\)$", title or "")
    if not m or m.group(1) not in MONTHS:
        return None
    return MONTHS.index(m.group(1)) + 1, int(m.group(2))


@dataclass
class Entry:
    section: str            # saints | western | post | newmartyr | other
    head: str               # the name part, e.g. "Saint Florentius of Orange"
    year: str               # "(c. 526)" style parenthetical with the date, or ""
    text: str               # the whole line in plain text
    notes: list[str] = field(default_factory=list)
    link: str = ""          # Wikipedia article about this saint, if linked
    major: bool = False     # printed in bold on the page
    foreign: tuple[str, str] | None = None   # (language, title) of a non-English article
    members: list[str] = field(default_factory=list)    # the indented list under it: who was with them

    @property
    def title(self) -> str:
        """Name plus date, the form the rest of the app's heuristics expect."""
        return f"{self.head} ({self.year})" if self.year else self.head


# ---------------------------------------------------------------- sections

_STOP_SECTIONS = re.compile(r"icon gallery|gallery|notes|references|sources|see also|external links|"
                            r"further reading|bibliography|footnotes|^links$", re.I)


def section_kind(heading: str) -> str | None:
    h = fold(heading).strip(" =")
    if _STOP_SECTIONS.search(h):
        return None
    if "new mart" in h or "confessor" in h:
        return "newmartyr"
    if "western" in h or "pre-schism" in h or "latin" in h:
        return "western"
    if "post-schism" in h or "post schism" in h:
        return "post"
    if "other" in h or "commemoration" in h or "feast" in h or h.startswith("icon"):
        return "other"
    return "saints"


# ---------------------------------------------------------------- wikitext

def _balanced(s: str, start: int, open_: str = "{{", close: str = "}}") -> int:
    """Index just past the construct opening at `start` (nesting aware), or -1."""
    depth, i = 0, start
    while i < len(s):
        if s.startswith(open_, i):
            depth += 1
            i += len(open_)
        elif s.startswith(close, i):
            depth -= 1
            i += len(close)
            if depth == 0:
                return i
        else:
            i += 1
    return -1


def _top_level_split(s: str, sep: str) -> list[str]:
    """Split on `sep` outside of {{...}} and [[...]]."""
    out, depth, cur, i = [], 0, [], 0
    while i < len(s):
        two = s[i:i + 2]
        if two in ("{{", "[["):
            depth += 1
            cur.append(two)
            i += 2
            continue
        if two in ("}}", "]]"):
            depth = max(0, depth - 1)
            cur.append(two)
            i += 2
            continue
        if depth == 0 and s.startswith(sep, i):
            out.append("".join(cur))
            cur = []
            i += len(sep)
            continue
        cur.append(s[i])
        i += 1
    out.append("".join(cur))
    return out


_REF_PAIR = re.compile(r"<ref\b[^>/]*>.*?</ref\s*>", re.S | re.I)
_REF_SELF = re.compile(r"<ref\b[^>]*/>", re.I)


_NOTE_START = re.compile(r"\{\{\s*(?:#tag:ref|efn)\s*\|", re.I)


def _note_body(template: str) -> str:
    """The text of a {{#tag:ref|...}} or {{efn|...}} footnote."""
    inner = template[2:-2]
    parts = _top_level_split(inner, "|")[1:]
    keep = [p for p in parts if not re.match(r"\s*(group|name)\s*=", p)]
    return "|".join(keep)


def extract_notes(line: str) -> tuple[str, list[str]]:
    """Remove footnotes ({{#tag:ref|...}}, {{efn|...}}) returning them as text."""
    notes = []
    while True:
        m = _NOTE_START.search(line)
        if not m:
            break
        i = m.start()
        j = _balanced(line, i)
        if j < 0:
            line = line[:i]
            break
        notes.append(_note_body(line[i:j]))
        line = line[:i] + line[j:]
    return line, notes


def _params(inner: str) -> tuple[str, list[str], dict[str, str]]:
    parts = _top_level_split(inner, "|")
    name = parts[0].strip().lower()
    pos, named = [], {}
    for p in parts[1:]:
        m = re.match(r"\s*([\w-]+)\s*=(.*)$", p, re.S)
        if m and not re.match(r"^\s*\d", p):
            named[m.group(1).strip().lower()] = m.group(2).strip()
        else:
            pos.append(p.strip())
    return name, pos, named


def _expand(name: str, pos: list[str], named: dict[str, str]) -> str:
    if name in ("ill", "interlanguage link", "interlanguage link multi", "ill2"):
        return named.get("lt") or (pos[0] if pos else "")
    if name in ("circa", "c.", "ca"):
        return "c. " + (pos[0] if pos else "")
    if name in ("nobr", "nowrap", "midsize", "small", "nobreak", "ndash"):
        return pos[0] if pos else ("\u2013" if name == "ndash" else "")
    if name in ("nbsp",):
        return " "
    if name == "!":
        return "|"
    return ""


def strip_templates(s: str) -> str:
    """Expand the few templates that carry visible text; drop the rest."""
    out, pos = [], 0
    while True:
        i = s.find("{{", pos)
        if i < 0:
            out.append(s[pos:])
            break
        j = _balanced(s, i)
        out.append(s[pos:i])
        if j < 0:
            break
        name, args, named = _params(s[i + 2:j - 2])
        args = [strip_templates(a) for a in args]
        named = {k: strip_templates(v) for k, v in named.items()}
        out.append(_expand(name, args, named))
        pos = j
    return "".join(out)


def foreign_links(s: str) -> list[tuple[str, str, str]]:
    """(english name, language, foreign title) from {{ill|...}} links."""
    out = []
    for m in re.finditer(r"\{\{\s*(?:ill|interlanguage link)\s*\|", s, re.I):
        j = _balanced(s, m.start())
        if j < 0:
            continue
        _, pos, named = _params(s[m.start() + 2:j - 2])
        if len(pos) >= 2:
            lang = pos[1].strip().lower()
            title = pos[2].strip() if len(pos) >= 3 else pos[0].strip()
            if re.fullmatch(r"[a-z]{2,3}", lang):
                out.append((plain(named.get("lt") or pos[0]), lang, title))
    return out


_LINK = re.compile(r"\[\[([^\[\]|]+)(?:\|([^\[\]]*))?\]\]")
_EXT = re.compile(r"\[(?:https?:)?//[^\s\]]+(?:\s+([^\]]*))?\]")


def links_in(s: str) -> list[tuple[str, str]]:
    """(target, label) of each internal link, in order."""
    out = []
    for m in _LINK.finditer(s):
        target = m.group(1).strip()
        if re.match(r"(?i)(file|image|category|media):", target):
            continue
        label = (m.group(2) if m.group(2) is not None else target).strip()
        out.append((target.split("#")[0].strip(), plain(label)))
    return out


def plain(s: str) -> str:
    """Wikitext fragment -> plain text."""
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = _REF_PAIR.sub("", s)
    s = _REF_SELF.sub("", s)
    s = re.sub(r"<small>.*?</small>", "", s, flags=re.S | re.I)
    s = strip_templates(s)
    s = re.sub(r"\[\[(?:File|Image|Category|Media):[^\]]*\]\]", "", s, flags=re.I)
    s = _LINK.sub(lambda m: m.group(2) if m.group(2) is not None else m.group(1), s)
    s = _EXT.sub(lambda m: m.group(1) or "", s)
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"</?[a-z][^>]*>", "", s, flags=re.I)
    s = s.replace("'''", "").replace("''", "")
    s = html.unescape(s).replace(" ", " ")
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s+([,.;:)])", r"\1", s)
    s = re.sub(r"\(\s+", "(", s)
    return s.strip(" *")


# ---------------------------------------------------------------- the name

_GENERIC_LINK = re.compile(
    r"(?i)^(saints?|martyrs?|martyrdom|hieromartyrs?|great ?martyrs?|new ?martyrs?.*|neomartyrs?|venerable|"
    r"righteous|blessed|prophets?|prophetess|apostles?|evangelists?|confessors?|wonder-?workers?|"
    r"fool[- ]for[- ]christ|holy fool|unmercenar.*|holy unmercenaries|anargyr.*|equal[- ]to[- ](the[- ])?apostles|"
    r"hierarchs?|bishops?|archbishops?|metropolitans?|patriarchs?|pope|catholicos|abbots?|abbess|hegumen|"
    r"archimandrite|hieromonks?|monks?|nuns?|monasticism|deacons?|deaconess|archdeacon|priests?|presbyters?|"
    r"protopresbyter|elders?|starets|startsy|stylites?|hermits?|recluses?|anchorites?|ascetics?|"
    r"queen( consort)?|kings?|princes?|princess(es)?|emperors?|empress|tsar(ina)?|tsaritsa|grand prince|"
    r"translation.*|relics?|synaxis|synaxarium|synaxarion|icons?|theotokos|virgin mary|myrrh.*|"
    r"passion-?bearers?|holy fathers|desert fathers|church fathers|christian monasticism|lavra|"
    r"repose|dormition|canonization|glorification|iconoclasm|iconoclasts?|orthodoxy|pentarchy|"
    r"exarch|eparchy|diocese|archdiocese|metropolis|skete|hesychasm|hesychast|"
    r"martyrs of .*|new martyrs and confessors.*|.* \(eastern orthodox liturgics\)|eastern orthodox.*|"
    r"list of .*|.* \(country\)|bishop of .*|archbishop of .*|metropolitan of .*|patriarch of .*|"
    r"patriarchate of .*|.* monastery|monastery of .*|.* lavra|church of .*|cathedral of .*|"
    r"roman emperor|byzantine empire|roman empire|ottoman empire|great persecution|"
    r"persecution of christians.*|.*persecution.*|soviet union|bolsheviks?|red army)$")


def _is_generic(target: str, label: str) -> bool:
    t = target.replace("_", " ").strip()
    if _GENERIC_LINK.match(t) or _GENERIC_LINK.match(label):
        return True
    lab = label.strip()
    if lab in H._GAZ or t in H._GAZ:          # a place
        return True
    if re.fullmatch(r"\d{1,4}( BC| AD)?|\d+(st|nd|rd|th) century", lab):
        return True
    return False


def _clauses(text: str) -> list[str]:
    """Split on ", " outside parentheses and quotation marks."""
    parts, cur, depth, quote = [], [], 0, False
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch in "\"\u201c\u201d":
            quote = not quote if ch == '"' else (ch == "\u201c")
        if ch == "," and depth == 0 and not quote and text[i + 1:i + 2] == " ":
            parts.append("".join(cur))
            cur = []
            i += 2
            continue
        cur.append(ch)
        i += 1
    parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


def _single_name(head: str) -> bool:
    core = re.sub(r"\([^)]*\)", "", H.core_name(head)).strip()
    return bool(core) and len(core.split()) == 1


def _nameless(head: str) -> bool:
    """Titles and no name: 'New Hieromartyrs', 'The Holy Martyr', 'Commemoration of the New Martyrs'."""
    return not any(c.isupper() for c in H._LEAD.sub("", H.expand(re.sub(r"\([^()]*\)", " ", head))))


_LINK_WORD = r"(?:in|on|at|of|to|by|under|near|with|from|for|as|after|before|during|into|through|between|among|against)"


def _shortened(clause: str, most: int = 60) -> str:
    """A long description, ended where a phrase does: 'founder of Metten Abbey (of the Benedictine Order) in Bavaria
    in Germany' -> 'founder of Metten Abbey (of the Benedictine Order)', not '... in'."""
    if len(clause) <= most:
        return clause
    cut = clause[:most].rsplit(" ", 1)[0]
    if cut.count("(") > cut.count(")"):
        return cut[:cut.rindex("(")].rstrip()
    after = clause[len(cut):].split()[0]
    if not re.fullmatch(rf"(?:{_LINK_WORD}|and|or|where|when)", after):     # the last phrase lost its end: leave it out
        cut = re.sub(rf"\s+(?:in the (?:north|south|east|west|province|area|region)\s+)?{_LINK_WORD}\b(?:(?!\s{_LINK_WORD}\b).)*$",
                     "", cut)
    return re.sub(r"\s+either\b(?:(?!\bor\b).)*(?:\bor(?: else)?)?$|\s+(?:and|or)(?: else)?$|\s+active$", "", cut)


_BARE_NAME = re.compile(r"[A-Z][\w'\u2019-]+(?: \([^()]*\))?")
_LAST_NAME = re.compile(rf"and {_BARE_NAME.pattern}(?=$| (?:at|in|of|from|near|under|by|with|who|the)\b)")


def _before_who(clause: str) -> str:
    """'an Irish or Scottish priest who' -> 'an Irish or Scottish priest'; not inside brackets."""
    for m in re.finditer(r"\s+(?:(?:at|for|in|to|with|by|of|from) )?(?:who|which|whose|whom|where)(?=\s|$)", clause):
        before = clause[:m.start()]
        if before.count("(") == before.count(")"):
            return before
    return clause


def split_head(text: str) -> str:
    """The name part of an entry's plain text: the first clause plus following
    clauses that are themselves names or titles (start with a capital). A bare
    single name keeps its first description so namesakes stay apart, and so do
    titles without a name ('The Holy Martyr who was formerly an executioner')."""
    parts = _clauses(text)
    if not parts:
        return ""
    head = _before_who(parts[0])
    if head != parts[0]:
        return (parts[0] if _nameless(head) else head).strip(" .;:-\u2013\u2014")
    names, last = 0, None                           # 'Saint Darius, Zosimus, Paul, and Secundus' are four
    for i, p in enumerate(parts[1:5], 1):
        if names and (last := _LAST_NAME.match(p)) and people_in(last[0]):
            head = f"{head}, {last[0]}"
        if last or i == 4:
            break
        names += bool(_BARE_NAME.fullmatch(p) and people_in(p))
        if re.match(r"and all-(?:praised|laudable)\b", p, re.I):
            head = f"{head}, {p}"                   # 'the Holy, Glorious, and All-Praised Twelve Apostles'
            continue
        if not p[0].isupper() or re.match(r"(?:The|He|She|They|It|Who|Born|Called|One|A|An|In|At|On)\b", p):
            break
        if len(head) + len(p) > 140:
            break
        head = f"{head}, {_before_who(p)}"
    nameless = _nameless(head)
    if (nameless or _single_name(head)) and len(parts) > len(_clauses(head)):
        nxt = parts[len(_clauses(head))]
        nxt = _before_who(nxt).split(";")[0]
        if not nameless and re.search(r"[A-Z].*?\sand\s", nxt):         # (not 'founder and Abbot of Obnora Monastery')
            nxt = re.split(r"\s+and\s+", nxt)[0]
        nxt = _shortened(nxt)
        nxt = re.sub(r"(?:\s+and)?\s+martyred$|\s+and$", "", nxt)
        if nxt and not re.match(r"(?:he|she|they|it|who)\b", nxt):
            head = f"{head}, {nxt}"
    return re.sub(r"\s+and$", "", head.strip(" .;:-\u2013\u2014"))         # 'Cornish bishop and, briefly king'


_YEAR = re.compile(r"\((?:[^()]*?)(?:\d{2,4}|\d+(?:st|nd|rd|th) c(?:entury|\.)?)[^()]*\)")


def year_part(text: str) -> str:
    """The last parenthetical holding a date, e.g. 'c. 526' or '4th century', of the first saint a line
    names: '430' for 'Saint Augustine, Bishop of Hippo (430), and his mother St. Monica (387)'."""
    found = ""
    for m in _YEAR.finditer(text):
        inner = m.group(0)[1:-1].strip()
        if re.search(r"\b(see also|OS|NS|O\.S\.|N\.S\.)\b", inner):
            continue
        found = inner.split("; †")[-1]          # '(1762; †1848)'
        if text.startswith("Repose ("):         # '(1833) and Second Finding (1991) of the Relics of ...'
            break
        other = re.match(r",? (?:and|with) ([^,;(]+)", text[m.end():])
        if other and (people_in(other.group(1)) or re.match(r"(?:his|her|their|the) ", other.group(1))):
            break
    return found


def choose_link(head: str, links: list[tuple[str, str]]) -> str:
    """The link that names the saint: inside the name part, not a title, a place or a relative
    ('Caesaria, the sister of Caesarius of Arles'), and containing the saint's first name."""
    own = len(without_kin(head))
    cand = [(t, lab) for t, lab in links if lab and -1 < head.find(lab) < own and not _is_generic(t, lab)]
    if not cand:
        return ""
    core = H.core_name(head)
    fn = fold(H.first_name(core))[:4]
    for t, lab in cand:
        if fn and (fn in fold(lab) or fn in fold(t)):
            return t
    lead = fold(core)[:6]
    for t, lab in cand:
        if lead and fold(lab).startswith(lead[:5]):
            return t
    return ""


def _lift_notes(text: str) -> tuple[str, list[str]]:
    """Replace every {{#tag:ref|...}} footnote (which may span lines) with a
    one-character placeholder, returning the note bodies."""
    notes: list[str] = []
    out, pos = [], 0
    while True:
        m = _NOTE_START.search(text, pos)
        if not m:
            out.append(text[pos:])
            break
        i = m.start()
        j = _balanced(text, i)
        if j < 0:
            out.append(text[pos:i])
            break
        out.append(text[pos:i])
        out.append(f"\x00{len(notes)}\x00")
        notes.append(_note_body(text[i:j]))
        pos = j
    return "".join(out), notes


_PLACEHOLDER = re.compile(r"\x00(\d+)\x00")


# what stands before the name or the word that tells what it is, between commas: 'Uncovering of the relics (1539),
# in Pereyaslavl-Zalessky, of St. Andrew', 'The Shestokhovsk ("Hearth"), or Sheltomezhsk, Icon of the Mother of God'
_ASIDE = re.compile(r"(?i)^((?:uncovering|translation|finding|opening|transfer) of the relics(?: \([^()]*\))?), in [^,]+, (?=of )|"
                    r"^(the [^,]+), or [^,]+, (?=icon of )")


def _undated(txt: str) -> str:
    """An entry's plain text without its dates."""
    return re.sub(r"\s*\((?:[^()]*?)(?:\d{2,4}|\d+(?:st|nd|rd|th) c(?:entury|\.)?)[^()]*\)(\b)?",
                  lambda m: "" if m[1] is None else " ", _ASIDE.sub(lambda m: f"{m[1] or m[2]} ", txt))


def head_and_year(txt: str) -> tuple[str, str]:
    """An entry's plain text -> its name part and its date ('' when it has none)."""
    return split_head(_undated(txt)), year_part(_ASIDE.sub(lambda m: f"{m[1] or m[2]} ", txt))


def title_of(txt: str) -> str:
    """The name and the date of an entry, from its plain text."""
    head, year = head_and_year(txt)
    return f"{head} ({year})" if year else head


# the words before a name in a list of people: 'his wife Lydia', 'and with him the notary Cronides'
_WITH = (r"(?:and|with|together|also|him|her|them|his|their|the|another|other|two|three|four|five|six|seven|holy|righteous|venerable|"
         r"(?:grand)?(?:wife|husband|mother|father|parents|son|daughter|brother|sister|child|children)s?|nurse|nephew|uncle|fellow|"
         r"(?:servant|slave|disciple|companion|student|elder|novice|monk|nun|ascetic|priest|presbyter|deacon|hierodeacon|hieromonk|reader|"
         r"abbot|abbess|bishop|soldier|centurion|notary|eunuch|catechumen|counsellor|virgin|martyr|hieromartyr|saint)s?)")
_ONE_MORE = re.compile(rf"(?:{_WITH}\s+)*(?=[A-Z])")
_OTHERS = re.compile(r"(?:and|with) (?:[\w-]+ ){0,3}(?:others|(?:companions|soldiers|martyrs|disciples|children|monks|fathers|priests)\b|"
                     r"those with (?:him|her|them)\b)", re.I)


_NEXT_ONE = re.compile(r";(?= and with\b|(?: and)?(?: [A-Z][\w.'\u2019-]*| \([^()]*\))+(?:$|[,;]| (?:of|the|and|from|at)\b))")
#                       'Sergius, Archbishop of Eletsk; Nicholas Troitsky, priest; and Martyr Gregory Yurenev'


def all_named(txt: str) -> str:
    """All the people an entry names, in its own words: 'Martyrs Dada, Maximus, and Quintilian at Dorostolum',
    where title_of has 'Martyrs Dada, Maximus'."""
    def someone(p: str) -> bool:
        begins = _ONE_MORE.match(p)
        return bool(_OTHERS.match(p) or (begins and people_in(p[begins.end():].split(" against ")[0])))

    src = _NEXT_ONE.sub(",", _undated(txt))
    head, parts = split_head(src), _clauses(src)
    n = last = len(_clauses(head))
    if ", ".join(parts[:n]).strip(" .;:-\u2013\u2014") != head:       # a description, cut short
        if len(parts) < 2 or not someone(parts[1]):
            return head
        n = last = 1                                # ('Virgin-martyr Fausta, and with her Martyrs Evilasius')
    skipped = False
    for i, p in enumerate(parts[n:], n):
        if someone(p) and (not skipped or re.match(r"(?:and|with)\b", p)):
            last, skipped = i + 1, False
        elif not p[0].isupper():
            skipped = True                          # 'Martha and Mary, sisters, and the monk Lukarion'
    if last == n and (n > 1 or not people_in(head)):
        return head
    parts = parts[:last]
    parts[-1] = re.split(r";|\s[-\u2013\u2014]\s", _before_who(parts[-1]))[0]
    return ", ".join(parts).strip(" .;:-\u2013\u2014")


_PLACE = re.compile(r"\b(?:of|at|in|from|near)\s+(?:the\s+)?[A-Z]")


def _where(clauses: list[str], named: list[str]) -> list[str]:
    """What a line says of a whole company after its names (the clauses `named`): 'monks, of Vologda'."""
    n, more = len(named), []
    if clauses[:n] != named:
        return []
    for p in clauses[n:n + 2]:
        p = _before_who(p)
        if re.match(r"(?:[a-z][a-z -]*s )?(?:of|at|in|from|near)\b", p) and _PLACE.search(p):
            return [*more, _shortened(p).rstrip(" :")]
        if not re.fullmatch(r"(?:(?:holy|the) )?[a-z-]+s", p):
            break
        more.append(p)
    return []


def name_of(txt: str, most: int = 110) -> str:
    """What an entry is called: its title, or a company's with everyone in it, or as many as fit 'and others'."""
    title = title_of(txt)
    if H.classify_kind(title) != "group":
        return title
    parts = _clauses(full := all_named(txt))
    if len(full) <= 80 and not _PLACE.search(full):         # 'Saints Basil and Constantine', princes of Yaroslavl
        full = ", ".join([full, *_where(_clauses(_undated(txt)), parts)])
    if len(full) > most + 25:
        while len(parts) > 1 and len(", ".join(parts)) > most - 11:
            parts.pop()
        full = f"{', '.join(parts).removesuffix(' and others')} and others"
    year = year_part(txt)
    return f"{full} ({year})" if year else full


_SUB_LINE = re.compile(r"^:+(\**)\s*(.*)$")
_LEAP_DAY = re.compile(r"^:+\s*'*Commemorated on February 29\b")       # listed on that day's own page


BELOW = " — "           # joins an entry's text and the lines of the list under it


def parse_page(wikitext: str) -> list[Entry]:
    out: list[Entry] = []
    section: str | None = None
    started = False
    above: Entry | None = None          # the entry an indented line belongs to
    leap = False
    text = re.sub(r"<!--.*?-->", "", wikitext or "", flags=re.S)
    text, all_notes = _lift_notes(text)
    text = _REF_PAIR.sub("", text)
    text = _REF_SELF.sub("", text)
    for raw in text.splitlines():
        line = raw.rstrip()
        hm = re.match(r"^(={2,6})\s*(.*?)\s*\1\s*$", line)
        if hm:
            level = len(hm.group(1))
            kind = section_kind(hm.group(2))
            if level == 2 or kind in ("newmartyr", None):
                section = kind
            elif section is not None and kind not in ("saints",):
                section = kind
            started, above, leap = True, None, False
            continue
        if not started or section is None:
            continue
        sub = _SUB_LINE.match(line)
        if sub:                         # ':* Hieromartyr Abdechalas': of those told of above
            leap = leap or bool(_LEAP_DAY.match(line))
            who = plain(_PLACEHOLDER.sub("", sub.group(2))).strip(" ;,.\u2013\u2014-")
            if leap or not re.search(r"[A-Za-z]{3}", who) or who == "(none)":
                continue
            if above is not None:
                above.members.append(who)
                continue
            line = f"* {sub.group(2)}"  # a list that only looks indented
        bm = re.match(r"^(\*+)\s*(.*)$", line)
        if not bm:
            continue
        body, leap = bm.group(2), False
        notes = [all_notes[int(n)] for n in _PLACEHOLDER.findall(body)]
        body = _PLACEHOLDER.sub("", body)
        if (len(bm.group(1)) > 1 or body.startswith(":")) and out:
            # a sub-bullet lists members or details of the entry above
            extra = plain(body.lstrip(":"))
            if extra:
                out[-1].text += BELOW + extra
            out[-1].notes.extend(n for n in (plain(x) for x in notes) if n)
            continue
        major = body.lstrip().startswith("'''")
        links = links_in(body)
        txt = plain(body)
        if not txt or len(txt) < 3:
            continue
        head, yr = head_and_year(txt)
        if not head:
            continue
        clean_notes = [n for n in (plain(n) for n in notes) if n]
        foreign = None
        for name, lang, ftitle in foreign_links(body):
            if name and name in head:
                foreign = (lang, ftitle)
                break
        above = Entry(section=section, head=head, year=yr, text=txt.rstrip(" ."), notes=clean_notes,
                      link=choose_link(head, links), major=major, foreign=foreign)
        out.append(above)
    return out


CATEGORY_FOR_SECTION = {"western": "Western (pre-Schism)", "newmartyr": "New Martyr"}
