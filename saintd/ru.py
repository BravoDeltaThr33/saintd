"""Offline Russian -> English helpers for commemorations from the Russian
church calendar (Azbuka Very). These make the app fully English even when
no online translator is configured; a configured translator or a Wikidata
match replaces these rough renderings with better English."""

from __future__ import annotations

import html
import re

from .heuristics import roman_to_int, year_to_century
from .text import strip_stress, translit

# ---------------------------------------------------------------- titles
# abbreviation -> (English title, gender hint, is_plural)
TITLES: dict[str, tuple[str, str | None, bool]] = {
    "сщмч.": ("Hieromartyr", "Male", False), "сщмчч.": ("Hieromartyrs", None, True),
    "свщмч.": ("Hieromartyr", "Male", False), "свщмчч.": ("Hieromartyrs", None, True),
    "мч.": ("Martyr", "Male", False), "мчч.": ("Martyrs", None, True),
    "мц.": ("Martyr", "Female", False), "мцц.": ("Martyrs", "Female", True),
    "вмч.": ("Great-martyr", "Male", False), "вмчч.": ("Great-martyrs", None, True),
    "вмц.": ("Great-martyr", "Female", False), "вмцц.": ("Great-martyrs", "Female", True),
    "прмч.": ("Venerable-martyr", "Male", False), "прмчч.": ("Venerable-martyrs", None, True),
    "прмц.": ("Venerable-martyr", "Female", False), "прмцц.": ("Venerable-martyrs", "Female", True),
    "прп.": ("Venerable", None, False), "прпп.": ("Venerables", None, True),
    "свт.": ("St", "Male", False), "свтт.": ("Saints", None, True),
    "ап.": ("Apostle", "Male", False), "апп.": ("Apostles", None, True),
    "прор.": ("Prophet", "Male", False), "прорр.": ("Prophets", None, True),
    "пророчицы": ("Prophetess", "Female", False), "пророчц.": ("Prophetess", "Female", False),
    "прав.": ("Righteous", None, False), "правв.": ("Righteous", None, True),
    "блж.": ("Blessed", None, False), "блжж.": ("Blessed", None, True),
    "блгв.": ("Right-believing", None, False), "блгвв.": ("Right-believing", None, True),
    "равноап.": ("Equal-to-the-Apostles", None, False), "равноапп.": ("Equals-to-the-Apostles", None, True),
    "исп.": ("Confessor", None, False), "испп.": ("Confessors", None, True),
    "св.": ("St", None, False), "свв.": ("Saints", None, True),
    "бессрр.": ("Unmercenaries", None, True), "бессребр.": ("Unmercenary", None, False),
    "страстотерпца": ("Passion-bearer", "Male", False), "страстотерпцев": ("Passion-bearers", None, True),
    "новомч.": ("New Martyr", "Male", False), "новосщмч.": ("New Hieromartyr", "Male", False),
    # more New Martyrs, as the Ispovednik calendar names them (ispovednik.clean spells them so)
    "новомц.": ("New Martyr", "Female", False), "новомчч.": ("New Martyrs", None, True),
    "новомцц.": ("New Martyrs", "Female", True), "новосщмчч.": ("New Hieromartyrs", None, True),
    "новопрмч.": ("New Venerable-martyr", "Male", False), "новопрмц.": ("New Venerable-martyr", "Female", False),
    "новопрмчч.": ("New Venerable-martyrs", None, True), "новопрмцц.": ("New Venerable-martyrs", "Female", True),
    "новоисп.": ("New Confessor", None, False), "первомч.": ("Protomartyr", "Male", False),
    "первомц.": ("Protomartyr", "Female", False),
    "праотец": ("Forefather", "Male", False), "праотцев": ("Forefathers", None, True),
}

ROLE_WORDS: list[tuple[str, str]] = [
    ("архиепископа", "Archbishop"), ("епископа", "Bishop"), ("еп.", "Bishop"), ("митрополита", "Metropolitan"),
    ("патриарха", "Patriarch"), ("папы", "Pope"), ("пресвитера", "Presbyter"), ("пресвитеров", "Presbyters"),
    ("диакона", "Deacon"), ("архидиакона", "Archdeacon"), ("иеромонаха", "Hieromonk"),
    ("иеросхимонаха", "Hieroschemamonk"), ("архимандрита", "Archimandrite"), ("игумена", "Abbot"),
    ("игумении", "Abbess"), ("диаконисы", "Deaconess"), ("диакониссы", "Deaconess"), ("княжны", "Princess"),
    ("монаха", "Monk"), ("монахини", "Nun"), ("затворника", "Recluse"),
    ("чудотворца", "Wonderworker"), ("юродивого", "Fool-for-Christ"), ("Христа ради юродивого", "Fool-for-Christ"),
    ("исповедника", "Confessor"), ("царя", "King"), ("царицы", "Queen"), ("императора", "Emperor"),
    ("императрицы", "Empress"), ("князя", "Prince"), ("княгини", "Princess"), ("девы", "Virgin"),
    ("девицы", "Virgin"), ("воина", "Soldier"), ("воинов", "Soldiers"), ("отшельника", "Hermit"),
    ("постника", "Faster"), ("просветителя", "Enlightener"), ("просветительницы", "Enlightener"),
    ("врача", "Physician"), ("чтеца", "Reader"), ("канонарха", "Canonarch"), ("черноризца", "Monk"),
]

FEAST_RX = re.compile(
    r"^(Предпразднство|Попразднство|Отдание|Рождество|Введение|Богоявление|Крещение|Сретение|Благовещение|"
    r"Успение|Преображение|Воздвижение|Покров Пресвятой|Обрезание|Память святых отцов|Праздник|"
    r"Память (?:[IVX]+ )?Вселенского Собора|Память освящения|"
    r"Происхождение|Положение (?:честн|ризы|пояса)|Перенесение (?:нерукотворного|честн)|Обновление|"
    r"Неделя|Суббота|Собор Пресвятой|Собор Иоанна Предтечи|Собор Архистратига|Воспоминание|Зачатие|Усекновение|"
    r"Навечерие|Празднество (?!в )|Празднование|Торжество|(?:Первое|Третье)[^.]* обретение главы|"
    r"Перенесение из \w+ в \w+ Нерукотвор|Равноап\. царицы Елены, обретение|"
    r"По плоти обрезание|Святое Богоявление|Вход Господень|Светлое Христово|Вознесение Господне|День Свят(?:ой Троицы|ого Духа)|"
    r"Явление (?:чудотворного образа|Честного)|Знамение Пресвятой|Изнесение Честных|Поклонение честным|Принесение в |"
    r"Начало индикта|Интронизация)",
)
ICON_RX = re.compile(r"\b[Ии]кон[аыуе]")
SYNAXIS_RX = re.compile(r"^Собор|^Память всех|^преподобных отец|^святых отцов|^Празднество в \w+ всем", re.I)

