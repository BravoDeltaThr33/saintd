"""Rules that turn a liturgical commemoration title into structured facts
(kind, categories, gender, century, country). These are a fallback: when a
saint is matched in Wikidata, the Wikidata facts take precedence."""

from __future__ import annotations

import re

from .text import fold

# ------------------------------------------------------------ expansion

_ABBREV: list[tuple[str, str]] = [
    (r"\bTransl?\.\s*(?:Rel\.|Relics)\s*(?:of\s+)?", "Translation of the Relics of "),
    (r"\bUnc\.\s*Rel\.\s*(?:of\s+)?", "Uncovering of the Relics of "),
    (r"^Relics\s+(?!of\b)", "Relics of "),
    (r"\bRt\.\s*Blv\.\s*", "Right-believing "),
    (r"^Rep\.\s*", "Repose of "),
    # 'Repose (1833) and Second Finding (1991) of the Relics of Venerable Seraphim', 'Massacre of New Hieromartyr Jonah'
    (r"(?i)^Repose\s+and\s+(?:(?:first|second|third)\s+)?(?:uncovering|finding|translation)\s+of\s+(?:the\s+)?relics\s+of\s+",
     "Repose of "),
    (r"^Massacre of (?=(?:New )?(?:Hierom|M)artyr)", ""),
    (r"^Repose\s+(?!of\b)", "Repose of "),
    (r"\bVen\.\s*", "Venerable "),
    (r"\bBl\.\s*", "Blessed "),
    (r"\bPatr\.\s*(?=of\b)", "Patriarch "),
    (r"\bPatr\.\s*", "Patriarch of "),
    (r"\bMetr\.\s*(?=of\b)", "Metropolitan "),
    (r"\bMetr\.\s*", "Metropolitan of "),
    (r"\bAbp\.\s*(?=of\b)", "Archbishop "),
    (r"\bAbp\.\s*", "Archbishop of "),
    (r"\b(?:SS|Ss|Sts)\.?\s", "Saints "),
    (r"\bSt\.?\s", "St "),
    (r"\bApostles of (?:the )?(?:70|Seventy)\b", "Apostles of the Seventy"),
    (r"\bPats\.\s*", "Patriarchs of "),
    # 'Second translation of the holy relics (1470) of', 'Discovery of the relics of', 'Finding of the head of'
    (r"(?i)^(?:(?:the|first|second|third)\s+(?:and\s+(?:second|third)\s+)?)*(?:(?:uncovering|glorification)\s+and\s+)?"
     r"(?:translations?|transfer|removal|passage|reburial|incineration)\s+(?:to\s+\w+\s+)?of\s+(?:the\s+)?"
     r"(?:(?:holy|sacred|precious|honou?rable)\s+)*(?:relic\w*|skull)\s+(?:\([^()]*\)\s*)?of\s+",
     "Translation of the Relics of "),
    (r"(?i)^(?:(?:the|first|second|third)\s+(?:and\s+(?:second|third)\s+)?)*"
     r"(?:uncovering|finding|discovery|opening)s?\s+of\s+(?:the\s+)?(?:(?:holy|sacred|precious|honou?rable)\s+)*"
     r"(?:relic\w*|head(?=\s+of\s+(?!(?:[\w.]+\s+){0,4}(?:john|baptist|forerunner)\b)))"
     r"\s+(?:\([^()]*\)\s*)?of\s+", "Uncovering of the Relics of "),
    (r"(?i)^(?:(?:first|second)\s+(?:and\s+second\s+)?)?(?:glorification|canoni[sz]ation)s?\s+of\s+(?:the\s+)?",
     "Glorification of "),
]
_ABBREV_RX = [(re.compile(a), b) for a, b in _ABBREV]


# the calendars' misprints, and 'Hosios Stephanos'
_MISPRINTS = {
    "Abbott": "Abbot", "Alexandaria": "Alexandria", "Archmandrite": "Archimandrite", "Constantinopole": "Constantinople",
    "Hieomartyr": "Hieromartyr", "Hieor-Confessor": "Hiero-Confessor", "Hieromarytr": "Hieromartyr",
    "Hierymartyrs": "Hieromartyrs", "Martys": "Martyrs", "Presbiter": "Presbyter", "Venarable": "Venerable",
    "Venebrable": "Venerable", "Venerbale": "Venerable", "Virginmartyr": "Virgin-martyr", "Worderworker": "Wonderworker",
    "marytrs": "martyrs", "New New": "New", "Arskoy": "Arskaya", "Samovskoy": "Samovskaya",
    "Gal\u0451s": "Gale\u0219", "Parto\u0451s": "Parto\u0219",       # (a Russian letter in each)
    "Bangor of Egypt": "Bangor",
    "three students, Ammonius, Donatos and Faustus": "three students"}      # (who were with Babylas of Nicomedia)
_MISPRINT_RX = re.compile(rf"\b(?:{'|'.join(_MISPRINTS)})\b|^Hosios(?= [A-Z])|\bo(?:f,|d)(?= [A-Z])")
_GENITIVE = re.compile(r"\b([A-Z]\w+(?:ov|ev|in))o[iy]\b(?!-)")            # 'Martyr Eudocia Pavlovoy': her name is Pavlova


def _halves(n: str) -> str:
    """A title without the quotation marks and brackets that lack their other half: 'Saint Veep ((Veepus)'."""
    if n.count('"') % 2:
        n = n.strip('"') if '"' in (n[0], n[-1]) else f'{n}"' if n.count('"') == 1 else n
    elif n.count('"') == 2 and n[0] == n[-1] == '"':
        n = n[1:-1]
    if "((" in n and n.count("(") > n.count(")"):
        n = n.replace("((", "(", 1)
    depth, out = 0, []
    for ch in n:
        if ch != ")" or depth:
            depth += (ch == "(") - (ch == ")")
            out.append(ch)
    return "".join(out) + ")" * depth


def expand(name: str) -> str:
    n = _halves(re.sub(r"\s+", " ", (name or "").strip()).strip(" .;"))
    n = _MISPRINT_RX.sub(lambda m: _MISPRINTS.get(m[0]) or ("Venerable" if m[0] == "Hosios" else "of"), n)
    n = _GENITIVE.sub(r"\1a", n)
    n = re.sub(r"^(\S.{10,}\S) \1$", r"\1", n)              # (one of orthocal's titles says it all twice)
    n = re.sub(r",(?:\s*,)+", ",", n)
    for rx, rep in _ABBREV_RX:
        n = rx.sub(rep, n)
    n = n.replace("Metropolitan of Moscow and Apostle", "Metropolitan of Moscow, Apostle")
    return re.sub(r"\s+", " ", n).strip(" ,")


# ------------------------------------------------------------ display name

_HONORIFIC = [
    (r"^(?:Our\s+)?Father among the Saints\s+", "St "),
    (r"^Our (?=(?:Holy |God-?bearing |Venerable |Righteous )*(?:Father|Mother)s of\b)", ""),      # 'Our Holy Fathers of Georgia'
    (r"^Our (?:Holy|God-?bearing) (?:Father|Mother)s?\s+", "St "),
    (r"^Our (?:Venerable|Holy Venerable) (?:Father|Mother)s?\s+", "Venerable "),
    (r"^Our (?:Righteous|Holy Righteous) (?:Father|Mother)s?\s+", "Righteous "),
    (r"^Our (?:Father|Mother)\s+", "St "),
    (r"^Righteous (?:Father|Mother)\s+", "Righteous "),
    (r"^(?:The\s+)?Holy\s+(New\s+Hieromartyrs?|New\s+Martyrs?|Hieromartyrs?|Great[- ]?[Mm]artyrs?|"
     r"Virgin[- ]?[Mm]artyrs?|Martyrs?|Apostles?|Prophets?|Prophetess|Myrrh-?bearers?|Unmercenar\w+|"
     r"Confessors?|Righteous|Equal-to-the-Apostles|Prince|Princess|Hierarchs?|Fathers|Mothers|Royal)\b", r"\1"),
    (r"^The (Venerable|Righteous|Holy)\s+", r"\1 "),
    (r"^Saint\s+", "St "),
    (r"^Greatmartyr\b", "Great-martyr"), (r"^Great Martyr\b", "Great-martyr"),
    (r"^Virgin Martyr\b", "Virgin-martyr"),
]
_HONORIFIC_RX = [(re.compile(a), b) for a, b in _HONORIFIC]
_OCCASION_HEAD = re.compile(r"^(?:Repose of|Translation of the Relics of|Uncovering of the Relics of|Relics of|"
                            r"Uncovering of the relics(?: \([^)]*\))? of|Finding of the relics of|"
                            r"Glorification of|Burial of|Birth(?:day)?(?: \([^()]*\))? of|Name Day of|Nativity of(?= St Nicholas)|"
                            r"Martyrdom of(?: the)?)\s+", re.I)


