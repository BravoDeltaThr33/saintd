"""The Ispovednik Orthodox Calendar API (api.ispovednik.org): a free public
JSON API, with no key, from the Ispovednik church portal. It gives the Russian
church calendar as the Russian Church Abroad kept it before 2007, each
commemoration with an id of its own, and for each id its troparia and
kontakia (Church Slavonic, Russian and some English), lives (mostly Russian)
and icons.

saintd reads it gently (one request a second at most) and keeps every answer:

* while building the directory, the calendar one month at a time
  (sync.Syncer._stage_ispovednik), to link each commemoration to the saint
  the directory already has and to add the saints no other calendar lists;
* when a saint is opened in Focus, that saint's record (/hymnography) for the
  hymns, a life and an icon, when the other sources have none.

The calendar writes titles and ranks in its own short forms ("Влкмч.",
"Новсвщмч.", "Икн. Б.М."); `clean` spells them as Azbuka Very does, so the
Russian glossary in ru.py reads both calendars alike.
"""

from __future__ import annotations

import datetime as dt
import html as _html
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from . import ru
from .heuristics import roman_to_int, year_to_century
from .net import Http
from .text import html_to_text, strip_stress

API = "https://api.ispovednik.org/api/v1"
DOCS = "https://api.ispovednik.org/docs/en/"
SITE = "https://ispovednik.org/orthodox-calendar"
DAY = 86400
REF_YEAR = 2028              # as sources.REF_YEAR: its Old Calendar dates include February 29
JULIAN_OFFSET = 13
ICON_MAX_BYTES = 1_500_000   # the API lists each icon's size; larger scans are left for the next one


# ------------------------------------------------------------------ requests

def month(http: Http, m: int, *, ttl: float | None = 30 * DAY) -> dict:
    """The calendar of saints for one civil month of REF_YEAR (about 400 KB)."""
    data = http.get_json(f"{API}/saints/month/{REF_YEAR}/{m}", {"lang": "en"}, ttl=ttl, timeout=90)
    return data if isinstance(data, dict) else {}


def record(http: Http, isp_id: str, *, ttl: float | None = 30 * DAY, offline: bool = False) -> dict:
    """Everything the API keeps for one commemoration (hymns, lives, icons); {} if nothing.
    offline: only the copy kept from an earlier visit ({} if there is none)."""
    params = {"id": str(isp_id), "lang": "en"}
    if offline:
        data = http.peek_json(f"{API}/hymnography/", params, ttl=ttl or 30 * DAY)
    else:
        data = http.get_json(f"{API}/hymnography/", params, ttl=ttl, timeout=60)
    items = data.get("data") if isinstance(data, dict) else None
    for it in items if isinstance(items, list) else []:
        if isinstance(it, dict) and str(it.get("id")) == str(isp_id) and it.get("found"):
            return it
    return {}


def page_url(isp_id: str, month_: int, day: int) -> str:
    """The commemoration's page on the Ispovednik portal. The portal keeps the Old Calendar
    and finds a saint by the civil day it falls on, so church date month_/day is moved
    13 days on (in REF_YEAR)."""
    civil = dt.date(REF_YEAR, month_, day) + dt.timedelta(days=JULIAN_OFFSET)
    return f"{SITE}/{civil.year}/{civil.month:02d}/{civil.day:02d}/saint/{isp_id}"


# ------------------------------------------------------------------ names

def _abbrev_rules(pairs: list[tuple[str, str]]) -> list[tuple[re.Pattern, str]]:
    out = []
    for short, full in sorted(pairs, key=lambda p: -len(p[0])):        # longest first
        out.append((re.compile(r"(?<![А-Яа-яЁё])" + re.escape(short) + r"(?![А-Яа-яЁё])", re.I), full))
    return out