# --------------------------------------------------------------- names
_NAMES_SRC = """
aaron=Aaron abraamij=Abraham avraamij=Abraham avramij=Abraham avraam=Abraham agafangel=Agathangelus
agapit=Agapetus agafon=Agatho agafonik=Agathonicus akakij=Acacius aleksandr=Alexander aleksij=Alexis
aleksej=Alexis alipij=Alypius amvrosij=Ambrose anastasij=Anastasius anatolij=Anatolius andrej=Andrew
andronik=Andronicus anikita=Anicetus antipa=Antipas antonij=Anthony antoniy=Anthony arkadij=Arcadius
arsenij=Arsenius artemij=Artemius afanasij=Athanasius afinogen=Athenogenes ahaz=Ahaz
varlaam=Barlaam varnava=Barnabas varfolomej=Bartholomew varsonofij=Barsanuphius vasilij=Basil
venedikt=Benedict veniamin=Benjamin viktor=Victor vikentij=Vincent vissarion=Bessarion vitalij=Vitalis
vladimir=Vladimir vlasij=Blaise vonifatij=Boniface gavriil=Gabriel galaktion=Galacteon gennadij=Gennadius
georgij=George gerasim=Gerasimus german=Herman gerontij=Gerontius gleb=Gleb gordij=Gordius
grigorij=Gregory gurij=Gurias daniil=Daniel david=David dimitrij=Demetrius dionisij=Dionysius
dometian=Dometian dosifej=Dositheus evgenij=Eugene evdokim=Eudocimus evfimij=Euthymius
evstafij=Eustathius evstratij=Eustratius evsevij=Eusebius evtihij=Eutychius evpsihij=Eupsychius
efrem=Ephraim zaharija=Zacharias zinovij=Zenobius zosima=Zosimas ilarion=Hilarion ilija=Elijah
ilia=Elijah innokentij=Innocent ioann=John ioannikij=Joannicius ioakim=Joachim iov=Job iona=Jonah
iosif=Joseph ioasaf=Joasaph iakov=James isaakij=Isaac isaak=Isaac isaija=Isaiah isidor=Isidore
iulian=Julian iulij=Julius iustin=Justin iustinian=Justinian ignatij=Ignatius irinarh=Irenarchus
irinej=Irenaeus kallinik=Callinicus kallistrat=Callistratus kassian=Cassian kesarij=Caesarius
kiprian=Cyprian kirill=Cyril kirik=Cyricus klavdij=Claudius kliment=Clement kondrat=Quadratus
konstantin=Constantine kornilij=Cornelius kosma=Cosmas kuzma=Cosmas lavrentij=Lawrence lazar=Lazarus
lev=Leo leonid=Leonidas leontij=Leontius luka=Luke lup=Lupus makarij=Macarius maksim=Maximus
mamant=Mammes mark=Mark martinian=Martinian matfej=Matthew mefodij=Methodius merkurij=Mercurius
mitrofan=Mitrophan mihail=Michael moisej=Moses mokij=Mocius nazarij=Nazarius nektarij=Nectarius
nestor=Nestor nikandr=Nicander nikita=Nicetas nikifor=Nicephorus nikodim=Nicodemus nikolaj=Nicholas
nikon=Nikon nil=Nilus onisifor=Onesiphorus onufrij=Onuphrius pavel=Paul paisij=Paisius pantelejmon=Panteleimon
parfenij=Parthenius pafnutij=Paphnutius pahomij=Pachomius petr=Peter pimen=Poemen pitirim=Pitirim
platon=Plato polikarp=Polycarp porfirij=Porphyrius prohor=Prochorus prokopij=Procopius roman=Romanus
savva=Sabbas samuil=Samuel sevastian=Sebastian serafim=Seraphim serapion=Serapion sergij=Sergius
silvestr=Sylvester silvan=Silvanus simeon=Simeon simon=Simon sisoj=Sisoes sozont=Sozon spiridon=Spyridon
stefan=Stephen tarasij=Tarasius tertij=Tertius terentij=Terence tihon=Tikhon timofej=Timothy
trifon=Tryphon urpasian=Urpasian feodor=Theodore feodosij=Theodosius feodot=Theodotus feodul=Theodulus
feognost=Theognostus feogen=Theogenes feofan=Theophanes feofil=Theophilus feofilakt=Theophylact
ferapont=Therapontus filaret=Philaret filipp=Philip filofej=Philotheus filosof=Philosophus fotij=Photius
foma=Thomas harlampij=Charalampus hristofor=Christopher erm=Hermas ermij=Hermias ermolaj=Hermolaus
evod=Evodus aviv=Abibus iperihij=Hyperechius parigorij=Paregorius archil=Archil luarsab=Luarsab
ieremij=Jeremiah ieremija=Jeremiah pavlin=Paulinus nikolaj=Nicholas antonin=Antoninus apollinarij=Apollinarius
arsenios=Arsenius vladislav=Vladislav vsevolod=Vsevolod jaroslav=Yaroslav rostislav=Rostislav boris=Boris
mstislav=Mstislav igor=Igor oleg=Oleg mihej=Micah ilija=Elijah elisej=Elisha daniil=Daniel ezekiil=Ezekiel
avdij=Obadiah naum=Nahum avvakum=Habakkuk sofonija=Zephaniah aggej=Haggai malahija=Malachi joil=Joel
amos=Amos osija=Hosea iezekiil=Ezekiel zaharija=Zechariah iisus=Joshua samson=Samson
anna=Anna marija=Mary mariia=Mary elisaveta=Elizabeth ekaterina=Catherine varvara=Barbara irina=Irene
sofija=Sophia sofia=Sophia tatiana=Tatiana tatijana=Tatiana ksenija=Xenia olga=Olga paraskeva=Paraskeva
matrona=Matrona evdokija=Eudocia evfrosinija=Euphrosyne evpraksija=Eupraxia evfimija=Euphemia
iulianija=Juliana iuliania=Juliana iulitta=Julitta pelagija=Pelagia taisija=Thais taisiya=Thais
nina=Nina feodora=Theodora feodosija=Theodosia feodotija=Theodotia serafima=Seraphima aleksandra=Alexandra
avgusta=Augusta vasilissa=Basilissa mastridija=Mastridia anastasija=Anastasia natalija=Natalia
fevronija=Febronia ljudmila=Ludmila agafija=Agatha hristina=Christina marina=Marina margarita=Margaret
lidija=Lydia fotinija=Photini tamara=Tamar vera=Faith nadezhda=Hope ljubov=Love evgenija=Eugenia
iustina=Justina kira=Kyra domnina=Domnina akilina=Aquilina glikerija=Glyceria ariadna=Ariadne
filofeja=Philothea makrina=Macrina melanija=Melania pulherija=Pulcheria zinaida=Zenaida
muza=Musa emilija=Emmelia platonida=Platonida golinduha=Golinduch hionija=Chionia elena=Helen
didim=Didymus kesarija=Caesarea feodulija=Theodulia evsevija=Eusebia hristodul=Christodoulos
"""
NAMES: dict[str, str] = {}
for pair in _NAMES_SRC.split():
    if "=" in pair:
        k, v = pair.split("=", 1)
        NAMES[k] = v

FEMALE_TRANSLIT = {k for k, v in NAMES.items() if k.endswith(("a", "ja", "ija", "iya"))
                   and k not in {"savva", "nikita", "iona", "luka", "foma", "kosma", "kuzma", "zosima",
                                 "ilija", "ilia", "ieremija", "zaharija", "isaija", "antipa", "varnava",
                                 "sofonija", "malahija", "osija", "anikita"}}