def without_occasion(name: str) -> str:
    """'Uncovering of the Relics of Venerable Herman of Solovki' -> 'Venerable Herman of Solovki'."""
    return _OCCASION_HEAD.sub("", name)


def display_name(title: str) -> str:
    """A clean, consistent English name for lists:
    'Our Venerable Father Gall, Enlightener of Switzerland (640)' ->
    'Venerable Gall, Enlightener of Switzerland';
    'Repose of St Seraphim of Sarov' -> 'St Seraphim of Sarov';
    'Julian the Martyr' -> 'Martyr Julian'."""
    n = re.split(r";(?![^()]*\))", expand(title))[0]
    n = without_occasion(n)
    n = re.sub(r"\s*\((?:[^()]*\d[^()]*|date unknown)\)", "", n)          # years and calendar notes
    n = re.sub(r"\s*\((?:[A-Z][a-z]+\.? )?OC\)", "", n)
    n = re.sub(r"\s+", " ", n).strip(" ,.")
    for rx, rep in _HONORIFIC_RX:
        n = rx.sub(rep, n)
    m = re.match(r"^(.*?)\s+the\s+(?:Holy\s+)?(New[- ]Martyrs?|Martyrs?|Hieromartyrs?|Great-?martyrs?)\b(.*)$", n)
    if m and not re.match(r"^(?:Martyr|Hieromartyr|Great-martyr|New Martyr|St|Venerable|Righteous|"
                          r"(?:The )?(?:Synaxis|Commemoration))\b", n):
        title_word = m.group(2).replace("-", " ").title().replace("New Martyr", "New Martyr")
        n = f"{title_word} {m.group(1)}{m.group(3)}"
    n = re.sub(r"\s+,", ",", n)
    n = re.sub(r"\s+", " ", n).strip(" ,.")
    return n[:1].upper() + n[1:] if n else expand(title)


# ------------------------------------------------------------ core name

_LEAD = re.compile(
    r"^(?:(?:our|holy|the|venerables?|righteous|blessed|st|saint|saints|great|god-?bearing|"
    r"godbearing|most|new|hieromartyrs?|martyrs?|monk-?martyrs?|nun-?martyrs?|virgin-?martyrs?|"
    r"greatmartyrs?|great-?martyrs?|prophets?|prophetess|apostles?|evangelists?|hierarchs?|"
    r"(?:hiero-?)?confessors?|fathers?|mothers?|among|right-believing|great-?prince|prince|princess|pious|"
    r"passion-?bearers?|passionbearers?|equals?-to-the-apostles|monk|nun|abbot|abbess|elder|"
    r"wonderworkers?|protomartyr|forefather|myrrh-?bearer|and|praised|unmercenar\w*|physicians?|"
    r"glorious|illustrious|all-?(?:praised|laudable)|victory-?bearer|newly-revealed|first[\s-]+martyr|"
    r"wom[ae]n|virgins?|child(?:ren)?|archdeacon|martyrdom of|"
    r"(?:monastic|military|living|slain|martyred|crown prince|rulers|god-?seer|healer|wonderworking|fool[- ]for[- ]christ|"
    r"hermit|deacon-monk|hierodeacon|(?:arch|proto)?priest|protopresbyter|(?:hiero-?)?schema-?(?:monk|nun|abbot|abbess|bishop|igumen|"
    r"hegumen|archimandrite|hieromonk|metropolitan))(?=[\s-]+(?:and\s+)?(?-i:[A-Z]))|pope(?= (?:saint|st)\b)|"
    r"repose of|translation of the relics of|uncovering of the relics of|relics of|glorification of|burial of|"
    r"(?:removal|burning|incineration|return|transfer) of the (?:\w+ )?relics of|birth(?:day)? of|name day of|"
    r"nativity of (?=st nicholas)|slaying of|massacre of|"
    r"commemoration of|synaxis of|virgin[\s-]+martyrs?)\b[\s,/-]*)+",
    re.I,
)


def without_titles(name: str) -> str:
    """A title without the honorifics and the occasion it begins with: 'Translation of the Relics of
    Venerable Cyrus and John' -> 'Cyrus and John'."""
    return _LEAD.sub("", re.sub(r"\s+", " ", re.sub(r"\([^()]*\)", " ", expand(name))).strip()) or name


def core_name(name: str) -> str:
    """The person's name without honorifics, years or calendar notes:
    'Our Venerable Father Gall, Enlightener of Switzerland (640)' ->
    'Gall, Enlightener of Switzerland'."""
    n = expand(name)
    n = re.sub(r"\([^)]*\)", " ", n)
    n = n.split(";")[0]
    n = re.sub(r"\s+", " ", n).strip(" ,.")
    n = _LEAD.sub("", n)
    n = re.sub(r"\s+the\s+(?:holy\s+)?(?:new\s+)?(?:martyrs?)\s*$", "", n, flags=re.I)
    n = re.sub(r",?\s+(?:the\s+)?(?:martyrs?|great-?martyr)$", "", n, flags=re.I)
    n = re.sub(r"\s+,", ",", n)
    return n.strip(" ,.") or expand(name)


RELATION_TAIL = re.compile(
    r",?\s+(?:the\s+)?(?:father|mother|brother|sister|son|daughter|disciple|wife|husband|grandson|"
    r"granddaughter|nephew|niece|teacher|mentor) of\b.*$", re.I)


def match_core(name: str) -> str:
    """core_name without relational tails ('..., father of St Gregory'), for
    comparing two titles of the same day."""
    return RELATION_TAIL.sub("", core_name(name)).strip(" ,.")


def first_name(core: str) -> str:
    for tok in re.split(r"[\s,&]+", core):
        if tok and tok[0].isupper() and fold(tok) not in {"the", "and"}:
            return tok
    return core.split(" ")[0] if core else ""


def dedupe_key(name: str) -> str:
    """Key used to merge the same person commemorated on several dates."""
    c = core_name(name)
    c = fold(c)
    c = re.sub(r"[^a-z0-9 ]+", " ", c)
    c = re.sub(r"\b(the|of|and|in|at)\b", " ", c)
    c = re.sub(r"(ios|ius|os|us)\b", "us", c)
    return re.sub(r"\s+", " ", c).strip()


# ------------------------------------------------------------ kinds

_FEAST = re.compile(
    r"\b(Theophany|Nativity of (?:Christ|Our Lord|the Most-?Holy Theotokos|the Theotokos|St John|"
    r"the Forerunner)|Annunciation|Dormition|Transfiguration|Exaltation|Elevation of|Meeting of|"
    r"Entry of|Protection|Pokrov|Circumcision|Forefeast|Afterfeast|Leave-?taking|Eve of|"
    r"Synaxis of the Most-?Holy Theotokos|Conception (?:by|of)|Church New Year|Image of Christ|"
    r"Procession of|Founding of|(?:Finding|Uncovering) (?:of )?the Precious Cross|Placing of|Fall of Constantinople|"
    r"Ecumenical Council|Veneration of the Magi|Flight into Egypt|Shepherds who saw|Beheading of|"
    r"(?:Honorable|Precious) Head|Head of (?:St|Saint) John|Precious Robe|Sign of the Precious Cross|Lifegiving Cross|"
    r"Holy Sepulchre|Resurrection|Pentecost|Ascension|Robe of|Sash of|Belt of|Veil of|"
    r"Great Canon|Akathist|Royal Hours|Memorial Saturday|Triodion|Great Fast|All Saints|"
    r"Holy Spirit|Life-?Giving Spring|Miracle|Apparition|Earthquake|canonization)\b",
    re.I,
)
_ICON = re.compile(r"\bIcons?\b|^(?:The )?(?:(?:Most[- ]Holy )?(?:Lady )?(?:Theotokos|Panagia)|Our Lady)\b", re.I)
_ANGEL = re.compile(r"\b(Archangels?|Bodiless Powers|Angels)\b(?! (?:Monastery|Convent|Skete|Church))", re.I)
# a title that begins as a saint's does: it names a saint, though his monastery be the Annunciation's, his council the
# third ecumenical one or his confession 'for the holy icons' sake'
_SAINT_FIRST = re.compile(
    r"(?i)^(?:(?:the|our|most|new|holy|great|virgin|monk|nun|child|right-believing)[- ]+)*"
    r"(?:sts?|saints?|venerables?|blessed|righteous|(?:hiero|proto|great|virgin|monk|nun)?-?martyrs?|"
    r"(?:hiero-?)?confessors?|hierarchs?|passion-bearers?)\b")