# the calendar's short forms -> as Azbuka Very writes them (titles: ru.TITLES) or in full (ranks:
# ru.ROLE_WORDS); a capital letter is kept
_ABBREV = _abbrev_rules([
    # titles
    ("влкмчцц.", "вмцц."), ("влкмчц.", "вмц."), ("влкмчч.", "вмчч."), ("влкмч.", "вмч."), ("влкм.", "вмч."),
    ("прпмчцц.", "прмцц."), ("прпмчц.", "прмц."), ("прпмчч.", "прмчч."), ("прпмч.", "прмч."),
    ("мчцц.", "мцц."), ("мчц.", "мц."),
    ("новпрпмчцц.", "новопрмцц."), ("новпрпмчц.", "новопрмц."), ("новпрпмчч.", "новопрмчч."),
    ("новпрпмч.", "новопрмч."), ("новопрпмч.", "новопрмч."), ("новпрпмуч.", "новопрмч."),
    ("новсвщмчч.", "новосщмчч."), ("новосвщмчч.", "новосщмчч."), ("новсмчч.", "новосщмчч."),
    ("новсвщмч.", "новосщмч."), ("новосвщмч.", "новосщмч."), ("новсмч.", "новосщмч."),
    ("новмчцц.", "новомцц."), ("новмчц.", "новомц."), ("новмчч.", "новомчч."), ("новмч.", "новомч."),
    ("новоиспов.", "новоисп."), ("первомчц.", "первомц."), ("свщч.", "свщмч."),
    ("благовв.", "блгвв."), ("благов.", "блгв."), ("блажен.", "блж."), ("блаж.", "блж."), ("бл.", "блж."),
    ("исповв.", "испп."), ("испов.", "исп."), ("преп.", "прп."), ("пр.", "прп."), ("пророчц.", "пророчицы"),
    ("безсребр.", "бессребр."), ("страстот.", "страстотерпца"),
    # ranks and roles
    ("вел. кн.", "великого князя"), ("кнг.", "княгини"), ("кнн.", "князей"), ("кн.", "князя"),
    ("кнж.", "княжны"), ("княж.", "княжны"), ("имп.", "императора"),
    ("архиепп.", "архиепископов"), ("архиеп.", "архиепископа"), ("епп.", "епископов"), ("схиеп.", "схиепископа"),
    ("митрр.", "митрополитов"), ("митр.", "митрополита"), ("патрр.", "патриархов"), ("патр.", "патриарха"),
    ("первосвящ.", "первосвященника"), ("архидиакн.", "архидиакона"), ("иподиак.", "иподиакона"),
    ("диакнн.", "диаконов"), ("диакн.", "диакона"), ("пресвитт.", "пресвитеров"), ("пресвит.", "пресвитера"),
    ("иеросхимон.", "иеросхимонаха"), ("схимон.", "схимонаха"), ("иеромон.", "иеромонаха"),
    ("схиархим.", "схиархимандрита"), ("архим.", "архимандрита"), ("игум.", "игумена"), ("иноч.", "инокини"),
    ("юрод.", "юродивого"), ("затворн.", "затворника"), ("просвет.", "просветителя"),
    ("первоучит.", "первоучителя"), ("ев.", "евангелиста"), ("ученн.", "учеников"), ("уч.", "учителя"),
    ("праведн.", "праведного"), ("тыс.", "тысяч"),
    # occasions and icons
    ("обрет. мощ.", "обретение мощей"), ("перен. мощ.", "перенесение мощей"), ("мощ.", "мощей"),
    ("обрет.", "обретение"), ("перен.", "перенесение"), ("прославл.", "прославление"),
    ("икн. б.м.", "иконы Божией Матери"), ("икнн.", "икон"), ("икн.", "иконы"), ("б.м.", "Божией Матери"),
    # the local churches, as Azbuka marks them at the end
    ("грузинск.", "Груз."), ("сербск.", "Серб."), ("болгарск.", "Болг."), ("румынск.", "Рум."),
])
_ABBESS_PLACE = re.compile(r"(?<![А-Яа-яЁё])([Ии])гумена(?=\s+[А-ЯЁ][А-Яа-яЁё-]*[ое]й\b(?!\s+(?:обител|лавр|пустын)))")
_ABBESS_AFTER = re.compile(r"((?:девы|княжны|княгини|царицы|инокини)[^()]*?)игумена\b")
_PLACE_ABBR = re.compile(r"(?<![А-Яа-яЁё])([А-ЯЁ][а-яё]+(?:-[А-ЯЁ]?[а-яё]+)?)(ск|цк)\.")
_INVISIBLE = dict.fromkeys(map(ord, "­​‌‍⁠﻿"), None)


def _keep_case(m: re.Match, full: str) -> str:
    return full[:1].upper() + full[1:] if m.group(0)[:1].isupper() else full


def clean(text: str) -> str:
    """A commemoration as the API gives it -> plain Russian with Azbuka Very's short forms:
    'Со­бор свтт. Серб­ских' -> 'Собор свтт. Сербских', 'Влкмч. Георгия' -> 'Вмч. Георгия',
    'Новсвщмч. Дамаскина (Цедрика), еп. Глуховского, испов.' -> 'Новосщмч. Дамаскина (Цедрика), еп.
    Глуховского, исп.'."""
    t = strip_stress(_html.unescape(text or "")).translate(_INVISIBLE)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"(?<=\d)-и\b", "-ти", t)            # 'от 70-и' as Azbuka Very writes it: 'от 70-ти'
    for rx, full in _ABBREV:
        t = rx.sub(lambda m, full=full: _keep_case(m, full), t)
    # 'Прп. Нила Палестинск.' -> 'Прп. Нила Палестинского' (the usual masculine genitive)
    t = _PLACE_ABBR.sub(lambda m: m.group(1) + m.group(2) + "ого", t)
    # an abbess: 'Прп. Бригитты, игум. Кильдарской', 'Прп. Харитины, княжны Литовской, игум.'
    t = _ABBESS_PLACE.sub(r"\1гумении", t)
    t = _ABBESS_AFTER.sub(r"\1игумении", t)
    t = t.replace("на Черных озерах", "Черноезерского")       # Antony of Black Lake, as Azbuka Very writes him
    # 'Св. ап. Иуды' -> 'Ап. Иуды': the saint's own title first, as in Azbuka Very
    t = re.sub(r"^Св\.\s+(?:славного\s+)?([а-яё]+\.)", lambda m: m.group(1).capitalize()
               if m.group(1) in ru.TITLES else m.group(0), t)
    t = t.replace("Ап. Петра (Поклонение честным веригам)", "Поклонение честным веригам ап. Петра")
    t = t.replace("Прпп. Арефы (", "Прп. Арефы (")          # (one saint)
    return re.sub(r"\s{2,}", " ", t).strip()