EPITHETS: dict[str, str] = {
    "pecherskij": "of the Kiev Caves", "radonezhskij": "of Radonezh", "sarovskij": "of Sarov",
    "optinskij": "of Optina", "valaamskij": "of Valaam", "soloveckij": "of Solovki",
    "zadonskij": "of Zadonsk", "kronshtadtskij": "of Kronstadt", "moskovskij": "of Moscow",
    "kievskij": "of Kiev", "novgorodskij": "of Novgorod", "rostovskij": "of Rostov",
    "vladimirskij": "of Vladimir", "suzdalskij": "of Suzdal", "muromskij": "of Murom",
    "pskovskij": "of Pskov", "kazanskij": "of Kazan", "tverskoj": "of Tver", "jaroslavskij": "of Yaroslavl",
    "smolenskij": "of Smolensk", "egipetskij": "of Egypt", "egipetskaja": "of Egypt",
    "aleksandrijskij": "of Alexandria", "aleksandrijskaja": "of Alexandria", "antiohijskij": "of Antioch",
    "antiohijskaja": "of Antioch", "rimskij": "of Rome", "rimskaja": "of Rome",
    "konstantinopolskij": "of Constantinople", "ierusalimskij": "of Jerusalem", "kesarijskij": "of Caesarea",
    "kappadokijskij": "of Cappadocia", "nikomidijskij": "of Nicomedia", "nikomidijskaja": "of Nicomedia",
    "sinajskij": "of Sinai", "raifskij": "of Raithu", "afonskij": "of Mount Athos",
    "svjatogorec": "the Athonite", "solunskij": "of Thessalonica", "fessalonikijskij": "of Thessalonica",
    "afinskij": "of Athens", "areopagit": "the Areopagite", "bogoslov": "the Theologian",
    "zlatoust": "Chrysostom", "chudotvorec": "the Wonderworker", "pobedonosec": "the Victory-bearer",
    "velikij": "the Great", "grek": "the Greek", "palama": "Palamas", "ispovednik": "the Confessor",
    "jurodivyj": "the Fool-for-Christ", "pravednyj": "the Righteous", "nazianzin": "of Nazianzus",
    "tarsijskij": "of Tarsus", "kilikijskij": "of Cilicia", "vifinskij": "of Bithynia",
    "iliopolskij": "of Heliopolis", "ioppijskij": "of Joppa", "trapezuntskij": "of Trebizond", "trapezundskij": "of Trebizond",
    "finikijskij": "of Phoenicia", "chernikskij": "of Cernica", "dvinskij": "of Dvin", "poslushlivyj": "the Obedient",
    "patrskij": "of Patras", "ahaija": "Achaea", "lipsijskij": "of Leipsoi",
    "halkidonskij": "of Chalcedon", "ikonijskij": "of Iconium", "gruzinskij": "of Georgia",
    "serbskij": "of Serbia", "bolgarskij": "the Bulgarian", "permskij": "of Perm",
    "velikopermskij": "of Great Perm", "sibirskij": "of Siberia", "tobolskij": "of Tobolsk",
    "irkutskij": "of Irkutsk", "chernigovskij": "of Chernigov", "pochaevskij": "of Pochaev",
    "belgorodskij": "of Belgorod", "voronezhskij": "of Voronezh", "tambovskij": "of Tambov",
    "vologodskij": "of Vologda", "beloezerskij": "of Beloozero", "svirskij": "of Svir",
    "tihvinskij": "of Tikhvin", "ladozhskij": "of Ladoga", "vjatskij": "of Vyatka",
    "dalmatskij": "of Dalmatia", "komanskij": "of Comana", "likijskij": "of Lycia",
    "mirlikijskij": "of Myra in Lycia", "mirlikijskij": "of Myra in Lycia", "iverskij": "of Iberia",
    "mchetskij": "of Mtskheta", "kartalinskij": "of Kartli", "elladskij": "of Hellas",
    "lampsakijskij": "of Lampsacus", "parijskij": "of Parium", "emesskij": "of Emesa",
    "samosatskie": "of Samosata", "drugoj": "", "i": "I", "ii": "II", "iii": "III", "iv": "IV",
    "kanonarh": "", "presviter": "", "diakon": "", "episkop": "", "imperatrica": "", "imperatritsa": "",
    "carica": "", "voin": "", "otshelnik": "", "postnik": "", "monah": "", "igumen": "", "mitropolit": "",
    "arhiepiskop": "", "apostol": "", "chernorizec": "", "vrach": "", "deva": "", "prosvetitelnica": "",
    "gruzii": "of Georgia", "muchenik": "", "muchenica": "", "carica": "", "car": "", "knjaz": "",
    "knjaginja": "", "bogonosec": "the God-bearer", "gruzija": "of Georgia", "rossija": "of Russia",
    "serbija": "of Serbia", "amerika": "of America", "japonija": "of Japan", "sibir": "of Siberia",
    "alaska": "of Alaska", "egipet": "of Egypt", "kitaj": "of China", "palestina": "of Palestine",
    "sotnik": "the Centurion", "stratilat": "Stratelates", "tiron": "Tyro", "celitel": "the Healer",
    "celebnik": "the Healer", "bessrebrenik": "the Unmercenary", "strastoterpec": "the Passion-bearer", "molchalnik": "the Silent",
    "zatvornik": "the Recluse", "stolpnik": "the Stylite", "pustynnik": "the Hermit", "novyj": "the New",
    "mladshij": "the Younger", "starshij": "the Elder", "starec": "the Elder", "ikonopisec": "the Iconographer",
    "letopisec": "the Chronicler", "mirotochivyj": "the Myrrh-streaming", "egiptjanin": "the Egyptian",
    "persjanin": "the Persian", "rimljanin": "the Roman", "serb": "the Serb", "bolgarin": "the Bulgarian",
    "gruzin": "the Georgian", "fivaidskij": "of the Thebaid", "bogoprimec": "the God-receiver",
    "bogopriimec": "the God-receiver", "predtecha": "the Forerunner", "krestitel": "the Baptist",
    "mnogostradalnyj": "the Long-suffering", "mnogoboleznennyj": "the Much-ailing", "blazhennyj": "",
    "pravednyj": "the Righteous", "prepodobnyj": "", "svjatoj": "", "kievskij": "of Kiev",
    "bliznec": "", "zevedeev": "son of Zebedee", "alfeev": "son of Alphaeus",
    "damaskin": "of Damascus", "dekapolit": "of the Decapolis", "sinait": "of Sinai", "savvait": "the Sabbaite",
    "studit": "the Studite", "svjatogorec": "the Athonite", "kipr": "of Cyprus", "kiprskij": "of Cyprus",
    "lionskij": "of Lyons", "lerinskij": "of Lerins", "sevastijskij": "of Sebaste", "tirskij": "of Tyre",
    "apamejskij": "of Apamea", "gazskij": "of Gaza", "sidskij": "of Side", "pamfilijskij": "of Pamphylia",
    "bostrijskij": "of Bostra", "perejaslavskij": "of Pereyaslavl", "glushickij": "of Glushitsa", "valashskij": "of Wallachia",
    "pskovo-pecherskij": "of the Pskov Caves", "pskovopecherskij": "of the Pskov Caves", "pskovopecherskaja": "of the Pskov Caves",
    "chelovekbozhij": "the Man of God", "brynkovjanu": "Brancoveanu", "gangrskij": "of Gangra", "efesskij": "of Ephesus", "smirnskij": "of Smyrna",
    "korinfskij": "of Corinth", "persidskij": "of Persia", "italijskij": "of Italy", "indijskij": "of India",
    "rimljanynja": "the Roman", "rimljanka": "the Roman", "persjanka": "the Persian", "egiptjanka": "the Egyptian",
    "palestinskij": "of Palestine", "diveevskij": "of Diveyevo", "arhangelskaja": "of Arkhangelsk",
    "zlatoustyj": "Chrysostom", "milasskij": "of Mylasa",
    "sirskij": "of Syria", "kostromskoj": "of Kostroma", "vilenskij": "of Vilna", "eleckij": "of Yelets",
    "otrokovica": "", "peterburgskij": "of St Petersburg", "sankt-peterburgskij": "of St Petersburg",
    "efiopskij": "of Ethiopia", "frakijskij": "of Thrace", "kritskij": "of Crete", "kesarijskij": "of Caesarea", "upravda": "", "grecheskaja": "", "starorusskij": "of Staraya Russa",
    "kitajskij": "of China", "ass": "of Assos", "aljaskinskij": "of Alaska", "gotfskij": "of Gothia",
    "nitrijskij": "of Nitria", "persijanin": "the Persian", "rusi": "Russia", "rossii": "Russia", "milostivyj": "the Merciful",
}


def _translit_slug_token(tok: str) -> str:
    t = re.sub(r"(?<![csz])h", "kh", tok)
    t = t.replace("skaja", "skaya").replace("ij", "y").replace("ja", "ya").replace("ju", "yu")
    return t.capitalize()


def english_name_from_slug(slug: str) -> str:
    """'sv-marija-egipetskaja' -> 'Mary of Egypt'. Multi-saint slugs
    ('svv-...') become 'A, B and C'."""
    s = (slug or "").split("#")[0]
    s = re.sub(r"^(?:svv?|sv)-", "", s)
    s = re.sub(r"-(?:\d+|drugoj|presviter|muchenik|apostol|deva)$", "", s).replace("-hrista-radi-", "-")
    s = s.replace("pskovo-pecher", "pskovopecher").replace("chelovek-bozhij", "chelovekbozhij").replace("-gospodar-", "-")
    s = re.sub(r"skiy\b", "skij", s)
    toks = [t for t in s.split("-") if t]
    # "evfrosinija-v-miru-feodulija" (in the world Theodulia), "golinduha-vo-svjatom-kreshhenii-marija"
    alt_at: set[int] = set()
    for intro in (["v", "miru"], ["vo", "svjatom", "kreshhenii"], ["v", "kreshhenii"], ["vo", "kreshhenii"],
                  ["vo", "svjatom", "kreshchenii"], ["v", "kreshchenii"], ["vo", "kreshchenii"],
                  ["v", "shime"], ["v", "sxime"], ["v", "inochestve"]):
        i = 0
        while i <= len(toks) - len(intro):
            if toks[i:i + len(intro)] == intro:
                del toks[i:i + len(intro)]
                alt_at.add(i)
            else:
                i += 1
    if not toks:
        return ""
    multi = (slug or "").startswith("svv-")
    people: list[list[str]] = []
    prev_adj = False
    joined = ""
    for i, t in enumerate(toks):
        is_adj = epithet(t) is not None or t.endswith(("skij", "ckij", "skaja", "ckaja", "skie", "skoj"))
        if i in alt_at and people:
            people[-1].append(f"({NAMES.get(t, _translit_slug_token(t))})")
            prev_adj = False
            continue
        if people and t == "i" and len(people[-1]) > 1:       # 'ioann-v-i-georgij', 'moskovskij-i-vseja-rusi': and
            joined = "and " if i + 1 < len(toks) and not multi else ""
            continue
        if joined and people:                       # 'of Rostov and Suzdal', 'of Moscow and All Russia'
            word = "All" if t == "vseja" else epithet(t)
            word = _translit_slug_token(re.sub(r"(ij|ie|oj)$", "y", t)) if word is None else word
            if word:
                people[-1].append(joined + re.sub(r"^of ", "", word))
            joined, prev_adj = "", is_adj
            continue
        if people and t in ("v", "vo") and i + 1 < len(toks) and (len(people[-1]) > 1 or t == "vo"):
            people[-1].append("in")                 # (but 'grigorij-v-konstantinopolskij' is Gregory V)
            continue
        if people and t == "inye":
            people.append(["others"])
            continue
        if people and re.fullmatch(r"[IVX]+", t):   # 'filipp-II-moskovskij'
            people[-1].append(t)
            continue
        if not people:
            people.append([NAMES.get(t, _translit_slug_token(t))])
        elif t in NAMES and not multi and len(people[-1]) == 1:
            people[-1].append(f"({NAMES[t]})")          # alternative name
        elif (t in NAMES and multi) or (multi and prev_adj and not is_adj):
            people.append([NAMES.get(t, _translit_slug_token(t))])
        elif epithet(t) is not None:
            e = epithet(t)
            if e and e not in people[-1]:
                if e.startswith("of ") and any(x.startswith("of ") for x in people[-1]):
                    e = f"({e})"
                people[-1].append(e)
        elif is_adj:
            people[-1].append(_translit_slug_token(re.sub(r"(ij|ie|oj)$", "y", t)))
        else:
            people[-1].append(_translit_slug_token(t))
        prev_adj = is_adj
    # drop duplicated epithets on later people ("Silvan of Emesa, Luke of Emesa")
    names = [" ".join(p) for p in people]
    names = list(dict.fromkeys(names))
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