# ... as does what is told of one: 'Repose of Our Holy Father John of Kronstadt', but not 'Repose of Metropolitan John
# (Snychev) of St Petersburg'
_SAINTLY = re.compile(r"(?i)^(?:(?:the|our|most|new|great)[- ]+)*(?:holy|sts?|saints?|venerables?|blessed|righteous|"
                      r"(?:hiero|proto|great)?-?martyrs?|apostles?|prophets?|hierarchs?)\b")
# remembered, but not glorified, though their lines do not say so
_REMEMBERED = re.compile(r"\b(?:Bishop Nestor \((?:Zakkis|Zass)\)|José Muñoz Cortés|Paul \(?de Ballester-Convallier)")
_MEMORIAL_HEAD = re.compile(r"^(Repose of|Slaying of|Death of|Commemoration of (?:execution of|an?\b|(?=[A-Z]))|What Happened to)"
                            r"\s*(.*)$")
# a day of a church, a country or an event, not of a saint
_EVENT = re.compile(
    r"^(?:(?:The|Second|Re-?)\s*)?(?:Consecration|Dedication|Inauguration|Foundation|Restoration|Proclamation|Deposition|"
    r"Election|Narration|Entrance|Veneration|Begin(?:ning)?|Renewal|Presanctified|Sunday) |"
    r"^(?:The |(?:Second|Third) Day of the )?Feast (?:of|to) |"
    r"^The (?:Nativity|Adoration|Holy Synod|Anastenaria)\b|^(?:The )?Appearance of (?:Apostle|the (?!Archangel))|"
    r"^(?:The )?Baptism of |^\w+ Independence Day\b|^Translation of the relics and \w+ of |"
    r"^(?:The )?(?:narrative|opening of the gates)\b|^(?:Traditionally|Ukaz)\b|"
    r"^'?Translation of (?:the [\"“]?(?:True Cross|Image)|a Particle)|"
    r"^Commemoration of (?:the )?(?:(?:first|great|miraculous|pious) )?(?:deliverance|(?:re-)?consecration|dedication|"
    r"ordination|church|thyranoixia|fall(?:ing)?|fire|siege|appearance|reunion|beginning|victory|martyrdom by|"
    r"shepherds|all Orthodox)\b|"
    r"^(?:The )?Synaxis of (?:the )?(?:Churche?s?\b|Shrine|(?:Most[- ]Holy )?(?:Lady )?(?:Theotokos|Panagia|Mother of God))",
    re.I)
_PLURAL = re.compile(
    r"\b(Martyrs|\w+-martyrs|Fathers|Saints|Apostles|Youths|Maccabees|Hierarchs|Startsi|Monk-?martyrs|Women|"
    r"Mothers|Virgins|Infants|Children|Brothers|Brethren|Companions|Unmercenaries|Elders|Innocents|"
    r"Hieromartyrs|(?:Hiero-?)?[Cc]onfessors|Venerables|Righteous Ones|Prophets|Forefathers|Monks|Nuns|sons|daughters|Family|"
    r"those)\b|\bthe [A-Z]\w+ brothers\b|\b(?:Venerable|Holy) saints\b|\bnew martyrs\b"
)
_THEIR_OFFICE = re.compile(r", (?:Priests|Archpriests|Presbyters|Deacons|Abbots|Bishops|Archbishops|Metropolitans|Patriarchs)\b")
# many without their names: 'Holy 6 martyrs of Bizin', 'Commemoration of the Desert-dwellers of the Roslavl Forests'
_MANY = re.compile(
    r"(?i)^(?:(?:commemoration|martyrdom|synaxis) of )?(?:(?:the|all|holy|new|venerable|righteous|fellow|lay|women|"
    r"\d[\d,]*|two|three|four|five|six|seven|eight|nine|ten|forty|seventy|hundred|thousand|and|optina) )*"
    r"(?:(?:[\w-]+-|proto)?martyrs|ascetics|disciples|monastics|monks|clergy|senators|sinaites|host|[\w-]+-(?:dwellers|hermits))\b")
_NUMBER = re.compile(
    r"\b(Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten|Eleven|Twelve|Thirteen|Fourteen|Fifteen|"
    r"Twenty|Thirty|Forty|Fifty|Sixty|Seventy|Hundred|Thousand|\d{2,})\b"
)


# 'from 657 to 672', 'in c. 450' (not 'about 300 others'), 'of Seven Lakes Monastery', 'Abbot of 188 monks'
_SPAN = re.compile(r"\b(?:from|in|to|till|until|since|c\.?|circa|about)\s+(?:c\.?\s*)?\d{3,4}"
                   r"(?:\s*[-–]\s*\d{2,4})?(?![\d,]*\d|\s+(?!onwards\b)[a-z]*s\b)|\b\d{3,4}\s*[-–]\s*\d{3,4}\b(?! others)|"
                   r"\bof (?:Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten|Twelve) (?=(?!Martyrs|Saints|Fathers|Youths)[A-Z])|"
                   r"\b(?:[Aa]bbot|[Aa]bbess) of (?:some )?\d+ (?:monks|nuns)\b|\bthose in prison\b")


# one saint of two places: 'New Martyr Athanasius of Attalia and Smyrna'
_ONE = re.compile(r"(?:New |Holy |Our |Great[ -]|Virgin[ -]|Monk-|Nun-|Venerable[ -])*(?:St|Saint|Venerable|(?:Hierom|Protom|M)artyr|martyr|"
                  r"Blessed|Righteous|Pope)\b(?! (?:and|&)\b)")
_OCCASION = re.compile(r"^(?:Repose|Translation|Uncovering|Finding|Glorification|Transfer|Return|Opening|Burial)\b[^,;]*? of "
                       r"(?:the )?(?=" + _ONE.pattern + ")")
_NO_TITLE = r"(?!(?:[Rr]elics|Sts?|Saints?|(?:Hierom|M)artyrs?|Venerable|Apostles?|Prophet|Righteous|Blessed)\b)"
# ('Paul of Thebes and John Calabytes' are two)
_NO_NAME = (r"(?!(?:Abraham|Alexander|Alexis|Andrew|Anna|Anthony|Arsenius|Athanasius|Barsimos|Basil|Benjamin|Cosmas|Constantine|"
            r"Cyril|Cyprian|Damian|Daniel|David|Demetrius|Elias|Ephraim|Euthymius|Gabriel|George|Germanus|Gregory|Helen|Herman|"
            r"Hilarion|Ignatius|Isaac|Jacob|James|Joasaph|John|Joseph|Julian|Lawrence|Leontius|Luke|Macarius|Mark|Mary|Maximus|"
            r"Michael|Moses|Nestor|Nicholas|Nicodemus|Paul|Peter|Philip|Romanus|Sabbas|Samuel|Sergius|Silas|Simeon|Simon|"
            r"Sophia|Stephen|Symeon|Thecla|Theodore|Theodosius|Theophilus|Thomas|Timothy|Titus|Zeno|Zosima)\b)")
_TWO_PLACES = re.compile(r"(\b(?:of|in|at|near|from) (?:the |Mount |Mt\.? )?" + _NO_TITLE + r"[A-Z][^,;&()]*?(?: \([^()]*\))?) and "
                         r"(?=(?:the |Mount |Mt\.? )?" + _NO_TITLE + _NO_NAME + "[A-Z])")