# rows that are not saints: the repose of a hierarch who has not been glorified, the memory of an
# ascetic ("Память архиепископа Аверкия") -- unless a saint's title or rank is given
_SAINT_WORD = re.compile(r"(?i)\b(?:блаженн|исповедни|праведн|преподобн|святител|священномуч|мучени|"
                         r"страстотерп|юродив)")


def is_memorial(text: str) -> bool:
    """'День преставления митрополита …' and 'Память схиархимандрита …': a day of
    remembrance, not a saint's commemoration."""
    if re.match(r"(?i)день преставления\b", text):
        return True
    if re.match(r"(?i)память\s", text) and not _SAINT_WORD.search(text):
        words = text.split()
        return not any(w.lower().strip(",") in ru.TITLES for w in words[1:4])
    return False


def has_title(text: str) -> bool:
    """Does the commemoration begin with a saint's title ('Прп.', 'Свщмч.', 'Новомч.' …)?"""
    first = (text.split() or [""])[0].lower().strip(",")
    return first in ru.TITLES


def nominative(text: str) -> str:
    """The saint's name in the nominative, roughly, for looking it up on Wikidata:
    'Свщмч. Сисиния, еп. Кизического (300)' -> 'Сисиний Кизический'."""
    t = re.sub(r"\([^()]*\)|\[[^\]]*\]", " ", text)
    t = t.split(",")[0]
    words = [w for w in re.findall(r"[А-ЯЁ][а-яё-]+", t) if w.lower() + "." not in ru.TITLES]
    return " ".join(ru.denom(w) for w in words[:3])