# ----------------------------------------------------------- parse <li>

_HREF = re.compile(r"href=['\"]([^'\"]+)['\"]")
_TAGS = re.compile(r"<[^>]+>")
_LAST_PAREN = re.compile(r"\(([^()]*)\)\s*(?:\(Груз\.\)|\(Серб\.\)|\(Болг\.\)|\(Рум\.\)|\(Греч\.\))?\s*$")


_BC = re.compile(r"до\s*(?:Р\.?\s*Х|н\.?\s*э|Рождества)")


def century_from_ru(text: str) -> int | None:
    m = _LAST_PAREN.search(text or "")
    if not m:
        return None
    before = -1 if _BC.search(m.group(1)) else 1
    inner = _BC.sub(" ", m.group(1)).translate({ord("Х"): "X", ord("І"): "I"})    # (Roman numerals in Cyrillic letters)
    inner = re.sub(r"ок\.|после|около|не ранее|не позднее|конец|начало|кон\.|нач\.", "", inner).strip()
    years = re.findall(r"\b(\d{2,4})\b", inner)
    if years:
        y = int(years[-1])
        if 0 < y <= (2100 if before > 0 else 6000):
            return year_to_century(before * y)
    romans = re.findall(r"\b([IVXL]{1,6})\b", inner)
    if romans:
        v = roman_to_int(romans[-1])
        if v and (v <= 21 or before < 0):
            return before * v
    return None


def year_from_ru(text: str) -> int | None:
    m = _LAST_PAREN.search(text or "")
    if not m:
        return None
    ys = re.findall(r"\b(\d{3,4})\b", m.group(1))
    if not ys or _BC.search(m.group(1)):
        return None
    y = int(ys[-1])
    return y if 30 <= y <= 2100 else None


def parse_widget(presentations_html: str, imgs: list[str] | None = None) -> list[dict]:
    """Parse the Azbuka Very 'presentations' widget into commemorations."""
    titles: dict[str, str] = {}
    for im in imgs or []:
        t = re.search(r'title="([^"]+)"', im)
        h = _HREF.search(im)
        if t and h:
            titles[h.group(1).rstrip("/").split("/")[-1]] = strip_stress(html.unescape(t.group(1))).strip()
    out = []
    items = []
    for li in re.findall(r"<li[^>]*>(.*?)</li>", presentations_html or "", re.S):
        pages = [(h, h.rstrip("/").split("/")[-1]) for h in _HREF.findall(li) if "azbyka.ru/days/" in h]
        href, slug = pages[0] if pages else ("", "")
        if slug.startswith("p-") or "#" in slug:    # a greater day's line begins with the legend of the signs
            href, slug = next((x for x in pages if x[1].startswith("sv")), ("", ""))
        items.append((li, href, slug))
    used = {slug for _li, _href, slug in items if slug}     # (a page a line links to is that line's)
    for li, href, slug in items:
        text = strip_stress(html.unescape(_TAGS.sub("", li)))
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue
        if not slug:  # major feasts link to a legend page; recover the saint from the icon list
            best = 0
            for sl, nom in titles.items():
                first = nom.split()[0].strip(",") if nom else ""
                if sl in used or not sl.startswith("sv") or len(first) < 4:
                    continue
                if re.search(r"\b" + re.escape(first[:-1]), text):
                    told = sum(w[:5] in text for w in re.findall(r"[А-ЯЁ][а-яё]{4,}", nom))    # Невский
                    if told > best or not best:
                        slug, href, best = sl, "https://azbyka.ru/days/" + sl, max(told, 1)
        if slug:
            used.add(slug)
        out.append({
            "slug": slug,
            "href": href if slug else "",
            "ru": text,
            "ru_nominative": titles.get(slug, ""),
            "century": century_from_ru(text),
            "year": year_from_ru(text),
        })
    return out


# ------------------------------------------------------------ classify

_SURNAMED = r"[А-ЯЁ][а-яё]+(?<!ая)[аяыи] \(?[А-ЯЁ][а-яё]+(?<!а)(?:а|я|ого|его)\)?"        # 'Иосифа Сикова', 'Гермогена (Долганева)'


def _whole(text: str) -> str:
    """A list of new martyrs is in pieces on Azbuka Very's pages: 'Сщмчч. Иосифа Сикова,' is one hieromartyr, and
    'Владимира Фокина, пресвитеров (1919)' another."""
    if text.endswith(",") and ":" not in text and len(re.findall(_SURNAMED, text)) == 1:
        return re.sub(r"^((?:сщ|свщ|пр)?м)чч\.", r"\1ч.", text, flags=re.I)
    if re.match(_SURNAMED + r"(?:,| и |$)", text):
        rank = "сщмч" if re.search(r"\b(?:пресвитер|диакон|епископ)", text) else \
            "прмч" if re.search(r"\b(?:архимандрит|иеромонах|игумен|монах|инок)", text) else "новомч"
        return f"{rank}{'ч' if len(re.findall(_SURNAMED, text)) > 1 else ''}. {text}"
    return text


def title_of(text: str) -> tuple[str, str | None, bool]:
    """English honorific, gender hint and plurality from the Russian text."""
    words = _whole(text).split()
    for w in words[:4]:
        key = w.lower().strip(",")
        if key in TITLES:
            return TITLES[key]
    return ("", None, False)


_SEVERAL = re.compile(r"(?i)(?:(?:обретение|перенесение) мощей )?(?:всех |трехсот )?(?:святителей|святых|"
                      r"преподобн(?:ых|омучеников)|(?:священно|ново)?мучеников|мучениц|исповедников|"
                      r"бессребреников|праведных|пророков|апостолов|отцов)\b")


# new martyrs of one day, each with a title: 'Сщмч. Александра Соколова, пресвитера, прмц. Анны (Ежовой), монахини (1937)'
_WITH_TITLE = re.compile(r"\b(?:[А-Яа-яё]*м[чц]{1,2}|[Пп]рп|[Сс]в|[Ии]сп|[Бб]лж)\.\s+[А-ЯЁ]")


# the days of the archangels: Mar 26 and Jul 13, Sep 6, Nov 8
_ANGELS = re.compile(r"^(?:Собор|Воспоминание чуда) [Аа]рх(?:ангела|истратига) (Михаила|Гавриила)\b")


def kind_of(entry: dict) -> str:
    t = _whole(entry["ru"])
    if _ANGELS.match(t):
        return "angel"
    if ICON_RX.search(t) or entry.get("slug", "").startswith("ikona"):
        return "icon"
    if FEAST_RX.search(t) and not re.search(r"\b(мощей|Преставление)\b", t):
        return "feast"
    if re.match(r"Собор\b[^(]*\bПредтечи\b", t):
        return "saint"                              # the day after Theophany is John the Baptist's own
    _, _, plural = title_of(t)
    bare = re.sub(r"\([^)]*\)|от (?:70|12)-ти|от 70", "", t)
    if plural or SYNAXIS_RX.search(t) or _SEVERAL.match(t) or re.search(r"\b\d{2,}\b", bare):
        return "group"
    if entry.get("slug", "").startswith("svv-") or re.search(r"\bи с ним(и)?\b", t):
        return "group"
    if re.search(r"[А-Я][а-я]+[ая],?\s+(?:\w+,\s+)?и\s+[А-Я]", bare):
        return "group"
    if len(re.findall(r"[А-Я][а-я]+\s+[А-Я][а-я]+,", bare)) >= 2:
        return "group"
    if (year_from_ru(t) or 0) >= 1900 and len(_WITH_TITLE.findall(t)) >= 2:
        return "group"
    return "saint"