# one saint of two titles: 'Agapitus the Confessor and Wonderworker'
_AND_TITLE = re.compile(r"\s+and\s+(?:the\s+)?(?:Wonderworker|Confessor|Hieromartyr|Martyr|(?:Arch)?bishop|Abbot|Abbess|Founder|"
                        r"Enlightener|Hermit|Recluse|Ascetic|Monk|Stylite|Hymnographer|Presbyter|Deacon|Fool[- ]for[- ]Christ)"
                        r"(?=\s*(?:$|[,;(]|(?:of|in|at)\b))|(?<=\bEmpress) and Wonderworker\b", re.I)


# two people, each with a title: 'New Hieromartyr Michael Chekhranov, Archpriest and Martyr Irina Chekhranova'
_AND_ANOTHER = re.compile(
    r"\w (?:\([^()]*\) )?(?:and|(?<=[a-z],) ?and) (?:(?:his|her) (?:son|daughter|brother|sister|wife|mother|father) )?"
    r"(?:(?:[Nn]ew |[Hh]oly )?(?:[Hh]iero|[Vv]irgin[- ]?|[Mm]onk-|[Gg]reat[- ]?|[Pp]roto)?[Mm]artyr|Saint|St\.?|Venerable) "
    r"(?!(?:Arch)?(?:[Bb]ishop|[Aa]bbot|[Pp]riest|[Dd]eacon)\b)[A-Z][a-z]+(?!\w|['\u2019]s)|"
    r"\w, (?:New )?(?:Hiero|Virgin[- ]?)?Martyr (?!(?:Arch)?(?:[Bb]ishop|[Aa]bbot|[Pp]riest|[Dd]eacon)\b)[A-Z]\w+ [A-Z]\w+")


def _strip_singular_plurals(n: str) -> str:
    n = re.sub(r"\bamong the Saints\b", "", n, flags=re.I)
    n = re.sub(r"\bEquals?[- ]to[- ](?:the[- ])?Apostles\b", "", n, flags=re.I)
    n = re.sub(r"\b(?:one )?of the '?(?:Seventy|Twelve|70|12)(?: Apostles| Minor Prophets)?\b", "", n, flags=re.I)
    n = re.sub(r"\bApostles? to\b[^,]*|\bone of the Apostles of\b", "", n, flags=re.I)
    n = re.sub(r"\bbrother of (?:St|the Lord|Saint)[^,]*", "", n, flags=re.I)
    n = re.sub(r"\b(?:and )?one of the \d+ (?:\w+[- ]?)?(?:Fathers|Martyrs)\b", "", n, flags=re.I)
    return n


# John the Baptist, however a calendar says it: 'the Holy Prophet, Forerunner and Baptist of the Lord, John'
_FORERUNNER = re.compile(
    r"(?i)\b(?:prophet,? )?(?:and )?(?:the )?(?:forerunner(?:,? and (?:the )?baptist)?|baptist)"
    r"(?: of (?:the )?(?:lord|christ))?,? (?:saint )?john\b(?: the (?:forerunner|baptist)(?: and (?:forerunner|baptist))?)?|"
    r"\bjohn the (?:baptist|forerunner)(?: and (?:forerunner|baptist))?\b")
# 'Synaxis of All Saints of Karelia' (that of All Saints is a feast)
_SYNAXIS_OF_SAINTS = re.compile(r"(?i)^(?:the )?synaxis of (?:the |all )*saints (?:of|in|who)\b")
# 'Synaxis of St John the Baptist' is his own day, 'Synaxis of the Saints of Ryazan' that of many
_SYNAXIS_OF_ONE = re.compile(
    r"(?i)^(?:the )?synaxis of (?:the )?(?=(?:(?:holy|glorious|illustrious|great|new|and),? )*(?:saint|st|venerable|(?:hiero|proto)?"
    r"martyr|great-martyr|prophet|apostle|righteous|blessed)\b)")


def the_forerunner(title: str) -> str:
    """A title with John the Baptist named one way in all."""
    return _FORERUNNER.sub("Prophet John the Forerunner", title)


# 'St Emilia, mother of Sts Macrina, Basil the Great and Gregory of Nyssa' is one saint ('... and those with her' are more)
_RELATIVES = re.compile(r",?\s+(?:(?:the|an?)\s+)?(?:mother|father|sister|brother|daughter|son|wife|disciple) of\b"
                        r"(?!.*\bwith (?:him|her|them)\b).*$")


def classify_kind(name: str) -> str:
    n = the_forerunner(expand(name)).replace(" & ", " and ")
    if _SYNAXIS_OF_ONE.search(n) and classify_kind(rest := _SYNAXIS_OF_ONE.sub("", n)) == "saint" \
            and first_name(core_name(rest)):
        return "saint"
    m = _MEMORIAL_HEAD.match(n)
    if m and not _SAINTLY.match(m.group(2)) or _REMEMBERED.search(n):
        return "memorial"
    if _SYNAXIS_OF_SAINTS.match(n) or _MANY.match(n):
        return "group"
    if _ICON.search(re.sub(r"(?i)\bthe holy icons\b", "", n)):
        return "icon"
    if _ANGEL.search(n) and not re.search(r"\bof\s+St\b|^Consecration\b", n):
        return "angel"
    if _EVENT.search(n) or (_FEAST.search(expand(name)) and not _SAINT_FIRST.match(n) and (
            not re.search(r"^(Repose|Translation|Uncovering|Glorification)", n) or "Precious Cross" in n)):
        return "feast"
    body = re.sub(r'\([^)]*\)|"[^"]*"', " ", _strip_singular_plurals(n))      # St Lazarus "Of the Four Days"
    if one := _ONE.match(_OCCASION.sub("", body)):
        body = _RELATIVES.sub("", _SPAN.sub(" ", body))     # 'Saint Vitalian, Pope of Rome from 657 to 672'
    if _PLURAL.search(body) or _NUMBER.search(body) or n.lower().startswith("synaxis of") \
            or (not one and _THEIR_OFFICE.search(body)) \
            or (m := _AND_ANOTHER.search(body)) and re.search(r"[A-Z]", _LEAD.sub("", body[:m.start() + 1])):
        return "group"
    n = _AND_TITLE.sub("", n)
    core = core_name(_TWO_PLACES.sub(r"\1, ", n) if one else n)
    head = _name_head(core)
    if re.search(r"\band\b\s*(?:his|her|their|St |Saint )?[A-Z]", head) or re.search(r",\s*[A-Z]\w+\s*,", head + ",") \
            or _THREE_NAMES.match(core):
        return "group"
    return "saint"


_TITLE_WORDS = (r"(?:first|the|bishop|archbishop|metropolitan|patriarch|patriarchs|pope|enlightener|founder|"
                r"abbot|abbess|wonderworker|wonderworkers|missionary|prince|princess|king|queen|emperor|"
                r"monk|nun|hermit|ascetic|presbyter|priest|deacon|apostle|equal|confessor|martyr|"
                r"protopresbyter|archpriest|hieromonk|archimandrite|elder|fool|tsar|grand|holy|"
                r"recluse|teacher|evangelist|healer|disciple|brother|sister|mother|father|son|daughter|"
                r"wife|husband|enlighteners|illuminator|abp|metr|patr|catholicos|exarch|hegumen|patrician|igumen(?:ia)?)\b")
# 'Raphael, Nicholas, Irene, & Olympias of Mytilene', but not 'Markianos, Priest and Oikonomos of the Great Church'
_THREE_NAMES = re.compile(rf"[A-Z]\w+(?:(?:, (?!(?i:{_TITLE_WORDS}))[A-Z]\w+)+,? and (?!(?i:{_TITLE_WORDS}))[A-Z]\w+\b|"
                          rf"(?:, (?!(?i:{_TITLE_WORDS}))[A-Z]\w+(?=,|$)){{3}})")


def _name_head(core: str) -> str:
    """The personal-name part of a core name: everything before the first
    comma that introduces a title ('Willibrord, first Bishop of ...')."""
    m = re.search(r",\s*(?=" + _TITLE_WORDS + r"|[a-z])", core, flags=re.I)
    return core[: m.start()] if m else core


# ------------------------------------------------------------ categories