def _int(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def entries(data: dict) -> list[dict]:
    """The commemorations of a month's calendar, each with its church (Old Calendar) date,
    in the shape ru.kind_of, ru.offline_english and ru.gender_of read."""
    out: list[dict] = []
    days = (data or {}).get("data") if isinstance(data, dict) else None
    if not isinstance(days, dict):
        return out
    for _civil, day in sorted(days.items()):
        if not isinstance(day, dict):
            continue
        jm, jd = _int(day.get("julian_month")), _int(day.get("julian_day"))
        if not (1 <= jm <= 12 and 1 <= jd <= 31):
            continue
        for s in day.get("saints") or []:
            if not isinstance(s, dict):
                continue
            sid = str(s.get("id", ""))
            if not sid.isdigit():
                continue        # worked out anew each year (movable); the fixed record has its own id
            text = clean(s.get("name") or "")
            if not text:
                continue
            out.append({"id": sid, "ru": text, "raw": s.get("name") or "", "month": jm, "day": jd,
                        "type": _int(s.get("type")), "slug": "", "ru_nominative": nominative(text),
                        "century": ru.century_from_ru(text), "year": ru.year_from_ru(text)})
    return out


def kind_of(e: dict) -> str:
    """saint, group, feast or icon (the API's own types settle the clear cases)."""
    if e.get("type") == 17 or re.match(r"(?i)икон", e["ru"]):
        return "icon"
    if e.get("type") == 1:
        return "feast"
    return ru.kind_of(e)


# ------------------------------------------------------------------ matching

# words in a commemoration that name no one: ranks, kin, numbers of companions, feasts, dates
_NOT_NAMES = set("""
и в во с со от иже его ее их ним ними нею ней же на при после до по за из к ко о об у а или либо ради не
божией матери пресвятой богородицы владычицы приснодевы господня господа христова христа христовой честного
честной святых святого святой собор память перенесение обретение мощей иконы икон икона явление воспоминание
преставление прославление день чтимые списки новомученики новомучеников исповедники исповедников церкви
российской русской отец отцов отца преподобных преподобного преподобной мучеников мученика мученицы мучениц
великого великой князя княгини блаженной блаженного праведного праведной чудотворца чудотворцев святителя
священномученика исповедницы иереев иерея священника священников диаконов монахов монахинь воинов воина
отроков отрока дев жен чад детей сыновей сына дочерей дочери супругою супруги жены брата братьев сестры сестер
ученика учеников спостника основателя настоятеля игуменьи матерью сродника первого второго третьего иных
других прочих около ранее позднее конец начало середина ближних дальних пещерах пещер пещеры переходящее
празднование седмицы светлой вторник прозвищу прозванию называемого называемой называемая именуемого
именуемой именуемая именуемых бывшего иначе схиме иночестве крещении святом сретение второе первое третье
девы девицы чудотворицы почивающих дщери упоминаемого упоминаемой котором повествуется апостола
пророка пророчицы праотца праотцев равноапостольного равноапостольной великомученика великомученицы
преподобномученика преподобномученицы страстотерпца страстотерпцев бессребреников святителей архангела
архистратига евангелиста славного славной славных всехвального всехвальных первоверховных угодников угодника
угодницы епископов князей княжны чадами чадом чада плоти первомученика первомученицы святитель чудотворец
архиепископ епископ митрополит патриарх преподобный
преподобная мученик мученица священномученик великомученик великомученица праведный праведная блаженный
блаженная апостол пророк исповедник царь царица князь княгиня благоверный благоверная игумен монах иеромонах
архимандрит святой святая
""".split()) | {w.lower() for w, _ in ru.ROLE_WORDS if " " not in w and not w.endswith(".")}
# a word with a full stop after it that is short for something, not a name ending a sentence: a title, a
# date, the caves of the Kiev Lavra ('Дал. пещ.')
_SHORT = set(ru.TITLES) | {f"{w}." for w in "еп ок нач кон сер г гг др р х в вв ст св т н э дал ближ пещ".split()}
# the local church, as Azbuka Very marks it at the end ('(Груз.)'), reads as the saint's epithet
# ('Грузинского')
_CHURCH = {"груз.": "грузинского", "серб.": "сербского", "болг.": "болгарского", "рум.": "румынского",
           "румын.": "румынского", "греч.": "греческого", "франц.": "французского"}
# letters of a word kept for comparing, once its case ending is cut: enough to tell Феодора, Феодосия and
# Феодота apart, few enough that Печерского and Печерских agree
STEM = 6
_ENDINGS = sorted("ого его ому ему ой ей ай ая яя ую юю ий ый ие ые их ых ов ев ам ям ами ями ах ях ии ия ию ья ье "
                  "ьи а я ы и у ю е о ь".split(), key=len, reverse=True)


def _stem(word: str) -> str:
    """'елецкой' and 'елецкая' -> 'елецк'; 'феодосия' -> 'феодос', 'феодора' -> 'феодор'."""
    for end in _ENDINGS:
        if word.endswith(end) and len(word) - len(end) >= 4:
            word = word[:-len(end)]
            break
    return word[:STEM]
# the same place under two names
_SAME_PLACE = (("цареградск", "константинопольск"), ("царьградск", "константинопольск"),
               ("византийск", "константинопольск"))
# 'сестры свт. Григория Нисского', 'ученика прп. Сергия Радонежского': another saint, named to say who
# this one was (cut only where a title follows; 'брата ее Феодора' is a companion and stays)
_KIN = re.compile(r"(?i)(?<![А-Яа-яЁё])(?:сестры|брата|отца|сына|дочери|матери|ученика|ученицы|учителя|"
                  r"супруги|жены|мужа|племянника|сродника|наставника|духовника)\s+([А-Яа-яЁё]+\.)[^,()]*")


def _cut_kin(text: str) -> str:
    return _KIN.sub(lambda m: " " if m.group(1).lower() in ru.TITLES else m.group(0), text)


def name_stems(text: str, kin: bool = True) -> list[str]:
    """The names, places and epithets in a Russian commemoration (Ispovednik's or Azbuka Very's),
    without its case ending and cut to STEM letters (_stem), in order, without titles, ranks and
    dates; a name in brackets counts too (another name, a surname, the old name of a place):
    'Свщмч. Сисиния, еп. Кизического (300)' -> ['сисин', 'кизиче'],
    'Прп. Захарии Киево-Печерского (Дал. пещ.)' -> ['захар', 'киев', 'печерс']. With kin=False,
    without another saint named to say who this one was ('сестры свт. Григория Нисского')."""
    t = strip_stress(text or "").translate(_INVISIBLE).replace("ё", "е").replace("Ё", "Е")
    out: list[str] = []
    for w in re.findall(r"[А-Яа-я]+(?:-[А-Яа-я]+)*\.?", t if kin else _cut_kin(t)):
        low = w.lower()
        if low in _CHURCH:
            if _stem(_CHURCH[low]) not in out:
                out.append(_stem(_CHURCH[low]))
            continue
        if low.endswith("."):
            if low in _SHORT:
                continue
            low = low[:-1]
        for part, orig in zip(low.split("-"), w.rstrip(".").split("-")):
            # two letters make a name only with a capital ('Ии', 'Ия'); in small letters, a preposition
            if len(part) < 2 or (len(part) == 2 and not orig[:1].isupper()):
                continue
            if part in _NOT_NAMES or part + "." in ru.TITLES:
                continue
            for other, same in _SAME_PLACE:
                if part.startswith(other):
                    part = same + part[len(other):]
            stem = _stem(part)
            if stem not in out:
                out.append(stem)
    return out


def _near(a: str, b: str) -> bool:
    """Two spellings of one epithet ('юрьевс' and 'юрьеве', 'плусиа' and 'прусиа')."""
    return (a == b or (len(a) >= 5 and len(b) >= 5 and a[0] == b[0]
                       and SequenceMatcher(None, a, b).ratio() >= 0.8))


def _rank(title: str) -> str:
    """A title without its plural ('Venerables' -> 'Venerable'): Anna in a pair of saints keeps her rank."""
    return title[:-1] if title.endswith("s") else title


# titles that calendars give one saint in turn: a martyr is a hieromartyr or a great martyr elsewhere
# (keyed as _rank leaves them)
_RANK_FAMILY = {"Hieromartyr": "Martyr", "Great-martyr": "Martyr", "Venerable-martyr": "Martyr",
                "New Martyr": "Martyr", "New Hieromartyr": "Martyr", "New Venerable-martyr": "Martyr",
                "Protomartyr": "Martyr", "Passion-bearer": "Martyr", "New Confessor": "Confessor",
                "Equal-to-the-Apostle": "Apostle", "Equals-to-the-Apostle": "Apostle", "Prophetes": "Prophet"}


def _rank_at(text: str, stem: str) -> str:
    """The title said of the saint whose name has stem `stem`, in a text that may name several:
    'Сщмч. Климента, епископа Анкирского, и мч. Агафангела' -> 'Martyr' for 'агафан'."""
    t = strip_stress(text or "").translate(_INVISIBLE).replace("ё", "е").replace("Ё", "Е")
    title = ""
    for w in re.findall(r"[А-Яа-я]+\.?", t):
        low = w.lower()
        if low in ru.TITLES:
            title = ru.TITLES[low][0]
        elif _stem(low.rstrip(".")) == stem:
            return title or ru.title_of(text)[0]
    return ru.title_of(text)[0]


def _ranks_differ(a: str, b: str) -> bool:
    """Two titles that one saint does not bear in two calendars: Venerable and Blessed, but not
    Martyr and Hieromartyr; 'St' (св., свт.) and Confessor are said of saints of any rank."""
    fa, fb = (_RANK_FAMILY.get(_rank(x), _rank(x)) for x in (a, b))
    return bool(fa and fb and fa != fb and not {fa, fb} & {"St", "Confessor"})


def _alike(a: list[str], b: list[str]) -> bool:
    """Do two lists of name stems agree where both say more than the first name? ('новоло' and
    'наволо' do; 'асса' and 'конста', 'кипрск' are two different bishops Gregory)."""
    if not a or not b:
        return True
    return any(SequenceMatcher(None, x, y).ratio() >= 0.6 for x in a for y in b)


# a date that is not of the saint's life: of an event (relics found or moved, an icon), of a synaxis
_EVENT = re.compile(r"(?i)обретени|перенесени|прославлени|явлени|икон|собор|чудо\b")
_DATE = re.compile(r"\(([^()]*(?:\d|(?<![А-Яа-яЁёA-Za-z])[IVXLХ]{1,6}(?![А-Яа-яЁёA-Za-z]))[^()]*)\)")
_BC = re.compile(r"до\s*Р\.?\s*Х\.?|до\s*н\.\s*э\.?")


def centuries(text: str) -> tuple[int, int] | None:
    """The first and last century a commemoration's date falls in (before Christ: below 0), when
    the text dates one saint's own life: None for an event (relics, an icon, a synaxis) and for
    several saints with dates of their own. 'Прп. Агафона (XIII-XIV)' -> (13, 14),
    'Прор. Осии (820 до Р.Х.)' -> (-9, -9)."""
    if _EVENT.search(text or ""):
        return None
    dates = _DATE.findall(text or "")
    if len(dates) != 1:
        return None
    inner = dates[0]
    bc = bool(_BC.search(inner))
    inner = _BC.sub(" ", inner)
    cents = [year_to_century(int(y)) for y in re.findall(r"(?<!\d)(\d{2,4})(?!\d)", inner) if 0 < int(y) <= 2100]
    if not cents:
        romans = re.findall(r"(?<![А-Яа-яЁёA-Za-z])([IVXLХ]{1,6})(?![А-Яа-яЁёA-Za-z])", inner)
        cents = [v for v in (roman_to_int(r.replace("Х", "X")) for r in romans) if v and v <= 21]
    if not cents:
        return None
    lo, hi = min(cents), max(cents)
    return (-hi, -lo) if bc else (lo, hi)


def _years(text: str) -> set[int]:
    """Every year (after Christ) the text gives in brackets: 'прпп. Анны (Евфимиана) (826) и сына ее,
    Иоанна (IX)' -> {826}."""
    out: set[int] = set()
    for inner in re.findall(r"[(\[]([^()\[\]]*)[)\]]", text or ""):
        if not _BC.search(inner):
            out |= {int(y) for y in re.findall(r"(?<!\d)(\d{3,4})(?!\d)", inner) if 30 <= int(y) <= 2100}
    return out


def _gap(a: tuple[int, int], b: tuple[int, int]) -> int:
    """Centuries between two spans (0 when they meet)."""
    return max(a[0] - b[1], b[0] - a[1], 0)


def _synaxis(text: str) -> bool:
    return bool(re.match(r"(?i)\W*собор\b", text or ""))


def _occasion(text: str) -> str:
    t = (text or "").lower()
    return next((o for o in ("обретени", "перенесени", "прославлени") if o in t), "")


def _bare(text: str) -> str:
    """A commemoration without its dates and notes in brackets: two rows of a day that agree here
    are one saint (his repose and the finding of his relics)."""
    t = re.sub(r"\([^()]*\)|\[[^\]]*\]", " ", strip_stress(text or "").lower())
    return " ".join(re.findall(r"[а-яё]+", t))


def several(text: str) -> bool:
    """Does the text name several commemorations, each with its title ('Прп. Тимофея в Символех
    (795), свт. Евстафия, архиепископа Антиохийского (337)')?"""
    heads = re.findall(r"(?:^|,\s*|\s+и\s+)([А-Яа-яЁё]+\.)", text or "")
    return sum(1 for h in heads if h.lower() in ru.TITLES and h.lower() != "исп.") >= 2


def _one_saint(text: str, kind: str) -> bool:
    return kind == "saint" and not several(text)


def rank_russian(e: dict, cands: list[dict]) -> list[tuple[float, int]]:
    """The candidates (same church day, each with its Russian text in 'ru_text') that may be the
    same commemoration as entry `e`, best first, with their scores: the same names, allowing for
    another spelling of a title, a place or a rank, and for one calendar keeping companions
    together that the other keeps apart."""
    mine, mine_own = name_stems(e["ru"]), name_stems(e["ru"], kin=False)
    if not mine_own:
        return []
    title, gender, _ = ru.title_of(e["ru"])
    years = _years(e["ru"])
    span = centuries(e["ru"])
    occ = _occasion(e["ru"])
    kind = kind_of(e)
    # a Kiev Caves saint is not the Synaxis of the Kiev Caves fathers
    cands = [c for c in cands if not ((_synaxis(e["ru"]) and _one_saint(c["ru_text"], c["kind"]))
                                      or (_synaxis(c["ru_text"]) and _one_saint(e["ru"], kind)))]
    stems = {c["id"]: name_stems(c.get("ru_text") or "") for c in cands}
    scored: list[tuple[float, int]] = []
    for c in cands:
        theirs, theirs_own = stems[c["id"]], name_stems(c.get("ru_text") or "", kin=False)
        both = set(mine) & set(theirs)
        # another spelling of an epithet (of any word of an icon's name) counts, and so does an epithet
        # inside a longer one ('кубенс' in 'Спасокубенского'); a first name must agree
        firsts = {mine_own[0], theirs_own[0]} if theirs_own and kind != "icon" else set()
        text = strip_stress(c["ru_text"]).lower().replace("ё", "е")
        both |= {x for x in set(mine) - both - firsts
                 if any(_near(x, y) for y in set(theirs) - both - firsts) or (len(x) >= 5 and x in text)}
        # the saint's own first name in the other text (not the brother or teacher it names)
        same = _near if kind == "icon" else str.__eq__
        if not both or not theirs_own or not (any(same(mine_own[0], y) for y in theirs_own)
                                              or any(same(theirs_own[0], x) for x in mine_own)):
            continue
        c_title, c_gender, _ = ru.title_of(c["ru_text"])
        if gender and c_gender and gender != c_gender:
            continue                    # Martyr Julian is not Martyr Juliana
        if occ and len(mine) == 1 and _ranks_differ(_rank_at(e["ru"], mine_own[0]),
                                                    _rank_at(c["ru_text"], mine_own[0])):
            continue                    # relics named by a first name alone: those of Venerable Maximus
            #                             the Confessor are not Blessed Maximus of Moscow's
        c_span = centuries(c["ru_text"])
        apart = _gap(span, c_span) if span and c_span else None
        if apart is not None and apart >= 3 and not (len(both) >= 2 and len(both) >= max(len(mine), len(theirs))):
            continue                    # two saints of one name, centuries apart (unless every name agrees)
        same_first = mine[0] == theirs[0]
        same_year = bool(years & _years(c["ru_text"]))
        share = len(both) / min(len(mine), len(theirs))
        # an icon's place names are fewer and surer than a saint's epithets
        ok = share >= (0.5 if kind in ("icon", "feast") else 0.6) or (same_first and same_year and share >= 0.5)
        namesake = False
        if not ok and same_first and title and _rank(title) == _rank(c_title) and (
                apart == 0 or (occ and occ == _occasion(c["ru_text"])) or _alike(mine[1:], theirs[1:])):
            # 'Прав. Афанасия Новолоцкого' / 'прав. Афанасия Наволоцкого': the day's only Righteous
            # Athanasius, where the dates or the occasions agree or the other names are spelt alike
            ok = namesake = sum(1 for c2 in cands if stems[c2["id"]][:1] == mine[:1]
                                and _rank(ru.title_of(c2["ru_text"])[0]) == _rank(title)) == 1
        if not ok:
            continue
        if (len(both) == 1 and (len(mine) > 1 or len(theirs) > 1) and not same_year and not namesake
                and not (apart == 0 and share == 1)):
            # one shared name: only this saint's own first name ('Собор архистратига Михаила … Гавриила'
            # is not the Synaxis of Gabriel; a row of icons may name any first), and only when no other
            # commemoration that day has it
            name = next(iter(both))
            # (one saint kept twice in the directory counts once)
            namesakes = {_bare(c2["ru_text"]) for c2 in cands if name in stems[c2["id"]]}
            if (name != mine_own[0] and kind != "icon") or len(namesakes) > 1:
                continue
        score = (len(both) / len(set(mine) | set(theirs)) + (0.5 if same_year else 0) + (0.2 if same_first else 0)
                 + (0.3 if apart == 0 else 0))
        scored.append((score, c["id"]))
    return sorted(scored, reverse=True)


def match_russian(e: dict, cands: list[dict]) -> int | None:
    """The candidate that is clearly the same commemoration as entry `e`, or None."""
    ranked = rank_russian(e, cands)
    return ranked[0][1] if ranked else None


def assign_russian(pairs: list[tuple[dict, list[dict]]]) -> dict[str, int]:
    """Match one day's commemorations together, each with its candidates: {entry id: candidate id}.
    Two of them must not both take one saint (the Kiev Caves keep a Macarius the Faster and a
    Macarius the Deacon; the directory may know only the first): the saint goes to the better
    match, and the other tries its next choice. A group, an icon, a text naming several saints
    and one saint kept twice by the calendar under the same name can be taken by several."""
    ranked = [(e, rank_russian(e, cands), {c["id"]: c for c in cands}) for e, cands in pairs]
    ranked.sort(key=lambda r: -(r[1][0][0] if r[1] else 0))
    out: dict[str, int] = {}
    holder: dict[int, list[str]] = {}
    for e, ranks, by_id in ranked:
        mine = _bare(e["ru"])
        for _score, cid in ranks:
            c = by_id[cid]
            if _one_saint(c["ru_text"], c["kind"]) and any(_bare(h) != mine for h in holder.get(cid, [])):
                continue
            out[e["id"]] = cid
            holder.setdefault(cid, []).append(e["ru"])
            break
    return out


# the words of an occasion and of the caves of the Kiev Lavra say nothing about who the saint was
_NOT_CAPS = {"обретение", "перенесение", "второе", "первое", "преставление", "прославление", "память",
             "ближних", "дальних"}


def caps(text: str) -> list[str]:
    """The capitalised words of a commemoration (names, surnames, places, epithets), stemmed as
    name_stems does, without its titles, its occasion and another saint named to say who this one
    was: 'Обретение мощей свт. Василия, епископа Рязанского (1609)' -> ['васили', 'рязанс']."""
    t = strip_stress(_cut_kin(text or "")).translate(_INVISIBLE).replace("ё", "е").replace("Ё", "Е")
    out: list[str] = []
    for w in re.findall(r"[А-Я][А-Яа-я]*(?:-[А-Яа-я]+)*\.?", t):
        low = w.lower()
        if low in _SHORT or low in _CHURCH or low.rstrip(".") in _NOT_CAPS or low + "." in ru.TITLES:
            continue
        for part in low.rstrip(".").split("-"):
            if len(part) >= 2 and part not in _NOT_CAPS:
                stem = _stem(part)
                if stem not in out:
                    out.append(stem)
    return out


# small words that say nothing about which saint of a name is meant
_MARK_STOP = {"мощей", "обретение", "перенесение", "прославление", "второе", "первое", "ради", "иже", "нею",
              "ними", "иных", "других", "прочих", "святого", "святой", "святых"}


def _marks(text: str) -> set[str]:
    """The words in small letters that tell saints of one name and place apart (stemmed):
    'Прп. Аврамия трудолюбивого Киево-Печерского' -> {'трудол'}, '…, затворника …' -> {'затвор'}."""
    t = re.sub(r"\([^()]*\d[^()]*\)", " ", strip_stress(text or "").translate(_INVISIBLE)).replace("ё", "е")
    return {_stem(w) for w in re.findall(r"(?<![А-Яа-яЁё])[а-я]{4,}(?![А-Яа-яЁё.])", t) if w not in _MARK_STOP}


def same_elsewhere(e: dict, cands: list[dict]) -> int | None:
    """The one saint among `cands` (other days, each with its Russian text in 'ru_text') that a
    commemoration names as surely as two calendars can say so: the same title, the same capitalised
    words (caps), the same year where both give one and a word in small letters in common where
    both have some (_marks). A name that says less needs the same year; the finding or translation
    of relics needs the saint's full name. None when no candidate or more than one fits. Ispovednik
    keeps some saints on a day of their own ('Прп. Паисия Величковского' on 17 November, not 15),
    and files the relics of others apart from them."""
    mine = caps(e["ru"])
    if not mine:
        return None
    rank = _rank(ru.title_of(e["ru"])[0])
    occ = bool(_occasion(e["ru"]))
    years = _years(e["ru"]) if not occ else set()
    marks = _marks(e["ru"])
    hits: set[int] = set()
    for c in cands:
        theirs = caps(c["ru_text"])
        if not theirs or theirs[0] != mine[0] or _rank(ru.title_of(c["ru_text"])[0]) != rank:
            continue
        a, b = set(mine), set(theirs)
        their_years = _years(c["ru_text"]) if not _occasion(c["ru_text"]) else set()
        if years and their_years and not years & their_years:
            continue                    # two saints of one name: the new martyrs John the Bulgarian
        their_marks = _marks(c["ru_text"])
        if marks and their_marks and not marks & their_marks:
            continue                    # Abraham the Hard-working and Abraham the Recluse of the Kiev Caves
        if a == b and len(a) >= 2:
            hits.add(c["id"])
        elif occ and a < b and len(a) >= 2:
            hits.add(c["id"])           # the relics of the Alfanov brothers, named without one of their names
        elif (a < b or b < a) and years & their_years:
            hits.add(c["id"])           # Максима (434) and Максимиана (Максима) (434)
    return hits.pop() if len(hits) == 1 else None


# ------------------------------------------------------------------ hymns, lives, icons

_ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII"]


@dataclass
class Hymn:
    kind: str           # Troparion | Kontakion
    tone: str           # "IV" ("" when not given)
    who: str            # "Common of a Hierarch" ("" when the hymn is the saint's own)
    lang: str           # en | ru
    text: str           # phrases marked with / and //, as the Holy Trinity calendar marks them


def _texts(obj) -> dict[str, str]:
    """{'ru': …, 'en': …} from the API's [{'lang': …, 'value': …}] lists (or {'texts': [...]})."""
    if isinstance(obj, dict):
        obj = obj.get("texts")
    out: dict[str, str] = {}
    for t in obj if isinstance(obj, list) else []:
        if isinstance(t, dict) and t.get("lang") and isinstance(t.get("value"), str) and t["value"].strip():
            out.setdefault(t["lang"], t["value"])
    return out


_FOOTNOTE = re.compile(r"<a\b[^>]*footnote[^>]*>.*?</a>", re.S | re.I)   # '[1]' marks; the notes are not given


def _plain(fragment: str) -> str:
    """One hymn as plain text on one line (its / marks kept)."""
    t = html_to_text(_FOOTNOTE.sub("", fragment or ""))
    t = strip_stress(_html.unescape(t)).translate(_INVISIBLE)
    return re.sub(r"\s+", " ", t).strip()


def hymns(rec: dict) -> list[Hymn]:
    """The troparia and kontakia of a record in pairs (troparion, then its kontakion), each in
    English where the API has it, else in Russian; Church Slavonic alone is left out."""
    pairs: list[tuple[int, int, Hymn]] = []
    for order, (key, kind) in enumerate((("troparia", "Troparion"), ("kontakia", "Kontakion"))):
        for h in rec.get(key) or [] if isinstance(rec, dict) else []:
            if not isinstance(h, dict):
                continue
            texts = _texts(h.get("texts"))
            lang = "en" if texts.get("en") else ("ru" if texts.get("ru") else "")
            if not lang:
                continue
            text = _plain(texts[lang])
            if not text:
                continue
            title = _texts(h.get("title")).get("en", "")
            m = re.search(r"\(([^()]+)\)\s*$", title)
            who = m.group(1).strip() if m else ""
            tone = _int(h.get("tone"))
            pairs.append((_int(h.get("delta")), order,
                          Hymn(kind, _ROMAN[tone] if 0 < tone < len(_ROMAN) else "", who, lang, text)))
    pairs.sort(key=lambda p: (p[0], p[1]))
    return [h for _, _, h in pairs]


@dataclass
class Life:
    title: str          # as the API gives it ("Житие преподобного Кирилла, игумена Белоезерского")
    paragraphs: list[str]
    lang: str           # en | ru
    kind: str           # hagiography (a saint's life) | history (of an icon or a feast)
    author: str = ""


def _narratives(rec: dict) -> list[tuple[str, dict]]:
    """(short|full, narrative) in the order the record keeps them."""
    h = rec.get("hagiography") if isinstance(rec, dict) else None
    if not isinstance(h, dict):
        return []
    out: list[tuple[str, dict]] = []
    if isinstance(h.get("short"), dict):
        out.append(("short", h["short"]))
    full = h.get("full")
    for f in full if isinstance(full, list) else ([full] if isinstance(full, dict) else []):
        if isinstance(f, dict):
            out.append(("full", f))
    return out


def _paragraphs(fragment: str) -> list[str]:
    """A life's paragraphs, a heading ('Verses') as one of its own."""
    t = re.sub(r"</(?:h[1-6]|div|li|blockquote)\s*>", "</p>", _FOOTNOTE.sub("", fragment or ""), flags=re.I)
    text = strip_stress(html_to_text(t)).translate(_INVISIBLE)
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text)]
    return [p for p in paras if p]