_MEN_IN_A = set("""Авва Азария Акила Анания Аникита Антипа Арефа Арпила Ахила Вавила Варнава Дада Дула Езекия Елима Ерма
Захария Зевина Зосима Иеремия Илия Иона Иосия Исаия Иуда Косма Кузьма Кукша Лука Малахия Маруфа Мина Неемия Никита Никола
Осия Памва Папа Сава Савва Сила Софония Феона Фока Фома""".split())


def gender_of(entry: dict, kind: str) -> str:
    if kind in ("feast", "icon"):
        return "N/A"
    if kind == "group":
        return "Group"
    _, g, _ = title_of(entry["ru"])
    if g:
        return g
    if re.match(r"[^,]*(?:, исп\.)?, (?:(?:архи)?епископ|митрополит|патриарх|(?:прото)?пресвитер|(?:архи|прото|иеро)?диакон|иеромонах|"
                r"архимандрит|протоиере|игумен|монах|инок|послушник|затворник|княз|цар|корол)[ая]\b", entry["ru"]):
        return "Male"                               # 'Прп. Ахилы, диакона Печерского'
    if re.search(r"\b(девы|девицы|царицы|княгини|игумении|монахини|императрицы|блаженной|праведной|"
                 r"просветительницы|мученицы|преподобной|равноапостольной|пророчицы|схимонахини|диаконисс?ы)\b|"
                 r"^\S+ [А-ЯЁ]\w+ (?:\([^()]*\) )?[А-ЯЁ][\w-]+[сц]кой\b", entry["ru"]):       # 'прп. Мавры Константинопольской'
        return "Female"
    slug = entry.get("slug") or ""
    first = re.sub(r"^svv?-", "", slug).split("-")[0] if slug else ""
    if first in FEMALE_TRANSLIT:
        return "Female"
    nom = entry.get("ru_nominative") or ""
    if nom:
        fn = nom.split()[0].strip(",")
        if fn.endswith(("а", "я")) and fn not in _MEN_IN_A:
            return "Female"
    return "Male"


def _fem_nominative(words: str) -> str:
    """'Шуйской-Смоленской' -> 'Шуйская-Смоленская' (the name of an icon in its own case)."""
    return " ".join("-".join(re.sub(r"ой$", "ая", p) for p in w.split("-")) for w in words.split())


def icon_names(text: str) -> list[str]:
    """The names of the icons of the Mother of God in a commemoration, as each is called:
    'Иконы Божией Матери: Елецкая', 'Иконы Божией Матери "Милостивая"', 'Иверской иконы
    Божией Матери' and 'Андрониковской (1281-1332) и Якобштадтской (XVII) икон Божией Матери'."""
    t = re.sub(r"\([^()]*\)|\[[^\]]*\]", " ", strip_stress(text))
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\s+([,:;])", r"\1", t)
    if not re.search(r"(?i)\bикон", t):
        return [re.sub(r"^.*?:\s*", "", t)] if t else []     # Azbuka Very gives most by their name alone
    plural = bool(re.search(r"(?i)\bикон\b", t))
    adj = r"[А-ЯЁ][А-ЯЁа-яё\-]*(?:ой|ей)"
    head = re.search(rf"((?:{adj}(?:,\s*|\s+и\s+))*{adj})\s+икон", t)
    tail = re.search(r"(?i)\bикон\w*\s+(?:Божией\s+Матери|Пресвятой\s+Богородицы)\b[:,]?\s*(?:именуем\w+\s*)?(.*)$", t)
    rest = tail.group(1).strip(" ,:") if tail else ""
    quoted = re.findall(r"[«\"“„]([^»\"”“„]+)[»\"”“]", t)
    if rest and not rest[:1].islower():         # 'Иконы Божией Матери: Тотемская-Суморинская'
        names = [_fem_nominative(re.sub(r"[«»\"“”„]", "", x)) for x in
                 (re.split(r",\s*|\s+и\s+", rest) if plural else [rest])]
    elif head:                                  # 'Андрониковской и Якобштадтской икон Божией Матери'
        names = [_fem_nominative(x) for x in re.split(r",\s*|\s+и\s+", head.group(1))]
    elif quoted:
        names = quoted
    else:
        names = [re.sub(r"^.*?:\s*", "", t)]
    return [n.strip() for n in names if n.strip()]


def offline_english(entry: dict, kind: str) -> str:
    """Readable English rendering without any online service."""
    t = entry["ru"]
    if kind == "icon":
        names = [translit(n) for n in icon_names(t)]
        if len(names) > 1:
            return "Icons of the Mother of God " + " and ".join(", ".join(f"“{n}”" for n in names).rsplit(", ", 1))
        return f"Icon of the Mother of God “{names[0]}”" if names else "Icon of the Mother of God"
    if kind == "feast":
        return _feast_english(t)
    if kind == "angel":
        return ("Synaxis of the Archangel Gabriel" if _ANGELS.match(t).group(1) == "Гавриила" else
                "Synaxis of the Archangel Michael and the Other Bodiless Powers" if t.startswith("Собор") else
                "Miracle of the Archangel Michael at Colossae")
    if kind == "group" and (known := together_english(t)):
        return known
    title, _, _ = title_of(t)
    slug = entry.get("slug", "")
    occasion = re.match(r"(Перенесение (?:из \w+ в \w+ )?мощей|(?:второе |первое )?[Оо]бретение мощей|Преставление)", t)
    if kind == "group" or not slug or slug.startswith("svv-") or occasion or not title or _whole(t) != t:
        out = ru_text_english(t)                    # ('Владимира Фокина, пресвитеров' is one of a list)
        return out if kind == "group" else re.sub(r"\b(Presbyter|Deacon)s\b", r"\1", out)
    name = re.sub(r"\s+the " + re.escape(title) + r"\b", "", english_name_from_slug(slug))
    roles = []
    low = t.lower()
    for ru_word, en in ROLE_WORDS:
        if ru_word.lower() in low and en not in roles:
            roles.append(en)
    if "отроковиц" in low:
        roles.append("Maiden")
    elif "отрок" in low:
        roles.append("Youth")
    out = f"{title} {name}".strip()
    return f"{out}, {roles[0]}" if roles and f"the {roles[0]}" not in name else out       # ('Irenarchus the Recluse')