_CATS: list[tuple[str, str]] = [
    ("Apostle", r"\bApostles?\b|of the Seventy|Evangelist|First[- ]Called"),
    ("Equal-to-the-Apostles", r"Equals?[- ]to[- ](?:the[- ])?Apostles|Apostles? to\b|Enlightener|Illuminator"),
    ("Prophet", r"\bProphet|Forefather|Forerunner|\bBaptist\b|Prophetess"),
    ("Hieromartyr", r"Hieromartyr|Priest-?martyr"),
    ("Great-martyr", r"Great-?\s?martyr|Greatmartyr"),
    ("New Martyr", r"New\s+(?:Hiero)?[Mm]artyr|Neomartyr|New Martyrs"),
    ("Martyr", r"[Mm]artyr|Passion"),
    ("Monastic", r"\bVen\b|Venerable|\bMonk|\bNun\b|Abbot|Abbess|Hermit|Ascetic|Hesychast|Recluse|"
                 r"Anchorite|Hieromonk|Archimandrite|\bElder|Starets|Startsi|Gerontissa|Stylite|"
                 r"Sabbaite|Studite|Caves|Kalyvites|Kavsokalybites|Desert|Monastery|Lavra"),
    ("Hierarch", r"Bishop|Archbishop|Metropolitan|Patriarch|\bPope\b|Hierarch|Catholicos|Primate|\bAbp\b"),
    ("Confessor", r"Confessor"),
    ("Righteous", r"Righteous"),
    ("Royal", r"\bPrince|Princess|\bKing\b|\bQueen|Emperor|Empress|\bTsar|Tsaritsa|Grand Duke|"
              r"Grand Duchess|Right-believing|\bDuke\b|Royal"),
    ("Passion-bearer", r"Passion-?\s?bearer|Passionbearer"),
    ("Fool-for-Christ", r"Fool[- ]for[- ]Christ|\bthe Fool\b|\bSalos\b"),
    ("Unmercenary Healer", r"Unmercenar|Healer|Physician|Anargyr"),
    ("Wonderworker", r"Wonder-?worker|Wonderworking|Thaumaturg"),
    ("Myrrh-bearer", r"Myrrh-?\s?bear"),
    ("Theologian & Hymnographer", r"Theologian|Philosopher|Hymnographer|Psalti|Melodist|Teacher of"),
    ("Virgin", r"\bVirgin\b|Virgin-?martyr"),
    ("Soldier", r"Soldier|Centurion|Warrior|Stratelates|\bTyro\b|Recruit|\bGeneral\b|Commander|Victorybearer"),
    ("Old Testament", r"Maccabees|Forefather|\bProphet\b(?! of)|Righteous (?:Job|Noah|Abraham|Joseph|Anna|Joachim)"),
]
_CATS_RX = [(c, re.compile(rx)) for c, rx in _CATS]

CATEGORIES = [c for c, _ in _CATS] + ["Western (pre-Schism)", "Angel", "Feast / Event", "Icon", "Memorial"]


def categories_for(text: str, kind: str) -> list[str]:
    t = expand(text)
    out = [c for c, rx in _CATS_RX if rx.search(t)]
    if kind == "angel":
        out = ["Angel"]
    elif kind == "feast":
        out.append("Feast / Event")
    elif kind == "icon":
        out = ["Icon"]
    elif kind == "memorial":
        out.append("Memorial")
    return list(dict.fromkeys(out))


# ------------------------------------------------------------ gender

FEMALE_NAMES = set("""
agape agatha agathonica agathoclia agnes agrippina akilina alexandra anastasia anfisa anna anne
anthousa anthusa anysia apollinaria apphia ariadne athanasia audrey avdotya barbara basilissa
bathild blandina brigid candida cassia cassiane catherine cecilia charitina christina chrysanthe
claudia clotilde cyriaca domnica domnina dorothea drosida ebba edith elisabeth elizabeth elisaveta
elpis euphemia euphrosyne eupraxia eudocia eudoxia eugenia euthalia evanthia evdokia ekaterina
fausta febronia fevronia felicity frideswide galina genevieve glykeria gavrilia golinduc helen helena
hilda hripsime ia inna irene irina joanna julia juliana julitta justina kalliniki kassiani kira
kyranna larissa leonida lucia lucy ludmila lyudmila lydia macrina manefa margaret maria mariamne
marina martha mary matrona maura mavra melania melitina menodora metrodora mildred monica natalia
natalie nadezhda nina non nonna nymphodora olga olympias osyth paraskeva paraskevi pelagia perpetua
philonilla philothea philothei photini pistis poplia pulcheria radegund rimma rufina sabina salome
scholastica sebastiane seraphima solomonia sophia susanna tabitha tamar tatiana thais thekla thecla
theodora theodosia theodote theophano thomais thomaida valentina valeria vassilisa varvara vera
walburga winifred withburga xenia zenaida zenais zinaida zoe juliania iuliania matrena evpraksia
tatyana sofia anisia ksenia akulina alypia anastasiya antonina eulampia fotinia golindukha
herais irais mastridia matrona melitina mariam marianne mavra photina potamiaena raisa
thomaid tryphaina tryphosa ulyana vassa vasilissa wenna zlata elizaveta evgenia eupraksia
kseniya lyubov nadezhda angelina elena elisabeta ekaterini kyriake kyriaki domna ia julitta
sarah sara rebecca rebekah
adelindis alkelda almedha alruna apronia argyra argyre asteria attracta augustina aurelia ava bassa benedicta benildis bertha
bilihildis blondina calodote carissima cercyra charita chryse cocca concessa damaris domitilla drosis elesa emerentiana
ermelinda ethelina eudokia euphrasia euphrosine exuperantia foila galactia grace grata hademunda hiltrude iduberga ita
jefimija jonilla kali kewe kyra lea leontini leptina liberata magdalena malfetha martina mazota merewenna nike olimpia
olimpiada oliva olympiodora oraiozela parthagape parthena pasha pashenka petronia pharaildis philomena photine plautilla
prisca rachildis rafaela restituta rotrudis sebastiana syra tarsicia thea theneva theodota theoktista theolepte theotima
ulphia veneranda verena victoria wiborada zenia zina
""".split())

_FEMALE_WORDS = re.compile(
    r"\b(Virgin|Mother|Nun|Abbess|Empress|Queen|Princess|Tsaritsa|Duchess|Grand Duchess|Myrrh-?bearer|"
    r"Deaconess|Wife|Daughter|Prophetess|Eldress|Gerontissa|Matron|Woman|Women|Martyress|Widow|"
    r"Nun-?martyr|Virgin-?martyr|Hegumenia|Schema-?nun|Girl|Female|Maiden|Foundress|Anchoress|Hermitess|Sister of)\b",
    re.I,
)
# 'Joshua, son of Nun', 'chaplain of Queen Bertha', 'martyred by women with knitting needles': another's
OF_A_WOMAN = re.compile(r"(?i)\b(?:of|by|to) (?:the )?(?:holy |saintly )*(?:nun|queen|empress|princess|abbess|women)\b|"
                         r"\bof the Most-?Holy Theotokos\b|\bMother of God\b")
# 'Blessed Augustine, bishop of Hippo, and his mother Monica', 'Martyr Jonilla and her infant son Turbo'
_WITH_KIN = re.compile(r"(?:,| and| with) (?:with )?(his|him|her)\b")
_MANS_RANK = re.compile(r"(?i)\b(?:hieromartyr|(?:arch|chor)?bishop|metropolitan|patriarch|pope|(?:arch|proto)?priest|(?:proto)?presbyter|"
                        r"(?:arch|proto|hiero)?deacon|hieromonk|archimandrite|abbot|h?[ei]gumen|monk(?:-?martyr)?|king|emperor|prince|soldier|"
                        r"eunuch|chaplain|\w+wulf|\w+os the myrrh-?bearer)\b(?!['\u2019-])")


def gender_guess(name: str, kind: str) -> str:
    if kind == "angel":
        return "N/A"
    if kind in ("feast", "icon"):
        return "N/A"
    if kind == "group":
        return "Group"
    n = OF_A_WOMAN.sub("", expand(name))
    if is_man(n):
        return "Male"
    with_kin = _WITH_KIN.search(n)
    if with_kin and with_kin[1] == "her" or _FEMALE_WORDS.search(n) or fold(first_name(core_name(n))) in FEMALE_NAMES:
        return "Female"
    return "Male"


def is_man(name: str) -> bool:
    """Does a saint's name say that he is a man: whose mother or wife is with him, or that he was a bishop?"""
    n = expand(name)
    with_kin = _WITH_KIN.search(n)
    if with_kin:
        return with_kin[1] != "her"
    who = re.split(r",| of | in | at ", n)
    rank = _MANS_RANK.search(who[0]) or len(who) > 1 and _MANS_RANK.match(who[1].strip())
    if not rank or re.search(r"(?i)\bwoman\b", n):
        return False                                # 'New Hieromartyr Olga': so they call a woman now and then
    return rank[0].lower() != "hieromartyr" or fold(first_name(core_name(n))) not in FEMALE_NAMES