def life(rec: dict) -> Life | None:
    """The best life in a record: one written in English if there is one (the full one first),
    else the short Russian life, else the first full Russian one."""
    narr = _narratives(rec)
    order = ([n for n in narr if n[0] == "full"] + [n for n in narr if n[0] == "short"],
             [n for n in narr if n[0] == "short"] + [n for n in narr if n[0] == "full"])
    for lang, cands in (("en", order[0]), ("ru", order[1])):
        for _part, n in cands:
            texts = _texts(n.get("texts"))
            if not texts.get(lang):
                continue
            paras = _paragraphs(texts[lang])
            if not paras or sum(len(p) for p in paras) < 120:
                continue
            title = _texts(n.get("title"))
            author = _texts(n.get("author"))
            return Life(title.get(lang) or title.get("ru") or title.get("en") or "", paras, lang,
                        n.get("type") if n.get("type") in ("hagiography", "history") else "hagiography",
                        author.get(lang) or author.get("ru") or author.get("en") or "")
    return None


def icon_url(rec: dict) -> str | None:
    """The record's first icon that is a picture (JPEG, PNG or WebP, not a drawing in SVG) and not
    a very large scan; if every one is large, the smallest."""
    icons = rec.get("icons") if isinstance(rec, dict) else None
    pictures = [i for i in icons if isinstance(i, dict)] if isinstance(icons, list) else []
    pictures = [i for i in sorted(pictures, key=lambda i: _int(i.get("sortOrder")))
                if str(i.get("url") or "").startswith("https://")
                and str(i.get("mimeType") or "").lower() in ("image/jpeg", "image/png", "image/webp")]
    for ic in pictures:
        if _int(ic.get("sizeBytes")) <= ICON_MAX_BYTES:
            return ic["url"]
    if pictures:
        return min(pictures, key=lambda i: _int(i.get("sizeBytes")))["url"]
    return None