# the days of events that the words below would garble
_EVENTS_EN = [
    ("По плоти обрезание", "Circumcision of Our Lord"), ("Святое Богоявление", "Theophany of Our Lord and Savior Jesus Christ"),
    ("Вход Господень", "Entry of the Lord into Jerusalem (Palm Sunday)"), ("Светлое Христово", "Holy Pascha, the Resurrection of Christ"),
    ("Вознесение Господне", "Ascension of the Lord"), ("День Святой Троицы", "Pentecost, the Day of the Holy Trinity"),
    ("День Святого Духа", "Day of the Holy Spirit"), ("Начало индикта", "Church New Year"),
    ("Изнесение Честных", "Procession of the Lifegiving Cross"), ("Поклонение честным веригам", "Veneration of the Chains of Apostle Peter"),
    ("Интронизация", "Enthronement of St Job, first Patriarch of Moscow"),
    ("образа Спаса Нерукотворенного", "Appearance of the Image of the Saviour Not Made by Hands at Yaroslavl"),
    ("Явление Честного", "Appearance of the Precious and Life-giving Cross near Rostov"),
    ("Принесение в Свято-Троицкую", "Return of St Andrei Rublev's Icon of the Trinity to the Trinity Lavra of St Sergius"),
    ("Знамение Пресвятой Богородицы", "Sign of the Theotokos at Novgorod"),
    ("Собор Пресвятой Богородицы", "Synaxis of the Theotokos"),
    ("Рождество честного", "Nativity of St John the Baptist"), ("Зачатие честного", "Conception of St John the Baptist"),
    ("Усекновение главы", "Beheading of St John the Baptist"),
    ("Первое (IV) и второе", "First and Second Finding of the Head of St John the Baptist"),
    ("Третье обретение главы", "Third Finding of the Head of St John the Baptist"),
    ("Зачатие прав. Анною", "Conception of the Theotokos by St Anna"),
    ("Рождество Пресвятой Владычицы", "Nativity of the Theotokos"),
    ("Рождество Господа", "Nativity of Christ"), ("Навечерие Рождества", "Eve of the Nativity of Christ"),
    ("Навечерие Богоявления", "Eve of Theophany"),
    ("Воспоминание VI Вселенского", "Commemoration of the Sixth Ecumenical Council"),
    ("Воспоминание III Вселенского", "Commemoration of the Third Ecumenical Council"),
    ("Воспоминание явления на небе Креста", "Appearance of the Sign of the Cross over Jerusalem"),
    ("Воспоминание чуда вмц. Евфимии", "Miracle of Great-martyr Euphemia at the Council of Chalcedon"),
    ("Воспоминание чуда вмц. Златы", "Miracle of Great-martyr Zlata (Chrysa) at Skopje"),
    ("Воспоминание землетрясения", "Commemoration of the Earthquake at Constantinople"),
    ("Празднество Всемилостивому Спасу", "Feast of the All-Merciful Saviour and the Theotokos"),
    ("Нерукотворенного Образа", "Translation of the Image Not Made by Hands to Constantinople"),
    ("Торжество Пресвятой Богородицы", "Triumph of the Theotokos (the Port Arthur icon)"),
    ("Хитона Господня", "Feast of the Robe of the Lord and the Life-Giving Pillar"),
    ("Сретение Господа", "Meeting of the Lord"), ("Благовещение Пресвятой", "Annunciation of the Theotokos"),
    ("Преображение Господа", "Transfiguration of the Lord"), ("Успение Пресвятой Владычицы", "Dormition of the Theotokos"),
    ("Воздвижение Честного", "Exaltation of the Cross"), ("Покров Пресвятой", "Protection of the Theotokos"),
    ("Введение (Вход) во Храм", "Entry of the Theotokos into the Temple"),
    ("Успение праведной Анны", "Dormition of Righteous Anna, mother of the Theotokos"),
    ("отцов семи Вселенских", "Fathers of the Seven Ecumenical Councils"),
    ("Память I Вселенского", "Commemoration of the First Ecumenical Council"),
    ("Память II Вселенского", "Commemoration of the Second Ecumenical Council"),
    ("отцов IV Вселенского", "Fathers of the Fourth Ecumenical Council"),
    ("Память V Вселенского", "Commemoration of the Fifth Ecumenical Council"),
    ("отцов VII Вселенского", "Fathers of the Seventh Ecumenical Council"),
    ("ризы Пресвятой Богородицы во Влахерне", "Placing of the Robe of the Theotokos at Blachernae"),
    ("ризы Господа нашего Иисуса Христа в Москве", "Placing of the Robe of the Lord at Moscow"),
    ("пояса Пресвятой Богородицы", "Placing of the Belt of the Theotokos"),
    ("освящения храма Воскресения Христова", "Dedication of the Church of the Resurrection at Jerusalem"),
    ("храма вмч. Георгия в Лидде", "Dedication of the Church of Great-martyr George at Lydda"),
    ("Равноап. царицы Елены, обретение", "Finding of the Precious Cross by St Helen"),
]
_FEASTS_EN = [
    ("Предпразднство", "Forefeast of"), ("Попразднство", "Afterfeast of"), ("Отдание", "Leavetaking of"),
    ("Богоявления", "Theophany"), ("Рождества Христова", "the Nativity of Christ"),
    ("Рождества Пресвятой Богородицы", "the Nativity of the Theotokos"), ("Введения", "the Entry of the Theotokos"),
    ("Сретения", "the Meeting of the Lord"), ("Благовещения", "the Annunciation"), ("Успения", "the Dormition"),
    ("Преображения", "the Transfiguration"), ("Воздвижения", "the Exaltation of the Cross"),
    ("Пасхи", "Pascha"), ("Преполовения", "Mid-Pentecost"), ("Вознесения", "the Ascension"),
    ("праздника Пятидесятницы", "Pentecost"), ("Изнесения Честных Древ", "the Procession of the Cross"),
    ("Покрова", "the Protection of the Theotokos"), ("Память святых отцов шести Вселенских Соборов",
                                                   "Fathers of the Six Ecumenical Councils"),
]


# lines of many saints whose words, taken one by one, say too little
_TOGETHER_EN = [
    ("родоначальников монашества", "Synaxis of the Venerable Fathers, Founders of Monasticism, and All the Saints of Egypt"),
    ("в подвиге просиявших", "Synaxis of All the Venerable Fathers Who Shone Forth in Asceticism"),
    ("Свято-Пантелеимонова", "Synaxis of the Venerable Fathers of the Russian Monastery of St Panteleimon on Mount Athos"),
    ("Отцов Поместного Собора", "Fathers of the Local Council of the Russian Church of 1917–1918"),
    ("мучеников, иже во Евгении", "Martyrs at the Gate of Eugenius at Constantinople"),
    ("в горах Дудиквати", "Three Hundred Martyrs of Dudikvati and Papati"),
    ("в долине Ферейдан", "Georgian Martyrs of the Fereydan Valley in Persia"),
    ("пустынников египетских, огнем", "Venerable Fathers of the Desert and Caves of Nitria in Egypt, slain by fire and smoke"),
    ("12-ти греков", "The Twelve Greeks Who Built the Dormition Church of the Kiev Caves Lavra"),
    ("Херсонесе епископ", "Hieromartyrs, Bishops of Cherson: Basil, Ephraim, Eugene, Elpidius, Agathodorus, Aetherius and Capito"),
    ("епископов Херсонесских", "Hieromartyrs, Bishops of Cherson: Basil, Ephraim, Eugene, Elpidius, Agathodorus, Aetherius and Capito"),
    ("Иверского Мириана", "Equals-to-the-Apostles King Mirian and Queen Nana of Georgia"),
    ("отцов Киево-Печерских, в Ближних", "Synaxis of the Venerable Fathers of the Kiev Caves, in the Near Caves of St Anthony"),
    ("отцов Киево-Печерских, в Дальних", "Synaxis of the Venerable Fathers of the Kiev Caves, in the Far Caves of St Theodosius"),
]
# where the saints of a synaxis lived, by the Russian adjective without its ending
_LANDS = {k: v.replace("_", " ") for k, v in (x.split("=") for x in """
екатеринбургск=Ekaterinburg коми=Komi костромск=Kostroma пермск=Perm омск=Omsk новосибирск=Novosibirsk
ставропольск=Stavropol астраханск=Astrakhan белгородск=Belgorod карельск=Karelia симбирск=Simbirsk уфимск=Ufa
ростово-ярославск=Rostov_and_Yaroslavl красноярск=Krasnoyarsk пензенск=Penza ивановск=Ivanovo рязанск=Ryazan
тобольск=Tobolsk белорусск=Belarus волгоградск=Volgograd новгородск=Novgorod псковск=Pskov удмуртск=Udmurtia
санкт-петербургск=St_Petersburg чувашск=Chuvashia дивеевск=Diveyevo владимирск=Vladimir биробиджанск=Birobidzhan
тверск=Tver радонежск=Radonezh литовск=Lithuania киевск=Kiev калужск=Kaluga курск=Kursk смоленск=Smolensk
тамбовск=Tambov самарск=Samara валаамск=Valaam соловецк=Solovki кузбасск=the_Kuzbass орловск=Oryol
среднеазиатск=Central_Asia московск=Moscow саратовск=Saratov нижегородск=Nizhny_Novgorod воронежск=Voronezh
липецк=Lipetsk алтайск=the_Altai кубанск=the_Kuban германск=Germany брянск=Bryansk тульск=Tula испанск=Spain
португальск=Portugal молдавск=Moldova челябинск=Chelyabinsk казанск=Kazan вятск=Vyatka марийск=Mari_El волынск=Volhynia
архангельск=Arkhangelsk аланск=Alania эстонск=Estonia крымск=Crimea кольск=the_Kola_Peninsula казахстанск=Kazakhstan
ясеновацк=Jasenovac житомисличск=Zitomislic холмск=Chelm подляшск=Podlasie ястребарск=Jastrebarsko сисакск=Sisak
бутов=Butovo русск=the_Russian_Church псково-печерск=the_Pskov_Caves киево-печерск=the_Kiev_Caves синай=Mount_Sinai
афонск=Mount_Athos вологодск=Vologda давидо-гареджийск=David-Gareja
""".split())}
_COMPANY = [
    ("новомучеников и исповедников", "New Martyrs and Confessors"), ("новомучеников", "New Martyrs"),
    ("детей-мучеников", "Child Martyrs"), ("мучеников", "Martyrs"), ("преподобномучеников", "Venerable Martyrs"),
    ("преподобных", "Venerable Fathers"), ("преподобным", "Venerable Fathers"), ("святых", "Saints"),
]