# ------------------------------------------------------------ centuries

_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "M": 1000}


def roman_to_int(s: str) -> int | None:
    s = s.strip().upper()
    if not s or any(c not in _ROMAN for c in s):
        return None
    total, prev = 0, 0
    for c in reversed(s):
        v = _ROMAN[c]
        total = total - v if v < prev else total + v
        prev = max(prev, v)
    return total


def year_to_century(year: int) -> int:
    if year > 0:
        return (year - 1) // 100 + 1
    return -((-year - 1) // 100 + 1)


def century_label(c: int | None) -> str:
    if c is None:
        return "Unknown"
    n = abs(c)
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf} century" + (" BC" if c < 0 else "")


_WORD_CENT = {
    "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
    "eighth": 8, "ninth": 9, "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13,
    "fourteenth": 14, "fifteenth": 15, "sixteenth": 16, "seventeenth": 17, "eighteenth": 18,
    "nineteenth": 19, "twentieth": 20, "twenty-first": 21,
}

# Rulers often named in the lives -> the century of their persecution/reign.
_RULERS: list[tuple[str, int]] = [
    (r"Nero\b", 1), (r"Domitian", 1), (r"Vespasian", 1), (r"Herod\b", 1), (r"Pontius Pilate", 1),
    (r"Trajan", 2), (r"Hadrian", 2), (r"Antoninus Pius", 2), (r"Marcus Aurelius", 2),
    (r"Septimius Severus", 3), (r"Decius", 3), (r"Valerian\b", 3), (r"Aurelian", 3),
    (r"Diocletian", 4), (r"Maximian", 4), (r"Galerius", 4), (r"Licinius", 4), (r"Maximinus", 4),
    (r"Julian the Apostate", 4), (r"Constantine the Great", 4), (r"Valens\b", 4),
    (r"Theodosius the Younger", 5), (r"Attila", 5), (r"Justinian", 6), (r"Heraclius", 7),
    (r"Leo the Isaurian", 8), (r"Constantine Copronymus", 8), (r"Copronymus", 8),
    (r"Leo the Armenian", 9), (r"Theophilus the Iconoclast", 9), (r"Mongol", 13), (r"Batu\b", 13),
    (r"Ottoman|the Turks", 16), (r"Bolshevik|Soviet", 20),
]
_RULERS_RX = [(re.compile(rx), c) for rx, c in _RULERS]

_BC = r"(B\.?\s?C\b\.?)?"
_YEAR_PAREN = re.compile(
    r"\((?:[^()]*?\b)?(?:c\.|ca\.|ok\.|about|†)?\s*(\d{2,4})(?:\s*[-–]\s*(\d{2,4}))?\s*" + _BC + r"\s*\)"
)
_CENT_PAREN = re.compile(
    r"\(\s*(?:c\.|ca\.)?\s*(\d{1,2})(?:st|nd|rd|th)\s*(?:[-–]\s*(\d{1,2})(?:st|nd|rd|th))?\s*c(?:entur(?:y|ies)|\.)?\s*"
    + _BC, re.I,
)
_ROMAN_PAREN = re.compile(r"\(\s*(?:ок\.\s*)?([IVXL]{1,6})(?:\s*[-–]\s*([IVXL]{1,6}))?\s*\)")


def year_from_title(title: str) -> int | None:
    """The last plain year in a title's parentheses (usually the repose)."""
    best = None
    for m in _YEAR_PAREN.finditer(title or ""):
        y = int(m.group(2) or m.group(1))
        if m.group(3):
            y = -y
        if -6000 < y <= 2100 and y != 0 and abs(y) >= 30:
            best = y
    return best


def century_from_title(title: str) -> int | None:
    """Century from a calendar title's parentheses: '(640)', '(6th c.)',
    '(168 BC)', '(9th century BC)', '(XV)', '(ок. 320)'."""
    t = title or ""
    m = _CENT_PAREN.search(t)
    if m:
        c = int(m.group(2) or m.group(1))
        return -c if m.group(3) else c
    best = None
    for m in _YEAR_PAREN.finditer(t):
        y = int(m.group(2) or m.group(1))
        if m.group(3):
            y = -y
        if -6000 < y <= 2100 and y != 0:
            best = y  # last parenthesised year is usually the repose
    if best is not None:
        return year_to_century(best)
    m = _ROMAN_PAREN.search(t)
    if m:
        v = roman_to_int(m.group(2) or m.group(1))
        if v and v <= 21:
            return v
    return None


_DEATH_YEAR = re.compile(
    r"\b(?:died|reposed|repose|martyred|suffered|beheaded|fell asleep|slain|killed|executed|shot|"
    r"departed|was crucified|was burned|was drowned)\b[^.]{0,40}?\b(?:in|about|around|c\.)\s+"
    r"(?:the year\s+)?(\d{3,4})\b",
    re.I,
)
_IN_YEAR = re.compile(r"\b(?:in|by|around|about|until|from)\s+(?:the year\s+)?(\d{3,4})\b")
_NUM_CENT = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)[- ]century\b(?:\s+(BC|B\.C\.))?", re.I)
_WORD_CENT_RX = re.compile(r"\b(" + "|".join(_WORD_CENT) + r")[- ]century\b(?:\s+(BC|B\.C\.))?", re.I)


_THEN_BC = re.compile(r"(?:\s*(?:to|and|or|[-–])\s*(\d{2,4}))?\s*(?:years\s+)?(?:B\.?\s?C\b|before Christ)")


def _century_of(year: re.Match, text: str) -> int | None:
    """The century of a year a text gives, before Christ where it says so ('from 613 to 583 BC')."""
    y, bc = int(year.group(1)), _THEN_BC.match(text, year.end())
    if bc:
        return year_to_century(-int(bc.group(1) or y)) if y else None
    return year_to_century(y) if 30 <= y <= 2100 else None


def century_from_text(text: str) -> int | None:
    """Best-effort century from a narrative life."""
    if not text:
        return None
    m = _DEATH_YEAR.search(text)
    if m and (c := _century_of(m, text)):
        return c
    m = _NUM_CENT.search(text)
    if m:
        c = int(m.group(1))
        return -c if m.group(2) else c
    m = _WORD_CENT_RX.search(text)
    if m:
        c = _WORD_CENT[m.group(1).lower()]
        return -c if m.group(2) else c
    for rx, c in _RULERS_RX:
        if rx.search(text):
            return c
    for m in _IN_YEAR.finditer(text):
        if c := _century_of(m, text):
            return c
    return None


# ------------------------------------------------------------ countries

HOLY_LAND = "Israel/Palestine"

_GAZ: dict[str, str] = {}


def _g(country: str, places: str) -> None:
    for p in places.replace("\n", "").split("|"):
        p = p.strip()
        if p:
            _GAZ[p] = country