def together_english(text: str) -> str | None:
    """The saints of a land, a monastery or a calamity who have a day together, in English: 'Собор святых
    Пензенской митрополии' -> 'Synaxis of the Saints of Penza'. None for any other line."""
    t = re.sub(r"\s*\([^)]*\)", "", strip_stress(text))
    for ru, en in _TOGETHER_EN:
        if ru in t:
            return en
    if not re.match(r"Собор |Всех преподобных |Празднество в \w+ всем |преподобномучеников отцов ", t):
        return None
    who = next((en for ru, en in _COMPANY if re.search(rf"\b{ru}\b", t)), None)
    lands = [_LANDS.get(re.sub(r"(?:ого|ой|их|ых|им|ий|ая|е|а)$", "", w.lower()))
             for w in re.findall(r"(?<=\s)[А-ЯЁ][а-яё]+(?:-[А-ЯЁа-яё]+)?", t)]
    lands = list(dict.fromkeys(x for x in lands if x))
    if not who or not lands or re.search(r"\bпещерах\b", t):       # (the Near and the Far Caves are told apart)
        return None
    everyone = "All the" if re.search(r"(?i)\bвсе[хм]\b", t) else "the"
    synaxis = "" if t.startswith("преподобномучеников") else f"Synaxis of {everyone} "
    return f"{synaxis}{who} of {' and '.join(lands)}"


def _feast_english(t: str) -> str:
    for ru, en in _EVENTS_EN:
        if ru in t:
            return en
    out = []
    for ru, en in _FEASTS_EN:
        if ru in t:
            out.append(en)
    if out:
        return " ".join(out).replace("of the the", "of the")
    return "Feast: " + translit(t)


# ------------------------------------------------- text-based rendering

_SLUG_MAP = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z",
    "и": "i", "й": "j", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "ju", "я": "ja",
}


def cyr_slug(word: str) -> str:
    """Cyrillic word -> the transliteration scheme Azbuka uses in its URLs."""
    return "".join(_SLUG_MAP.get(c, c) for c in strip_stress(word).lower())


_IRREG = {"грузии": "грузия", "сибири": "сибирь", "аляски": "аляска", "японии": "япония", "америки": "америка","павла": "павел", "льва": "лев", "марка": "марк", "петра": "петр", "игоря": "игорь",
          "луки": "лука", "фомы": "фома", "саввы": "савва", "ионы": "иона", "никиты": "никита",
          "косьмы": "косма", "космы": "косма", "кузьмы": "кузьма", "зосимы": "зосима", "илии": "илия",
          "иеремии": "иеремия", "захарии": "захария", "исаии": "исаия", "антипы": "антипа",
          "любови": "любовь"}


def denom(word: str) -> str:
    """Rough genitive -> nominative for names, surnames and epithets."""
    w = word
    low = w.lower()
    if low in _IRREG:
        out = _IRREG[low]
        return out[0].upper() + out[1:] if w[:1].isupper() else out
    rules = [
        (r"(ск|цк)ого$", r"\1ий"), (r"(ск|цк)ой$", r"\1ая"), (r"(ск|цк)их$", r"\1ий"),
        (r"(ов|ев|ин|ын)а$", r"\1"), (r"(ов|ев|ин)ой$", r"\1а"),
        (r"([гкх])ого$", r"\1ий"), (r"ого$", "ый"), (r"его$", "ий"), (r"ыни$", "ыня"),
        (r"ии$", "ия"), (r"ия$", "ий"), (r"ея$", "ей"), (r"ая$", "ай"),
        (r"([бвгджзклмнпрстфхцчшщ])ы$", r"\1а"), (r"([гкхжчшщ])и$", r"\1а"),
        (r"ца$", "ец"), (r"([бвгджзклмнпрстфхчшщ])я$", r"\1ь"),
        (r"([бвгджзклмнпрстфхцчшщ])а$", r"\1"),
    ]
    for rx, rep in rules:
        if re.search(rx, w):
            return re.sub(rx, rep, w)
    return w


def epithet(key: str) -> str | None:
    """English for an epithet in Azbuka's transliteration, feminine forms
    included ('solunskaja' -> 'of Thessalonica'); None if unknown."""
    if key in EPITHETS:
        return EPITHETS[key]
    for fem, masc in (("skaja", "skij"), ("ckaja", "ckij"), ("skaja", "skoj"), ("aja", "yj"), ("aja", "ij")):
        if key.endswith(fem) and key[: -len(fem)] + masc in EPITHETS:
            return EPITHETS[key[: -len(fem)] + masc]
    return None


def ru_word_english(word: str) -> str:
    nom = denom(word)
    key = cyr_slug(nom)
    if key in NAMES:
        return NAMES[key]
    if epithet(key):
        return epithet(key)
    if key.endswith(("skij", "ckij")):
        return translit(nom[:-2] + "й").replace("skiy", "sky").replace("tskiy", "tsky")
    return translit(nom)


def _kin(m: re.Match) -> str:
    """'сестры его' -> 'his sister', 'дщери ее' -> 'her daughter'."""
    whose = {"его": "his", "ее": "her", "её": "her", "ея": "her", "их": "their"}[m.group(2)]
    return f"{whose} {dict(брата='brother', сестры='sister', дщери='daughter')[m.group(1)]}"


def _disciples(m: re.Match) -> str:
    """'и учеников его Тимофея' -> 'and his disciples Timothy', 'и 199-ти учеников его' -> 'and his 199 disciples'."""
    whose = {"его": "his", "ее": "her", "её": "her", "их": "their"}[m.group(2)]
    many = m.group(1) or m.group(0).split()[-2].startswith(("учеников", "учениц"))
    return f"{whose} {m.group(1) + ' ' if m.group(1) else ''}{'disciples' if many else 'disciple'}"


_PHRASES = [
    (r",?\s+от Ирода в Вифлееме убиенных", " slain by Herod at Bethlehem"), (r"(?i)младенцев\b", "Infants"),
    (r"Собор вселенских учителей и святителей", "Synaxis of the Ecumenical Teachers and Hierarchs:"),
    (r"(?i)\bславных и всехвальных первоверховных апостолов\b", "Glorious and All-praised Leaders of the Apostles,"),
    (r"\bПророка, Предтечи и Крестителя Господня Иоанна\b", "the Prophet, Forerunner and Baptist of the Lord John"),
    (r"(?i)\bбессребреников\b", "Unmercenaries"), (r"^[Сс]вятителей\b", "Hierarchs"), (r"^Преподобной\b", "Venerable"),
    (r"^Блаженной\b", "Blessed"), (r"^Мироносицы\b", "Myrrh-bearer"), (r"^Девяти мучеников\b", "Nine Martyrs"),
    (r"^Праведных Богоотец\b", "Righteous Ancestors of God"),
    (r"(?i)преподобных отец", "Venerable Fathers"), (r"убиенных|избиенных", "slain"),
    (r"в Синае и Раифе", "at Sinai and Raithu"), (r"\bв Малой Азии\b", "in Asia Minor"), (r"Мир Ликийских", "of Myra in Lycia"),
    (r"(?i)правоверного", ""), (r"(?i)святых отцов", "Holy Fathers"),
    (r"и иже с (?:ними|нею|ним)\b:?", "and those with them:"), (r"(?i)сотника", "the Centurion"),
    (r"\bи иных (\d+)(?:-(?:ти|ми|х|и))?(?=\s+[а-яё])", r"and \1 other"),
    (r"\bи иных (\d+)(?:-(?:ти|ми|х|и))?", r"and \1 others"), (r"\bи иных\b", "and others"),
    (r"при Юлиане Отступнике", "under Julian the Apostate"), (r"\bбрата Господня\b", "brother of the Lord"),
    (r",? человека Божия\b", " the Man of God"),
    (r"\bв церкви сожж[её]нн?ых\b", "burned in their church"),
    (r"^Апостола и евангелиста\b", "Apostle and Evangelist"), (r"^Апостола\b", "Apostle"),
    (r"\bапостола и евангелиста\b", "the Apostle and Evangelist"),
    (r"\b([IVX]+) Вселенского Собора\b", r"the \1 Ecumenical Council"),
    (r"\bи ин\.\s*(\d+)", r"and \1 other"),
    (r"(?i)\bсвв?\.\s+отц[оеё]в семи [Вв]селенских [Сс]оборов", "Holy Fathers of the Seven Ecumenical Councils"),
    (r"Свв?\.\s+Царственных\s+(?:мчч|страстотерпцев)\.?", "Holy Royal Martyrs"),
    (r"при боксерском восстании", "in the Boxer Uprising"),
    (r"(?:(\d+)(?:-(?:ти|ми|х|и))?\s+)?\bучени(?:ка|цы|ков|ц) (его|ее|её|их)\b", _disciples),
    (r"\bученик(?:а|ицы)\b", "disciple of"), (r"\bучени(?:ков|ц)\b", "disciples of"),
    (r"\bВел\.", "Великого"), (r"\bвеликого князя\b", "Grand Prince"), (r"\bвеликой княгини\b", "Grand Princess"),
    (r"\bвеликих князей\b", "Grand Princes"), (r"\bв схиме\b", "in the schema"),
    (r"\bво св\.\s*[Кк]рещении\b", "in Holy Baptism"),
    (r"\(Бли?ж(?:н)?\.\s*пещ\.\)", "in the Near Caves"), (r"\(Дал(?:ьн)?\.\s*пещ\.\)", "in the Far Caves"),
    (r"\bБолг\.", "of Bulgaria"), (r"\bСерб\.", "of Serbia"), (r"\bГруз\.", "of Georgia"),
    (r"\bРум(?:ын)?\.", "of Romania"), (r"\bГреч\.", "of Greece"), (r"\bФранц\.", "of France"),
    (r"(?:[Вв]торое |[Пп]ервое )?[Пп]еренесение (?:из \w+ в \w+ )?мощей", "Translation of the Relics of"),
    (r"(?:[Вв]торое |[Пп]ервое )?[Оо]бретение мощей", "Uncovering of the Relics of"),
    (r"Преставление", "Repose of"), (r"^Память", "Commemoration of"), (r"^Собор", "Synaxis of"),
    (r"в Ближних пещерах", "in the Near Caves"), (r"в Дальних пещерах", "in the Far Caves"),
    (r"(?i)\b(?:7-ми|семи) отроков (?:из Ефеса|Эфесских)", "Seven Youths of Ephesus"),
    (r"от 70-ти|от 70", "of the Seventy"), (r"и с ними", "and with them"), (r"и с ним", "and with him"),
    (r"\b(брата|сестры|дщери) (его|ее|её|ея|их)\b", _kin),
    (r"\bапостола от 12-ти\b", "Apostle"),
    (r"\bсестры(?=\s+(?:[а-яё]+\.|апостола|святителя|Apostle))", "sister of"),
    (r"\bдщери(?=\s+(?:[а-яё]+\.|царя|императора|апостола))", "daughter of"),
    (r"сыновей его", "his sons"), (r"брата", "brother of"), (r"Христа ради юродивого", "Fool-for-Christ"),
    (r"(\d+)-ти мучеников", r"\1 martyrs"), (r"(?i)мучеников", "Martyrs"), (r"(?i)мучениц", "Women Martyrs"),
    (r"(?i)святых", "Saints"), (r"трех чад ее", "her three children"), (r"чад", "children"),
    (r"(?i)воинов", "soldiers"), (r"(?i)отроков", "youths"), (r"(?i)дев\b", "virgins"),
    (r"\bматери их\b", "their mother"), (r"\bматери (?:его|ее|её)\b", "and mother"),
    (r"\bматери\b", "mother of"), (r"\bдочери\b", "daughter of"), (r"\bотроковицы\b", ""),
    (r"\bбывшего разбойника\b", "the Former Robber"), (r"\bв миру\b", "in the world"), (r"\bво [Сс]вятом [Кк]рещении\b", "in Holy Baptism"),
    (r"\bв [Кк]рещении\b", "in Baptism"),
    (r"(\d+)-(?:ти|ми|х|и)\b", r"\1"), (r"(?i)\bиереев\b", "Priests"), (r"(?i)\bдиаконов\b", "Deacons"),
    (r"(?i)\b(?:монахов|иноков)\b", "Monks"), (r"(?i)\bмирян\b", "Laymen"),
]
_ROLES = {k.lower(): v for k, v in ROLE_WORDS}


_CHURCH_NOTES = {"груз.", "серб.", "болг.", "рум.", "румын.", "греч.", "франц."}


def _dropped_note(inner: str) -> bool:
    """Is a note in brackets one the English name leaves out: a date ('ок. 1053', 'нач. IV',
    'VI–V вв. до Р. Х.', 'кон. ХV' with a Cyrillic Х), the church that keeps the day ('Груз.') or the
    Sunday it moves with ('переходящее празднование в Неделю мироносиц')?"""
    low = inner.strip().lower()
    if re.search(r"\d", low) or low in _CHURCH_NOTES or low.startswith("переходящее"):
        return True
    t = re.sub(r"до\s*р\.?\s*х\.?", " ", low)
    t = re.sub(r"(?<![а-яё])(?:не\s+(?:позже|позднее|ранее)|начало|конец|середина|нач|кон|сер|пол|ок|втор|перв|"
               r"после|до|вв|в|гг|г)(?![а-яё])\.?", " ", t)
    return bool(re.search(r"[ivxlхі]", t)) and not re.sub(r"[\sivxlхі,–—\-/.]", "", t)


_OCCASION_NOTE = re.compile(r"^(.+?)\s*\(((?:второе |первое )?обретение мощей|перенесение мощей)\)")


_HONORIFICS = {english for english, _g, _p in TITLES.values()}


def ru_text_english(text: str) -> str:
    """Word-by-word English rendering of a Russian commemoration title."""
    t = _whole(strip_stress(text))
    t = re.sub(r"[(\[]([^()\[\]]*)[)\]]", lambda m: " " if _dropped_note(m.group(1)) else m.group(0), t)
    # 'Прп. Никандра Псковского (обретение мощей)' reads 'Обретение мощей прп. Никандра Псковского'
    t = _OCCASION_NOTE.sub(lambda m: m.group(2)[:1].upper() + m.group(2)[1:] + " " + m.group(1), t)
    for rx, rep in _PHRASES:
        t = re.sub(rx, rep, t)
    out: list[str] = []
    for tok in re.findall(r"[A-Za-z][A-Za-z\-]*|[Ѐ-ӿ][Ѐ-ӿ\-]*\.?|\d+|[,:;()]", t):
        low = tok.lower()
        if re.match(r"[A-Za-z]", tok) or tok.isdigit() or tok in ",:;()":
            out.append(tok)
        elif low in TITLES:
            out.append(TITLES[low][0])
        elif low.rstrip(".") in _ROLES or low in _ROLES:
            out.append(_ROLES.get(low, _ROLES.get(low.rstrip("."), "")))
        elif low == "и":
            out.append("and")
        elif low in ("в", "во"):
            out.append("in")
        elif low in ("его", "ее", "её", "их", "ним", "ними", "с", "со", "же", "др.", "праздника"):
            continue
        elif low.startswith("дамаскин") and (not out or out[-1] in _HONORIFICS):
            out.append("Damascene")                 # a man's name; 'of Damascus' after another
        elif epithet(cyr_slug(denom(tok.rstrip(".")))):
            out.append(epithet(cyr_slug(denom(tok.rstrip(".")))))
        elif tok[0].isupper():
            out.append(ru_word_english(tok.rstrip(".")))
        else:
            continue  # unknown lower-case Russian word: omit rather than show gibberish
    s = " ".join(x for x in out if x)
    s = re.sub(r"\(\s*\)", "", s)                  # brackets whose words were all left out
    s = re.sub(r"\s+([,:;)])", r"\1", s)
    s = re.sub(r"\(\s+", "(", s)
    s = re.sub(r"([,:;])(?:\s*[,:;])+", r"\1", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = re.sub(r"(?:\s+(?:and|with|in))+(?=[,:;)]|$)", "", s)    # 'and' with nothing after it
    s = re.sub(r"([,:;])(?:\s*[,:;])+", r"\1", s).strip(" ,:;")
    s = re.sub(r"Synaxis of (?:of )?(\w+?)(?:sky|skikh|kikh)? Saints", r"Synaxis of the Saints of \1", s)
    s = re.sub(r"Synaxis of of ", "Synaxis of ", s)
    s = re.sub(r"\band(?: and\b)+", "and", s)
    s = re.sub(r"Repose of,? (?:second |first )?Uncovering of the Relics of", "Repose and Uncovering of the Relics of", s)
    s = re.sub(r"\b(Enlightener|Bishop|Archbishop|Metropolitan|Patriarch|King|Queen|Prince|Princess) (of )?(Georgia|Russia|Serbia|America|Japan|Siberia|Alaska)", r"\1 of \3", s)
    return s