_g("Turkey", """Cappadocia|Cappadocian|Constantinople|Constantinopolitan|Byzantium|Nicomedia|Nicaea|Ephesus|Smyrna|
Antioch|Pergamus|Pergamum|Pergamon|Cyzicus|Myra|Lycia|Galatia|Ancyra|Pontus|Trebizond|Trapezund|Sebaste|
Iconium|Amasea|Amaseia|Chalcedon|Bithynia|Phrygia|Cilicia|Tarsus|Isauria|Pisidia|Pamphylia|Melitene|
Edessa|Nisibis|Amorium|Ammoria|Caesarea in Cappadocia|Caesarea of Cappadocia|Nyssa|Nazianzus|Sinope|
Comana|Hierapolis|Laodicea|Philadelphia|Sardis|Thyatira|Colossae|Miletus|Halicarnassus|Prusa|Bursa|
Olympus|Mount Olympus in Bithynia|Germia|Synnada|Lystra|Derbe|Attalia|Perge|Side|Anazarbus|Aegae|
Seleucia|Sozopolis|Mysia|Lydia|Caria|Paphlagonia|Asia Minor|Dorostolum|Adrianople|Galatians|
Lampsacus|Kyzikos|Proconnesus|Prinkipo|Princes Islands|Chalcedonian|Hellespont|Thrace|Heraclea|Perinthus""")
_g("Greece", """Athens|Athenian|Thessalonica|Thessaloniki|Thessalonian|Corinth|Patras|Larissa|Ioannina|Athos|
Mount Athos|Holy Mountain|Chios|Lesbos|Mytilene|Aegina|Euboea|Philippi|Macedonia|Iveron|Vatopedi|
Lemnos|Rhodes|Corfu|Kerkyra|Zakynthos|Kefalonia|Cephalonia|Patmos|Peloponnese|Hydra|Naxos|Crete|Cretan|
Gortyna|Knossos|Cyzikos|Andros|Methymna|Androusa|Messenia|Thebes in Boeotia|Thera|Santorini|Kalymnos|Paros|
Mani|Epirus|Arta|Kastoria|Veroia|Berea|Berrhoea|Meteora|Pelagonia|Megara|Sparta|Elassona|Thessaly|
Aetolia|Mesolongion|Missolonghi|Agathonos|Pegas|Raithu of Greece|Lesvos|Sporades|Samos|Skiathos|Kos|
Hellas|Greek""")
_g("Egypt", """Alexandria|Alexandrian|Egypt|Egyptian|Thebaid|Nitria|Scetis|Scete|Sinai|Mount Sinai|Raithu|
Pelusium|Memphis|Oxyrhynchus|Tabennisi|Pachomian|Antinoe|Hermopolis|Lycopolis|Canopus|Babylon of Egypt|
Arsinoe|Panopolis|Cellia|Pispir|Clysma|Faiyum|Nile""")
_g(HOLY_LAND, """Jerusalem|Palestine|Palestinian|Gaza|Bethlehem|Judea|Judaea|Galilee|Nazareth|Jordan River|
Jericho|Caesarea of Palestine|Caesarea in Palestine|Caesarea Maritima|Samaria|Lydda|Joppa|Jaffa|Emmaus|
Mount Tabor|Hebron|Sebastia|Ascalon|Eleutheropolis|Jamnia|Lavra of St Sabbas|Mar Saba|Choziba|Hozeva|
Sabbaite|Holy Land|Ptolemais|Acre|Bethany|Capernaum|Cana|Tiberias|Diospolis|Scythopolis|Bethsaida""")
_g("Syria", """Damascus|Syria|Syrian|Emesa|Homs|Apamea|Hierapolis in Syria|Aleppo|Beroea in Syria|
Antaradus|Bostra|Hauran|Palmyra|Chalcis|Cyrrhus|Zeugma|Laodicea in Syria|Maarrat|Qinnasrin|Telanissos""")
_g("Lebanon", "Lebanon|Tyre|Sidon|Berytus|Beirut|Heliopolis|Baalbek|Byblos|Tripoli of Syria|Hamatoura|Phoenicia")
_g("Iraq", "Mesopotamia|Babylon|Babylonian|Nineveh|Seleucia-Ctesiphon|Ctesiphon|Mosul|Arbela|Kirkuk|Assyria")
_g("Iran", "Persia|Persian|Susa|Ecbatana|Hamadan|Media")
_g("Armenia", "Armenia|Armenian|Etchmiadzin|Vagharshapat")
_g("Georgia", "Georgia|Georgian|Iberia|Iberian|Tbilisi|Tiflis|Mtskheta|Kartli|Kakheti|Gelati|Svaneti|Imereti")
_g("Cyprus", "Cyprus|Cypriot|Salamis|Kition|Citium|Nicosia|Leucosia|Tamassos|Cyrenia|Kyrenia|Paphos|Trimythous|Trimythus|Larnaca|Kykkos")
_g("Italy", """Rome|Roman|Milan|Ravenna|Sicily|Sicilian|Lombardy|Italy|Italian|Nola|Naples|Aquileia|Catania|
Syracuse|Taormina|Calabria|Bari|Lentini|Tauromenium|Verona|Turin|Brescia|Capua|Benevento|Spoleto|Ostia|Sardinia""")
_g("France", """Gaul|Gallic|Lyons|Lyon|Lugdunum|Vienne|Tours|Marseilles|Marseille|Paris|Parisian|Arles|France|French|
Poitiers|Auxerre|Lerins|Orleans|Autun|Reims|Rouen|Brittany|Sark""")
_g("Spain", "Spain|Hispania|Seville|Cordoba|Toledo|Saragossa|Zaragoza|Tarragona|Spanish|Iberian Peninsula|Merida")
_g("Portugal", "Portugal|Braga|Lusitania")
_g("Ireland", "Ireland|Irish|Glendalough|Armagh|Kildare|Clonmacnoise|Aghaboe|Bangor|Clonard|Derry|Down")
_g("United Kingdom", """Britain|British|England|English|Canterbury|Lindisfarne|Northumbria|Wales|Welsh|Iona|Scotland|
Scottish|York|Hexham|Durham|Whitby|Ely|Mercia|Kent|Wessex|East Anglia|Glastonbury|Cornwall|Winchester|
Ripon|Jarrow|Wearmouth|Crowland|St Albans|Coldingham|Melrose|Glasgow|Strathclyde|Isle of Man|Lichfield""")
_g("Germany", "Germany|German|Trier|Cologne|Mainz|Augsburg|Bavaria|Saxony|Fulda|Regensburg|Rhine")
_g("Netherlands", "Utrecht|Frisia|Netherlands|Holland")
_g("Switzerland", "Switzerland|Swiss|Lake Constance|St Gallen|Zurich|Geneva")
_g("Austria", "Austria|Noricum|Vienna|Salzburg|Lorch")
_g("Tunisia", "Carthage|Carthaginian|Tunis|Utica")
_g("Algeria", "Numidia|Hippo|Cirta|Algeria|Lambaesis|Mauretania")
_g("Libya", "Cyrene|Cyrenaica|Pentapolis|Libya")
_g("Ethiopia", "Ethiopia|Ethiopian|Abyssinia|Axum|Aksum")
_g("Ukraine", """Kiev|Kyiv|Kievan|Kiev Caves|Pechersk|Pechersky|Chernigov|Chernihiv|Pochaev|Pochayiv|Volhynia|
Vladimir-Volynsky|Odessa|Odesa|Kharkov|Kharkiv|Poltava|Zhitomir|Crimea|Chersonesus|Kherson|Perekop|
Uman|Galicia|Lvov|Lviv|Svyatogorsk|Sviatohirsk|Pereyaslavl""")
_g("Russia", """Moscow|Muscovite|Novgorod|Radonezh|Sarov|Optina|Valaam|Rostov|Vladimir|Suzdal|Kazan|Tver|Pskov|
Yaroslavl|Smolensk|Murom|Solovki|Solovetsky|Sora|Zadonsk|Kronstadt|Petersburg|St Petersburg|Petrograd|
Leningrad|Irkutsk|Tobolsk|Siberia|Siberian|Russia|Russian|Perm|Ustiug|Ustyug|Stolbensk|Kostroma|Belgorod|
Voronezh|Tambov|Ryazan|Nizhny Novgorod|Vologda|Belozersk|Beloozero|Kirillov|Ferapontov|Tikhvin|Ladoga|
Svir|Pereslavl|Uglich|Kaluga|Tula|Orel|Kursk|Penza|Saratov|Samara|Simbirsk|Astrakhan|Ekaterinburg|
Yekaterinburg|Alapaevsk|Verkhoturye|Tsarskoye Selo|Lazarevskoye|Diveyevo|Glinsk|Kolomna|Zvenigorod|
Komi|Chukotka|Kamchatka|Yakutsk|Butovo|Mozhaisk|Borovsk|Volokolamsk|Kirzhach|
Arzamas|Ostrovno|Vyritsa|Valdai|Kiy|Svir|Obnora|Velikoperm|Ustvym|Galich|Tobolsk|Kozelsk|Shamordino""")
_g("Belarus", "Belarus|Polotsk|Minsk|Turov|Grodno|Brest|Zhirovichi|Mogilev|Vitebsk")
_g("United States", """Alaska|Alaskan|America|American|Americas|Chicago|Platina|San Francisco|Sitka|Kodiak|
Spruce Island|Brooklyn|New York|Pennsylvania|Minneapolis|Wilkes-Barre|Libertyville|Netsvetov|Aleutian""")
_g("Canada", "Canada|Canadian|Winnipeg|Alberta|Montreal")
_g("Japan", "Japan|Japanese|Tokyo")
_g("China", "China|Chinese|Beijing|Peking")
_g("Serbia", """Serbia|Serbian|Zhicha|Zica|Žiča|Studenica|Belgrade|Raška|Raska|Pec|Peć|Decani|Dečani|Hilandar|Chilandar|
Kosovo|Morava|Nish|Naissus|Sremski|Fruska Gora|Lelić|Lelic|Ohrid of Serbia""")
_g("North Macedonia", "Ochrid|Ochrida|Ohrid|Skopje|Prilep|Bitola|Strumica|Bregalnica")
_g("Montenegro", "Montenegro|Cetinje|Ostrog")
_g("Bosnia and Herzegovina", "Bosnia|Herzegovina|Tvrdoš|Zitomislic")
_g("Bulgaria", "Bulgaria|Bulgarian|Rila|Tarnovo|Tirnovo|Sofia|Serdica|Plovdiv|Philippopolis|Vratsa|Bachkovo|Preslav")
_g("Romania", "Romania|Romanian|Wallachia|Wallachian|Moldavia|Moldavian|Iasi|Iași|Neamt|Neamț|Dacia|Tomis|Scythia Minor|Putna|Sihastria|Transylvania")
_g("Moldova", "Moldova|Chisinau|Kishinev|Bessarabia")
_g("Poland", "Poland|Polish|Chelm|Kholm|Podlasie|Grabarka|Krakow")
_g("Finland", "Finland|Finnish|Karelia")
_g("Estonia", "Estonia|Tallinn|Revel|Tartu|Yuriev|Pskovo-Pechersky")
_g("Latvia", "Latvia|Riga")
_g("Lithuania", "Lithuania|Lithuanian|Vilnius|Vilna")
_g("Czech Republic", "Moravia|Moravian|Bohemia|Prague|Velehrad")
_g("Slovakia", "Slovakia|Nitra")
_g("Albania", "Albania|Albanian|Berat|Durres|Dyrrachium|Epidamnus|Illyria|Illyricum")
_g("Croatia", "Dalmatia|Sirmium|Salona|Split|Croatia")
_g("Hungary", "Hungary|Pannonia|Hungarian")
_g("India", "India|Indian|Malabar")
_g("Arabia", "Arabia|Arabian|Najran|Himyar|Yemen")
_g("Jordan", "Petra|Philadelphia of Arabia|Gadara|Gerasa|Jerash|Transjordan")

_GAZ_KEYS = sorted(_GAZ, key=len, reverse=True)
_GAZ_RX = re.compile(r"\b(" + "|".join(re.escape(k.strip()) for k in _GAZ_KEYS if k.strip()) + r")\b")

_COUNTRY_ALIASES = {
    "Türkiye": "Turkey", "Republic of Turkey": "Turkey", "State of Palestine": HOLY_LAND,
    "Israel": HOLY_LAND, "Palestine": HOLY_LAND, "People's Republic of China": "China",
    "United States of America": "United States", "Kingdom of Great Britain": "United Kingdom",
    "England": "United Kingdom", "Scotland": "United Kingdom", "Wales": "United Kingdom",
    "Czechia": "Czech Republic", "Republic of Ireland": "Ireland", "Kingdom of Greece": "Greece",
    "Second Hellenic Republic": "Greece", "Kingdom of Italy": "Italy",
    "Russian Empire": "Russia", "Tsardom of Russia": "Russia", "Grand Duchy of Moscow": "Russia",
    "Russian Soviet Federative Socialist Republic": "Russia", "Soviet Union": "Russia",
    "Russian SFSR": "Russia", "Ukrainian Soviet Socialist Republic": "Ukraine",
    "Byelorussian Soviet Socialist Republic": "Belarus", "Kingdom of Serbia": "Serbia",
    "Serbian Empire": "Serbia", "Grand Principality of Serbia": "Serbia", "Kingdom of Georgia": "Georgia",
    "Kingdom of Iberia": "Georgia", "Ptolemaic Kingdom": "Egypt", "Sasanian Empire": "Iran",
    "Achaemenid Empire": "Iran", "Kingdom of Armenia": "Armenia", "Kingdom of Kartli": "Georgia",
    "Kingdom of Kakheti": "Georgia", "Kingdom of Imereti": "Georgia", "Wallachia": "Romania",
    "Moldavia": "Romania", "Principality of Moldavia": "Romania", "Kingdom of Romania": "Romania",
    "Second Bulgarian Empire": "Bulgaria", "First Bulgarian Empire": "Bulgaria",
    "Kingdom of Bulgaria": "Bulgaria", "Polish–Lithuanian Commonwealth": "Poland",
    "Grand Duchy of Lithuania": "Lithuania", "Kingdom of Poland": "Poland",
    "Novgorod Republic": "Russia", "Vladimir-Suzdal": "Russia", "Principality of Vladimir-Suzdal": "Russia",
    "Grand Duchy of Vladimir": "Russia", "Pskov Republic": "Russia", "Principality of Tver": "Russia",
    "Principality of Ryazan": "Russia", "Principality of Rostov": "Russia",
    "Principality of Smolensk": "Russia", "Principality of Chernigov": "Ukraine",
    "Kingdom of Galicia–Volhynia": "Ukraine", "Kingdom of Ruthenia": "Ukraine",
    "Russian Republic": "Russia", "Empire of Japan": "Japan", "Kingdom of England": "United Kingdom",
    "Kingdom of Scotland": "United Kingdom", "Kingdom of Northumbria": "United Kingdom",
    "Kingdom of Mercia": "United Kingdom", "Kingdom of Kent": "United Kingdom",
    "Kingdom of Wessex": "United Kingdom", "Kingdom of East Anglia": "United Kingdom",
    "Kingdom of the Franks": "France", "Francia": "France", "Merovingian dynasty": "France",
    "Visigothic Kingdom": "Spain", "Roman Egypt": "Egypt", "Aksumite Empire": "Ethiopia",
}
# States that cover too much ground to tell a modern country.
_TOO_BROAD = {"Roman Empire", "Byzantine Empire", "Eastern Roman Empire", "Ottoman Empire",
              "Kievan Rus'", "Roman Republic", "Western Roman Empire", "Golden Horde", "Seleucid Empire",
              "Holy Roman Empire", "Austria-Hungary", "Austrian Empire", "Kingdom of Yugoslavia",
              "Socialist Federal Republic of Yugoslavia", "Yugoslavia", "Sasanian Empire (Persia)",
              "Rashidun Caliphate", "Umayyad Caliphate", "Abbasid Caliphate", "Fatimid Caliphate",
              "Mamluk Sultanate", "Herodian Kingdom of Judea", "Kingdom of Israel", "Kingdom of Judah"}


def normalize_country(label: str | None) -> str | None:
    if not label:
        return None
    label = label.strip()
    if label in _TOO_BROAD:
        return None
    return _COUNTRY_ALIASES.get(label, label)


# people named like a place: 'his wife Lydia', 'and their mother Jerusalem'
_NAMED_LIKE_A_PLACE = re.compile(
    r"\b(?:(?:wife|Martyrs|Filit,) Lydia|mother Jerusalem|Alexander, Alexandria|Platon and Roman|"
    r"(?:Eutychios|Taurion,) and Thessaloniki|Milan (?:Banjac|Golubovic|Stojisavljevic)|Martyr Milan)\b")


def country_from_name(name: str) -> tuple[str, str] | None:
    """Like country_from_text, but ignores the saint's own given name
    (so 'Vladimir' the prince is not read as the city of Vladimir)."""
    n = _NAMED_LIKE_A_PLACE.sub(" ", expand(name))
    fn = first_name(core_name(n))
    if fn:
        n = re.sub(r"\b" + re.escape(fn) + r"\b", " ", n)
    return country_from_text(n)


def country_from_text(text: str) -> tuple[str, str] | None:
    """(modern country, place name) from the first recognised place."""
    if not text:
        return None
    t = re.sub(r"\bGeorge the Georgian\b", "George, Georgian", text)
    m = _GAZ_RX.search(t)
    if not m:
        return None
    place = m.group(1)
    return _GAZ.get(place) or _GAZ.get(place.strip()), place


def is_unknown(v) -> bool:
    return v in (None, "", "Unknown")
