"""Saints that none of the calendars saintd reads has, from two open collections: Cloud of Witnesses
(orthodoxsaintfinder.com, by Thomas Krug and contributors; its data is CC0 1.0, given to the public
domain) and hagioi (hagioi.app, by Theodoros Kyriakidis; MIT, its notice below). Both were compared with
the whole directory in December 2026: these are the ones it lacked. The names are written as the
calendars write them, and the lives are the collections' own, some of them shortened or put more
plainly.

A build adds them last (sync.Syncer._stage_addenda), and only those the directory still lacks."""

from __future__ import annotations

from typing import NamedTuple

HAGIOI_LICENCE = """\
MIT License

Copyright (c) 2025 Theodoros Kyriakidis

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""


SEXES = {"m": "Male", "f": "Female", "g": "Group"}


class Addendum(NamedTuple):
    id: str                 # in its collection: 'OS-2524' in Cloud of Witnesses, 'lygeri-of-chios' in hagioi
    name: str
    days: str               # '10-2 10-3'; a day that moves (a key of paschalion.MOVING); '' if none is known
    century: int | None     # (before Christ: below 0)
    who: str                # a key of SEXES ('g': a group)
    country: str
    place: str
    kinds: str
    also: str               # other names it goes by, ' | ' between them
    item: str               # on Wikidata ('' if it has none)
    life: str

    @property
    def source(self) -> str:
        return "cow" if self.id.startswith("OS-") else "hagioi"

    @property
    def key(self) -> str:
        return f"{self.source}:{self.id}"

    @property
    def url(self) -> str:
        """Its page (hagioi is one map of all its saints, without a page for each)."""
        return f"https://orthodoxsaintfinder.com/saint/{self.id}" if self.source == "cow" else "https://hagioi.app/en/"

    @property
    def fixed(self) -> list[tuple[int, int]]:
        """The days of the year (church dates) it is kept on."""
        return [(int(m), int(d)) for m, _, d in (x.partition("-") for x in self.days.split()) if m.isdigit()]

    @property
    def moves(self) -> str:
        """The day it is kept on that moves, if it is ('' if not)."""
        return "" if self.fixed else self.days


ADDENDA = [Addendum(*x) for x in (
    # The Old Testament, on the Sunday of the Holy Forefathers
    ("OS-2524", "Righteous Forefather Adam", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Adam the First-formed", "Q70899",
     "The first-formed man, created by God in His image, and the forefather of the whole human race."),
    ("OS-2525", "Righteous Foremother Eve", "forefathers", None, "f", "", "", "Righteous, Old Testament",
     "Mother of All Living", "Q830183",
     "The first woman, fashioned by God, and the mother of all the living."),
    ("OS-2527", "Righteous Forefather Seth", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Seth, son of Adam", "Q107626",
     "The third son of Adam, granted in the place of Abel, in whose line men began to call upon the name of the "
     "Lord."),
    ("OS-2528", "Righteous Forefather Enos", "forefathers", None, "m", "", "", "Righteous, Old Testament", "Enosh",
     "Q682531",
     "The son of Seth. In his days men began to call upon the name of the Lord."),
    ("OS-2529", "Righteous Forefather Cainan, son of Enos", "forefathers", None, "m", "", "",
     "Righteous, Old Testament", "Kenan", "Q844433",
     "A patriarch before the Flood, in the line from Seth to Noah."),
    ("OS-2530", "Righteous Forefather Mahalaleel", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Mahalalel | Maleleel", "Q10297002",
     "A patriarch before the Flood, in the line from Seth to Noah."),
    ("OS-2531", "Righteous Forefather Jared", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Jared, son of Mahalaleel", "Q927410",
     "A patriarch before the Flood, the father of Enoch."),
    ("OS-2532", "Righteous Forefather Enoch", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Enoch the Patriarch", "Q213027",
     "A patriarch who walked with God and was taken up alive, so that he did not see death. Later apocryphal books "
     "bear his name, but the Orthodox canon does not have them."),
    ("OS-2533", "Righteous Forefather Methuselah", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Mathusala", "Q156290",
     "The longest-lived of the patriarchs, and the grandfather of Noah."),
    ("OS-2534", "Righteous Forefather Lamech, father of Noah", "forefathers", None, "m", "", "",
     "Righteous, Old Testament", "", "Q10921342",
     "The father of Noah, who foretold that his son would bring comfort from the toil of the cursed ground."),
    ("OS-2354", "Righteous Noah", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Noah the Patriarch | Noe", "Q81422",
     "A righteous man, saved with his family through the Flood and remembered as an ancestor of all later mankind."),
    ("OS-2535", "Righteous Forefather Shem", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Shem, son of Noah | Sem", "Q200902",
     "The son of Noah whom his father blessed, an ancestor of Abraham."),
    ("OS-2536", "Righteous Forefather Arphaxad", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Arpachshad", "Q457520",
     "The son of Shem, a patriarch of the line from Shem to Abraham."),
    ("OS-2537", "Righteous Forefather Cainan, son of Arphaxad", "forefathers", None, "m", "", "",
     "Righteous, Old Testament", "Cainan the Second", "Q4208533",
     "A patriarch after the Flood, whom the Greek Old Testament and the Gospel of Luke (3:36) name in the "
     "genealogy of Christ."),
    ("OS-2538", "Righteous Forefather Salah", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Shelah | Sala", "Q1827950",
     "A patriarch of the line from Shem to Abraham."),
    ("OS-2539", "Righteous Forefather Eber", "forefathers", None, "m", "", "", "Righteous, Old Testament", "Heber",
     "Q502282",
     "A patriarch of the line from Shem to Abraham, from whom the name Hebrew is traditionally derived."),
    ("OS-2540", "Righteous Forefather Peleg", "forefathers", None, "m", "", "", "Righteous, Old Testament", "Phalek",
     "Q1648259",
     "The son of Eber, a patriarch in whose days, the Scripture says, the earth was divided."),
    ("OS-2541", "Righteous Forefather Reu", "forefathers", None, "m", "", "", "Righteous, Old Testament", "Ragau",
     "Q2040793",
     "A patriarch of the line from Shem to Abraham."),
    ("OS-2542", "Righteous Forefather Serug", "forefathers", None, "m", "", "", "Righteous, Old Testament", "Saruch",
     "Q1161313",
     "A patriarch of the line from Shem to Abraham."),
    ("OS-2543", "Righteous Forefather Nahor, grandfather of Abraham", "forefathers", None, "m", "", "",
     "Righteous, Old Testament", "Nachor", "Q888890",
     "A patriarch of the line from Shem to Abraham, the father of Terah."),
    ("OS-2544", "Righteous Forefather Terah", "forefathers", None, "m", "Iraq", "Ur", "Righteous, Old Testament",
     "Tharah", "Q586541",
     "The father of Abraham, who set out from Ur toward Canaan."),
    ("OS-2355", "Righteous Rebecca", "forefathers", None, "f", "", "", "Righteous, Old Testament",
     "Rebekah | Rebecca, wife of Isaac", "Q40520",
     "The wife of Isaac and the mother of Jacob and Esau, remembered among the matriarchs of Israel."),
    ("OS-2545", "Righteous Foremother Leah", "forefathers", None, "f", "", "", "Righteous, Old Testament",
     "Leah, wife of Jacob | Lia", "Q128847",
     "The elder daughter of Laban and the first wife of Jacob, the mother of Judah and an ancestress of Christ."),
    ("OS-2546", "Righteous Foremother Rachel", "forefathers", None, "f", "", "", "Righteous, Old Testament",
     "Rachel, wife of Jacob", "Q207389",
     "The beloved wife of Jacob and the mother of Joseph and Benjamin."),
    ("OS-3044", "Righteous Patriarch Reuben", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Reuben, son of Jacob", "Q625661",
     "The firstborn son of the Patriarch Jacob and Leah and the forefather of the tribe of Reuben, who sought to "
     "deliver his brother Joseph out of the hands of the others."),
    ("OS-3045", "Righteous Patriarch Simeon, son of Jacob", "forefathers", None, "m", "", "",
     "Righteous, Old Testament", "Symeon the Patriarch", "Q1773005",
     "The second son of the Patriarch Jacob and Leah and the forefather of the tribe of Simeon, whose inheritance "
     "lay within the portion of Judah."),
    ("OS-3046", "Righteous Patriarch Levi", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Levi, son of Jacob", "Q215512",
     "The third son of the Patriarch Jacob and Leah and the forefather of the priestly tribe of Levi, from which "
     "Moses, Aaron and the Levitical priesthood descend."),
    ("OS-2764", "Righteous Patriarch Judah", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Judah, son of Jacob", "Q282220",
     "The fourth son of the Patriarch Jacob and Leah, from whom the royal tribe of Judah descends, the forefather "
     "of King David and, according to the flesh, of Christ."),
    ("OS-3047", "Righteous Patriarch Dan", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Dan, son of Jacob", "Q550869",
     "The fifth son of the Patriarch Jacob, the first by Bilhah, and the forefather of the tribe of Dan."),
    ("OS-3048", "Righteous Patriarch Naphtali", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Naphtali, son of Jacob | Nephthali", "Q1771963",
     "The sixth son of the Patriarch Jacob, the second by Bilhah, and the forefather of the tribe of Naphtali. In "
     "its land, and that of Zebulun, Christ began to preach (Matthew 4:13-16)."),
    ("OS-3049", "Righteous Patriarch Gad, son of Jacob", "forefathers", None, "m", "", "",
     "Righteous, Old Testament", "Gad the Patriarch", "Q851749",
     "The seventh son of the Patriarch Jacob, the first by Zilpah, and the forefather of the tribe of Gad, which "
     "received its inheritance east of the Jordan."),
    ("OS-3050", "Righteous Patriarch Asher", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Asher, son of Jacob | Aser", "Q1775026",
     "The eighth son of the Patriarch Jacob, the second by Zilpah, and the forefather of the tribe of Asher, whose "
     "portion was blessed with abundance and with oil."),
    ("OS-3051", "Righteous Patriarch Issachar", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Issachar, son of Jacob", "Q651256",
     "The ninth son of the Patriarch Jacob, the fifth by Leah, and the forefather of the tribe of Issachar, "
     "blessed by his father as a strong labourer in the land."),
    ("OS-3052", "Righteous Patriarch Zebulun", "forefathers", None, "m", "", "", "Righteous, Old Testament",
     "Zebulun, son of Jacob | Zabulon", "Q614575",
     "The tenth son of the Patriarch Jacob, the sixth by Leah, and the forefather of the tribe of Zebulun, whose "
     "portion lay toward the sea and in whose land Christ began to preach."),
    ("OS-2345", "Righteous Benjamin, son of Jacob", "forefathers", None, "m", "Israel/Palestine", "",
     "Righteous, Old Testament", "Benjamin the Patriarch", "Q460763",
     "The youngest son of Jacob and Rachel and the ancestor of the tribe of Benjamin."),
    ("OS-2548", "Righteous Asenath", "forefathers", None, "f", "Egypt", "", "Righteous, Old Testament",
     "Asenath, wife of Joseph | Aseneth", "Q723681",
     "The Egyptian wife of Joseph and the mother of Manasseh and Ephraim."),
    ("OS-2765", "Righteous Perez", "forefathers", None, "m", "Israel/Palestine", "", "Righteous, Old Testament",
     "Perez, son of Judah | Phares | Pharez", "Q1814684",
     "A son of Judah and Tamar and the father of Hezron, numbered among the forefathers in the genealogy of "
     "Christ."),
    ("OS-2347", "Righteous Hezron", "forefathers", None, "m", "Israel/Palestine", "", "Righteous, Old Testament",
     "Esrom", "Q4177234",
     "A descendant of Judah named in the genealogies of the Bible, an ancestor of David and, according to the "
     "flesh, of Christ."),
    ("OS-2351", "Righteous Miriam", "forefathers", None, "f", "Egypt", "", "Prophet, Righteous, Old Testament",
     "Miriam, sister of Moses | Mariam", "Q1938388",
     "The sister of Moses and Aaron, who helped to save Moses as an infant and led the women of Israel in praise "
     "after the crossing of the Red Sea."),
    ("OS-2549", "Righteous Caleb", "forefathers", None, "m", "Israel/Palestine", "", "Righteous, Old Testament",
     "Caleb, son of Jephunneh", "Q922184",
     "One of the two faithful spies who trusted God's promise to give Israel the land."),
    ("OS-2562", "Righteous Rahab", "forefathers", None, "f", "Israel/Palestine", "Jericho",
     "Righteous, Old Testament", "Rahab of Jericho | Raab", "Q1135632",
     "The woman of Jericho who hid the spies of Israel and was received among God's people, an ancestress of "
     "Christ (Matthew 1:5)."),
    ("OS-2550", "Righteous Othniel", "forefathers", None, "m", "Israel/Palestine", "", "Righteous, Old Testament",
     "Othniel the Judge", "Q536485",
     "The first of the judges of Israel, raised up by God to deliver His people."),
    ("OS-2551", "Righteous Ehud", "forefathers", None, "m", "Israel/Palestine", "", "Righteous, Old Testament",
     "Ehud the Judge | Aod", "Q1300996",
     "A judge of Israel, who delivered his people from the oppression of Moab."),
    ("OS-2552", "Righteous Shamgar", "forefathers", None, "m", "Israel/Palestine", "", "Righteous, Old Testament",
     "Shamgar the Judge | Samegar", "Q1516550",
     "A judge of Israel, who delivered his people from the Philistines."),
    ("OS-2346", "Righteous Deborah", "forefathers", None, "f", "Israel/Palestine", "",
     "Prophet, Righteous, Old Testament", "Deborah the Judge | Debbora", "Q213633",
     "A prophetess and judge of Israel, who guided Barak and the people in a time of oppression."),
    ("OS-2553", "Righteous Barak", "forefathers", None, "m", "Israel/Palestine", "", "Righteous, Old Testament",
     "Barak, son of Abinoam", "Q807236",
     "The commander who, with the prophetess Deborah, delivered Israel from Sisera."),
    ("OS-2561", "Righteous Jael", "forefathers", None, "f", "Israel/Palestine", "", "Righteous, Old Testament",
     "Jael, wife of Heber | Yael", "Q954820",
     "The woman who slew the captain Sisera, praised in the song of Deborah."),
    ("OS-2554", "Righteous Tola", "forefathers", None, "m", "Israel/Palestine", "", "Righteous, Old Testament",
     "Tola the Judge | Thola", "Q1516117",
     "A judge of Israel, the son of Puah."),
    ("OS-2555", "Righteous Jair", "forefathers", None, "m", "Israel/Palestine", "Gilead", "Righteous, Old Testament",
     "Jair the Judge", "Q1143157",
     "A judge of Israel, from Gilead."),
    ("OS-2556", "Righteous Jephthah", "forefathers", None, "m", "Israel/Palestine", "Gilead",
     "Righteous, Old Testament", "Jephthah the Judge | Jephthae", "Q1133523",
     "A judge of Israel, who delivered his people from the Ammonites."),
    ("OS-2557", "Righteous Ibzan", "forefathers", None, "m", "Israel/Palestine", "Bethlehem",
     "Righteous, Old Testament", "Ibzan the Judge | Abaissan", "Q645796",
     "A judge of Israel, from Bethlehem."),
    ("OS-2558", "Righteous Elon", "forefathers", None, "m", "Israel/Palestine", "", "Righteous, Old Testament",
     "Elon the Judge | Ailon", "Q1333225",
     "A judge of Israel, of the tribe of Zebulun."),
    ("OS-2559", "Righteous Abdon the Judge", "forefathers", None, "m", "Israel/Palestine", "",
     "Righteous, Old Testament", "Abdon, son of Hillel | Labdon", "Q308320",
     "A judge of Israel, from Pirathon."),
    ("OS-2560", "Righteous Samson", "forefathers", None, "m", "Israel/Palestine", "", "Righteous, Old Testament",
     "Sampson the Judge", "Q214648",
     "A Nazirite and judge of great strength, who fought the Philistines and at his death destroyed many of them."),
    ("OS-2359", "Righteous Ruth", "forefathers", None, "f", "Israel/Palestine", "Bethlehem",
     "Righteous, Old Testament", "Ruth the Moabite", "Q1774982",
     "A widow of Moab who faithfully followed Naomi and became the great-grandmother of David."),
    ("OS-2574", "Righteous Boaz", "forefathers", None, "m", "Israel/Palestine", "Bethlehem",
     "Righteous, Old Testament", "Booz", "Q212253",
     "The kinsman of Bethlehem who took Ruth as his wife, an ancestor of David and of Christ."),
    ("OS-2575", "Righteous Obed", "forefathers", None, "m", "Israel/Palestine", "Bethlehem",
     "Righteous, Old Testament", "Obed, grandfather of David | Jobed", "Q1135791",
     "The son of Boaz and Ruth and the father of Jesse, an ancestor of David and of Christ."),
    ("OS-2576", "Righteous Jesse", "forefathers", -11, "m", "Israel/Palestine", "Bethlehem",
     "Righteous, Old Testament", "Jesse, father of David", "Q45090",
     "The father of King David. From his root, Isaiah foretold (11:1), the Messiah would spring."),
    ("OS-2352", "Prophet Nathan", "forefathers", -10, "m", "Israel/Palestine", "Jerusalem", "Prophet, Old Testament",
     "", "Q319116",
     "Prophet and counsellor of the Kings David and Solomon, who confronted David after his sin and spoke God's "
     "word to the kings."),
    ("OS-2567", "Prophet Gad", "forefathers", -10, "m", "Israel/Palestine", "Jerusalem", "Prophet, Old Testament",
     "Gad the Seer", "Q2559051",
     "A prophet and seer in the days of King David."),
    ("OS-2357", "Prophet and King Solomon", "forefathers", -10, "m", "Israel/Palestine", "Jerusalem",
     "Prophet, Royal, Old Testament", "", "Q37085",
     "The son of David and king of Israel, who built the Temple and by whose name the books of wisdom are known."),
    ("OS-2564", "Righteous Asa, King of Judah", "forefathers", -9, "m", "Israel/Palestine", "Jerusalem",
     "Righteous, Royal, Old Testament", "", "Q313415",
     "A king of Judah who removed the idols and trusted God for victory, an ancestor of Christ (Matthew 1:7-8)."),
    ("OS-2565", "Righteous Jehoshaphat, King of Judah", "forefathers", -9, "m", "Israel/Palestine", "Jerusalem",
     "Righteous, Royal, Old Testament", "Josaphat", "Q126689",
     "A king of Judah who walked in the ways of the Lord and trusted Him in battle, an ancestor of Christ."),
    ("OS-2566", "Righteous Josiah, King of Judah", "forefathers", -7, "m", "Israel/Palestine", "Jerusalem",
     "Righteous, Royal, Old Testament", "Josias", "Q313228",
     "A righteous king of Judah who restored the worship of God and renewed the covenant, an ancestor of Christ."),
    ("OS-2571", "Righteous Tobit", "forefathers", None, "m", "Iraq", "Nineveh", "Righteous, Old Testament",
     "Tobias the Elder | Tobith", "Q12060123",
     "A righteous and charitable Israelite of the Assyrian captivity, known for his almsgiving and for burying the "
     "dead. His story is told in the Book of Tobit."),
    ("OS-2572", "Righteous Tobias, son of Tobit", "forefathers", None, "m", "Iraq", "Nineveh",
     "Righteous, Old Testament", "Tobias the Younger", "Q1412773",
     "The son of Tobit, guided by the Archangel Raphael on his journey and to his marriage. His story is told in "
     "the Book of Tobit."),
    ("OS-2350", "Righteous Judith", "forefathers", None, "f", "Israel/Palestine", "Bethulia",
     "Righteous, Old Testament", "Judith of Bethulia", "Q26454627",
     "A faithful widow who delivered her people from a siege by her courage and her trust in God."),
    ("OS-2358", "Righteous Susanna of Babylon", "forefathers", None, "f", "Iraq", "Babylon",
     "Righteous, Old Testament", "", "Q756861",
     "A faithful woman, falsely accused and vindicated through the wisdom of the Prophet Daniel."),
    ("OS-2570", "Righteous Zerubbabel", "forefathers", -6, "m", "Israel/Palestine", "Jerusalem",
     "Righteous, Old Testament", "Zorobabel", "Q320139",
     "The governor who led the return from Babylon and rebuilt the Temple, an ancestor of Christ."),
    ("OS-2563", "Righteous Esther", "forefathers", -5, "f", "Iran", "Persia", "Righteous, Old Testament",
     "Esther the Queen | Hadassah", "Q732413",
     "The Jewish queen of Persia who interceded, at the risk of her life, to save her people."),
    ("OS-2569", "Righteous Ezra", "forefathers", -5, "m", "Israel/Palestine", "Jerusalem",
     "Righteous, Old Testament", "Ezra the Scribe | Esdras", "Q191787",
     "The priest and scribe who led a return from exile and restored the Law among the people."),
    ("OS-2353", "Prophet Nehemiah", "forefathers", -5, "m", "Israel/Palestine", "Jerusalem",
     "Prophet, Old Testament", "Nehemiah the Governor", "Q1025598",
     "He returned from the Babylonian captivity to rebuild the walls of Jerusalem and to govern the restored "
     "community."),
    ("OS-2573", "Righteous Jesus, son of Sirach", "forefathers", -2, "m", "Israel/Palestine", "Jerusalem",
     "Righteous, Old Testament", "Ben Sira", "Q3092598",
     "The teacher of Jerusalem who composed the Wisdom of Sirach, the book also called Ecclesiasticus."),
    ("OS-2360", "Righteous Mary, grandmother of the Theotokos", "forefathers", -1, "f", "Israel/Palestine", "",
     "Righteous, Old Testament", "Mary, mother of Saint Anna", "",
     "The mother of Saint Anna and the grandmother of the Theotokos."),
    # Cloud of Witnesses
    ("OS-2579", "Myrrh-bearer Susanna", "myrrh-bearers", 1, "f", "Israel/Palestine", "", "Myrrh-bearer",
     "Susanna who ministered to Christ", "Q4118707",
     "One of the women who followed Christ and ministered to Him of their substance (Luke 8:3), numbered among the "
     "holy Myrrh-bearers."),
    ("OS-2889", "Hieromartyr Basil, Abbot of Mirozh", "3-4", 13, "m", "Russia", "Pskov",
     "Hieromartyr, Martyr, Monastic", "Basil of Mirozh", "",
     "Abbot of the Mirozh Monastery at Pskov, slain in 1299 when his monastery was burned in a raid. He is kept "
     "with Saint Joasaph of Snetogorsk, a hieromartyr of the monasteries of Pskov as he was."),
    ("OS-0939", "Venerable George Mtsire of Georgia", "4-4", 11, "m", "Georgia", "Mount Athos", "Monastic",
     "George the Lesser | George the Younger", "",
     "A Georgian monk of the eleventh century, in the tradition of the Georgian monks of Mount Athos: the disciple "
     "of Saint George of the Holy Mountain and the writer of his Life."),
    ("OS-2863", "Saint Donus, Pope of Rome", "4-11", 7, "m", "Italy", "Rome", "Hierarch, Western (pre-Schism)",
     "Domnus", "Q103545",
     "Bishop of Rome from 676 to 678, in the years before the Sixth Ecumenical Council. He restored the churches "
     "of the city and received the submission of the see of Ravenna to Rome. Saint Agathon succeeded him."),
    ("OS-2634", "Saint Stephen Uroš I, King of Serbia", "4-19", 13, "m", "Serbia", "Sopoćani", "Royal",
     "Uroš the Great", "Q73810",
     "King of Serbia from 1243 to 1276, the founder of the Sopoćani Monastery and the father of the holy kings "
     "Dragutin and Milutin. He reposed in 1277 as a monk, with the name Simeon."),
    ("OS-2772", "Righteous Bertha, Queen of Kent", "5-1", 7, "f", "United Kingdom", "Canterbury",
     "Righteous, Royal, Western (pre-Schism)", "", "Q238352",
     "A Christian princess of the Franks who married King Ethelbert of Kent and, by her faith and the church she "
     "kept at Canterbury, prepared the way for the mission of Saint Augustine and the conversion of the English."),
    ("OS-2753", "Martyrs Callinica and Aquilina of Lycia", "5-9", 3, "g", "Turkey", "Lycia", "Martyr",
     "Callinike | Kalliniki | Akylina", "",
     "Two women sent to seduce the martyr Christopher in Lycia. They were converted by his witness instead, and "
     "were martyred with him about the year 250."),
    ("OS-2648", "New Martyr Jaglika of Piva", "5-25", 20, "f", "Montenegro", "Piva", "New Martyr, Martyr",
     "Jaglika Pivska", "",
     "A young woman of the Piva region who ran into a burning house to die beside her family in the massacre of "
     "Doli Pivski in 1943. She is one of the New Martyrs of Piva, glorified in 2017."),
    ("OS-1262", "Martyred Fathers and Mothers of Atchara", "5-29", None, "g", "Georgia", "Adjara",
     "New Martyr, Martyr", "Martyrs of Adjara", "",
     "The Orthodox Christians of Atchara (Adjara) in Georgia who, long pressed to abandon the faith of their "
     "fathers, chose death rather than denial. Their names are not preserved."),
    ("OS-2982", "Saint Ovidius, Bishop of Braga", "6-3", 2, "m", "Portugal", "Braga",
     "Hierarch, Western (pre-Schism)", "Auditus", "Q2666814",
     "Venerated as one of the first bishops of Braga, remembered by tradition as a successor of the apostles' "
     "mission in that land. His Life was written down late, and his dates are uncertain."),
    ("OS-3010", "New Martyr Ia of Beijing", "6-11", 19, "f", "China", "Beijing", "New Martyr, Martyr",
     "Ia Wang | Ia Wen | Ia the Teacher", "",
     "The head teacher of the Orthodox mission school in Beijing. Seized in the Boxer uprising of 1900, she was "
     "nursed back to health by a neighbour, and was martyred when the Boxers returned. She is one of the 222 Holy "
     "Martyrs of China."),
    ("OS-2893", "Venerable Daniel the Black, the Iconographer", "6-13", 15, "m", "Russia", "Moscow", "Monastic",
     "Daniel Chorny | Daniil Chyorny", "Q901946",
     "A monk and iconographer of the Andronikov and Trinity monasteries, the elder companion of Saint Andrei "
     "Rublev, with whom he painted the frescoes of the Dormition Cathedral at Vladimir and of the Trinity-Sergius "
     "Lavra. He reposed about 1428."),
    ("OS-2790", "Hieromartyr Amphibalus of Britain", "6-25", 4, "m", "United Kingdom", "St Albans",
     "Hieromartyr, Martyr, Western (pre-Schism)", "Amphibalus the Priest", "Q671299",
     "The priest whom Saint Alban sheltered, and in whose place Alban gave himself up. He was later seized himself "
     "and martyred in Roman Britain, by tradition at Redbourn."),
    ("OS-2641", "New Hieromartyr Nestor of Mileševa", "6-28", 20, "m", "Serbia", "Mileševa",
     "Hieromartyr, New Martyr, Martyr, Monastic", "Nestor Trkulja", "",
     "Hegumen of the Mileševa Monastery, killed in 1941, in the Second World War. He is one of the New Martyrs of "
     "Dabar-Bosnia and Mileševa."),
    ("OS-2642", "New Hieromartyr Budimir of Dobrun", "6-28", 20, "m", "Bosnia and Herzegovina", "Dobrun",
     "Hieromartyr, New Martyr, Martyr", "Budimir Sokolović", "",
     "A Serbian priest of the Dobrun area, killed in the Second World War. He is one of the New Martyrs of "
     "Dabar-Bosnia and Mileševa."),
    ("OS-2643", "New Hieromartyr Seraphim of Pljevlja", "6-28", 20, "m", "Montenegro", "Pljevlja",
     "Hieromartyr, New Martyr, Martyr, Monastic", "Serafim Džarić", "",
     "Hegumen of the Holy Trinity Monastery near Pljevlja, killed in 1941, in the Second World War. He is one of "
     "the New Martyrs of Dabar-Bosnia and Mileševa."),
    ("OS-2870", "Martyr Theodosia, mother of Saint Procopius", "7-8", 4, "f", "Israel/Palestine", "Caesarea",
     "Martyr", "Theodosia of Caesarea", "",
     "The mother of the Great-martyr Procopius of Caesarea. A pagan who at first denounced her son, she was moved "
     "by the constancy of his sufferings, confessed Christ and was herself beheaded, about the year 303."),
    ("OS-2734", "Venerable Cronius of Nitria", "7-11", 4, "m", "Egypt", "Nitria", "Monastic", "Kronios",
     "Q109583139",
     "A monk of Nitria, associated with Saints Anthony and Macarius and known from the writings on the desert "
     "fathers."),
    ("OS-2649", "New Martyr Slobodan of Donja Kamenica", "7-14", 20, "m", "Bosnia and Herzegovina", "Donja Kamenica",
     "New Martyr, Martyr", "Slobodan Stojanović", "Q65196388",
     "A Serbian boy of Donja Kamenica, born in 1980 and killed in the Bosnian War in 1992. He is venerated "
     "locally."),
    ("OS-2800", "New Hieromartyr Milan Petković", "7-14", 20, "m", "Serbia", "", "Hieromartyr, New Martyr, Martyr",
     "Archpriest Milan Petković", "",
     "A Serbian archpriest of the Drina valley, numbered among the New Martyrs of the region and kept there "
     "together with the New Martyr Slobodan of Donja Kamenica."),
    ("OS-2801", "New Hieromartyr Timothy Popović", "7-14", 20, "m", "Serbia", "", "Hieromartyr, New Martyr, Martyr",
     "Archpriest Timotej Popović", "",
     "A Serbian archpriest, numbered among the New Martyrs of the Drina region and kept there together with the "
     "New Martyr Slobodan of Donja Kamenica."),
    ("OS-2885", "Venerable Arsenius of Agiofarango, in Crete", "7-14", 14, "m", "Greece", "Crete", "Monastic",
     "Arsenios of Crete", "",
     "A hesychast monk of Crete who taught Saint Gregory of Sinai the Jesus Prayer and the prayer of the heart, "
     "and so had a part in the hesychast revival of the fourteenth century."),
    ("OS-2671", "New Martyrs of Stara Zagora", "7-19", 19, "g", "Bulgaria", "Stara Zagora", "New Martyr, Martyr", "",
     "",
     "The Orthodox Christians of Stara Zagora killed in 1877, in the Russo-Turkish War."),
    ("OS-2650", "Venerable Jacob the New of Tuman", "8-8", 20, "m", "Serbia", "Tuman Monastery",
     "Monastic, Confessor", "Jakov Arsović | Radoje Arsović", "Q25462481",
     "A Serbian scholar, born Radoje Arsović and educated in Paris, who became a monk of the Tuman Monastery and "
     "was persecuted after the Second World War. He reposed in 1946."),
    ("OS-1691", "Saint Mary Syncletica", "8-11", 6, "f", "Turkey", "Constantinople", "Righteous",
     "Mary of senatorial rank", "",
     "A woman of high rank, healed through the Icon of the Saviour Not Made by Hands in the reign of the Emperor "
     "Tiberius."),
    ("OS-2798", "Saint Nikon the Great, Bishop of Arsinoe", "8-29", 4, "m", "Cyprus", "Arsinoe", "Hierarch",
     "Nikon of Arsinoe", "",
     "A bishop of Arsinoe in Cyprus, called the Great, who drew the young Saint Arcadius into the clergy. Arcadius "
     "succeeded him as bishop."),
    ("OS-2609", "Saint John of Râșca and Secu, Bishop of Roman", "8-30", 17, "m", "Romania", "Moldavia",
     "Hierarch, Monastic", "Ioan de la Râșca și Secu", "",
     "Bishop of Roman and a monk of the monasteries of Râșca and Secu in Moldavia. He reposed in 1685, and the "
     "Romanian Orthodox Church glorified him in 2008."),
    ("OS-2775", "Saint Salonius, Bishop of Geneva", "9-28", 5, "m", "Switzerland", "Geneva",
     "Hierarch, Western (pre-Schism)", "", "Q3079827",
     "A son of Saint Eucherius of Lyons, brought up at the monastery of Lérins, who became bishop of Geneva and "
     "took part in several councils of the Church in Gaul."),
    ("OS-1937", "Venerable Joseph of Bisericani", "10-1", 15, "m", "Romania", "Neamț", "Monastic", "", "",
     "A Romanian hermit, the founder of the Bisericani Monastery, who helped to form the monastic life of the "
     "Neamț region."),
    ("OS-2636", "Saint Paisius of Janjevo, Patriarch of Serbia", "10-2 10-3", 17, "m", "Serbia", "Peć",
     "Hierarch, Monastic", "Pajsije Janjevac | Paisius of Peć", "Q11142531",
     "Patriarch of Serbia from 1614 to 1647, who laboured under Ottoman rule to hold the Church together. He "
     "restored and adorned churches, gathered and copied manuscripts, and wrote the Life and the service of the "
     "Emperor Uroš. By tradition he consecrated Saint Basil of Ostrog. He was glorified in 2017."),
    ("OS-2138", "Venerable Pimen the Bulgarian, of Zographou", "11-3", 17, "m", "Greece", "Mount Athos", "Monastic",
     "Pimen Zografski", "Q12290699",
     "A Bulgarian monk and icon painter of the Zographou Monastery on Mount Athos, who reposed about 1620."),
    ("OS-2668", "New Hieromartyr Boris, Metropolitan of Nevrokop", "11-8", 20, "m", "Bulgaria", "Nevrokop",
     "Hieromartyr, New Martyr, Martyr, Hierarch", "Boris Razumov", "Q893810",
     "Metropolitan of Nevrokop, assassinated in 1948 and glorified as a hieromartyr by the Bulgarian Orthodox "
     "Church."),
    ("OS-2265", "Venerable-martyr Anna, disciple of Saint Stephen the New", "11-28", 8, "f", "Turkey",
     "Constantinople", "Martyr, Monastic", "", "",
     "A noblewoman who gave away all she had, became a nun under Saint Stephen the New, and endured persecution "
     "for the icons."),
    ("OS-2273", "Martyr Valerian", "11-29", 3, "m", "", "", "Martyr", "", "",
     "A martyr put to death by the sword about the year 274. No detailed Life of him survives."),
    ("OS-2730", "Martyr Nemesion of Alexandria", "12-19", 3, "m", "Egypt", "Alexandria", "Martyr", "", "Q108443069",
     "An Egyptian Christian put to death at Alexandria in the persecution of Decius, about the year 250, after he "
     "had been falsely accused of crimes."),
    ("OS-2738", "Venerable Theodore of Pherme", "12-27", 4, "m", "Egypt", "Pherme", "Monastic",
     "Theodore the Ascetic", "Q109583709",
     "A monk of the settlement of Pherme in the Egyptian desert, who appears often in the Sayings of the Desert "
     "Fathers."),
    ("OS-2779", "New Hieromartyr Gregory, Metropolitan of Kydonies", "before-cross", 20, "m", "Turkey", "Ayvalık",
     "Hieromartyr, New Martyr, Martyr, Hierarch", "Gregory Orologas", "Q5607097",
     "Metropolitan of Kydonies (Ayvalık), who stayed with his flock and was martyred in 1922, in the Asia Minor "
     "Catastrophe. He is kept with Saint Chrysostomos of Smyrna and the other hierarchs who died then."),
    ("OS-2780", "New Hieromartyr Ambrose, Metropolitan of Moschonisia", "before-cross", 20, "m", "Turkey",
     "Moschonisia", "Hieromartyr, New Martyr, Martyr, Hierarch", "Ambrosios Pleianthidis", "Q4741914",
     "Metropolitan of Moschonisia, buried alive with priests of his flock in 1922, in the Asia Minor Catastrophe. "
     "He is kept with Saint Chrysostomos of Smyrna and the other hierarchs who died then."),
    ("OS-2805", "Venerable Isaac, Priest of the Cells", "", 4, "m", "Egypt", "Kellia", "Monastic", "Isaac of Nitria",
     "Q31094040",
     "A desert father of Egypt, the foremost disciple of Abba Cronius, whom he succeeded as priest and elder of "
     "the settlement of the Cells near Nitria."),
    ("OS-2835", "Saint Anna, King of East Anglia", "", 7, "m", "United Kingdom", "East Anglia",
     "Royal, Western (pre-Schism)", "Onna", "Q559247",
     "King of the East Angles, who supported the mission of Saint Felix and was the father of a holy family, among "
     "them Saints Etheldreda, Sexburga and Withburga. He fell in battle against the pagan Mercians in 654."),
    ("OS-2855", "Venerable Gury Shalochsky", "", 17, "m", "Russia", "Novgorod", "Monastic", "Gurias of Shaloch", "",
     "By tradition he founded the hermitage of Sinozero, in the north of the Novgorod land, together with Saint "
     "Euphrosynus."),
    ("OS-2857", "Venerable Niphon of Kozhe Lake", "", 16, "m", "Russia", "Kozheozersk", "Monastic",
     "Niphon of Kozheozersk", "",
     "The elder and anchorite of Kozhe Lake, in the far north of Russia, who received Saint Serapion, tonsured him "
     "and shared with him the hermit's life from which the Kozheozersky Monastery grew. He reposed at Moscow while "
     "seeking land for the community."),
    ("OS-2864", "Venerable Antony of Choziba", "", 7, "m", "Israel/Palestine", "Choziba", "Monastic",
     "Anthony of Choziba", "Q75863094",
     "A monk of the Monastery of Choziba in the Judean desert, the disciple of Saint George the Chozebite and the "
     "writer of his Life. He left an eyewitness account of the Persian invasion of the Holy Land in 614."),
    ("OS-2868", "Venerable Cyril of Scythopolis", "", 6, "m", "Israel/Palestine", "Scythopolis", "Monastic", "",
     "Q1795183",
     "A monk of the Judean desert who wrote the Lives of the great monastic fathers of Palestine, among them "
     "Saints Euthymius, Sabbas and John the Silent: the chief source for their history."),
    ("OS-2871", "Saint Theotecnus, Bishop of Caesarea", "", 3, "m", "Israel/Palestine", "Caesarea", "Hierarch",
     "Theoteknus of Caesarea", "Q7782475",
     "Bishop of Caesarea in Palestine in the later third century. He set the Gospel and a sword before the soldier "
     "Marinus, who chose the Gospel and died a martyr."),
    ("OS-2877", "Righteous Aedesius, brother of Saint Frumentius", "", 4, "m", "Lebanon", "Tyre", "Righteous",
     "Aedesius of Ethiopia | Edesius", "",
     "The brother and companion of Saint Frumentius. Taken captive as a youth to the court of Aksum, he shared in "
     "the first preaching of the Gospel in Ethiopia, and then returned to Tyre, where he was ordained a priest."),
    ("OS-2910", "Saint Theophilus, Bishop of the Goths", "", 4, "m", "", "Gothia", "Hierarch",
     "Theophilus of Gothia", "Q28664566",
     "Bishop of the Goths, who took part in the First Ecumenical Council at Nicaea in 325 and signed its "
     "confession of faith."),
    ("OS-2913", "Venerable John the Acoemete", "", 5, "m", "Turkey", "Constantinople", "Monastic",
     "John the Sleepless", "",
     "Abbot of the Acoemetae, the Unsleeping Ones, who kept the divine services in unbroken succession day and "
     "night. He settled them on the Bosphorus, where their monastery became the great house of the order. Saint "
     "Marcellus succeeded him."),
    ("OS-2914", "Venerable Paul of Atroa", "", 9, "m", "Turkey", "Bithynia", "Monastic", "", "",
     "The founder of the monastic community of Atroa in Bithynia and the spiritual father of Saint Peter of Atroa, "
     "an ascetic and a defender of the holy icons."),
    ("OS-2915", "Venerable Sabbas of Atroa", "", 9, "m", "Turkey", "Bithynia", "Monastic", "Sabas of Atroa", "",
     "A monk of Atroa in Bithynia and a disciple of Saint Peter of Atroa, whose Life he wrote: a chief source for "
     "the monks of the iconoclast age."),
    # hagioi
    ("fathers-of-the-monastery-of-st-theodosius", "Holy Fathers slain at the Monastery of Saint Theodosius", "1-13",
     7, "g", "Israel/Palestine", "Judean Desert", "Martyr, Monastic", "", "",
     "Monks of the Monastery of Saint Theodosius in Palestine, killed when the Persians invaded in 614."),
    ("germanus-of-sagmata", "Venerable Germanus of Sagmata", "1-26", 16, "m", "Greece", "Boeotia", "Monastic",
     "Germanos of Sagmata", "",
     "An ascetic of the Sagmata Monastery in Boeotia, who lived from about 1480, in the years of Ottoman rule."),
    ("agathangelus-of-florina", "New Martyr Agathangelus of Florina", "2-17", 18, "m", "Greece", "Florina",
     "New Martyr, Martyr", "Agathangelos of Florina", "",
     "A young shoemaker from Florina who worked in Monastir (Bitola). When Christians there were forced to convert "
     "during Bayram, he went to Constantinople and obtained a decree against it. On his return he was seized, "
     "tortured and beheaded, in 1727."),
    ("christos-and-panagos-of-elis", "New Martyrs Christos the Priest and Panagos, of Elis", "3-9", 18, "g",
     "Greece", "Gastouni", "Hieromartyr, New Martyr, Martyr", "", "",
     "Panagos, a civic leader of Gastouni, and Christos, a priest from Andravida ordained in Patras, refused to "
     "renounce their faith and were beheaded by the Ottomans in 1716, Panagos on March 1 and Christos on March 9. "
     "Both were buried in the Church of Saint Nicholas in Gastouni."),
    ("arsenius-of-varnakova", "Venerable Arsenius of Varnakova", "5-8", 11, "m", "Greece", "Phocis", "Monastic",
     "Arsenios of Varnakova", "",
     "The founder, in 1077, of the Varnakova Monastery of the Theotokos in Phocis."),
    ("leo-of-methoni", "Venerable Leo of Methoni", "5-12", None, "m", "Greece", "Methoni", "Monastic",
     "Leon of Methoni", "",
     "An ascetic from Calabria in Italy. On a pilgrimage to the Holy Land he died at sea within sight of Methoni, "
     "and the sailors buried him on its shore. In the twelfth century Bishop Nicholas of Methoni translated his "
     "relics, and his veneration spread from there."),
    ("nicholas-kedrov", "New Hieromartyr Nicholas Kedrov", "5-15", 20, "m", "Russia", "Yaransk",
     "Hieromartyr, New Martyr, Martyr", "", "",
     "A priest at Yaransk in the Vyatka region, the father of sons who also became hieromartyrs: Archbishops "
     "Pachomius of Chernigov and Abercius of Zhitomir."),
    ("pachomius-kedrov-of-chernigov", "New Hieromartyr Pachomius (Kedrov), Archbishop of Chernigov", "5-15", 20, "m",
     "Ukraine", "Chernigov", "Hieromartyr, New Martyr, Martyr, Hierarch", "", "Q4347343",
     "Born Peter Kedrov in 1876, he became archbishop of Chernigov, was arrested again and again under the Soviet "
     "regime, and died in 1937. Archbishop Abercius of Zhitomir was his brother."),
    ("abercius-kedrov-of-zhitomir", "New Hieromartyr Abercius (Kedrov), Archbishop of Zhitomir", "5-15", 20, "m",
     "Ukraine", "Zhitomir", "Hieromartyr, New Martyr, Martyr, Hierarch", "Averky Kedrov", "Q786508",
     "Archbishop of Zhitomir, shot under the Soviet regime in 1937. Archbishop Pachomius of Chernigov was his "
     "brother."),
    ("john-arnaoutogiannis", "New Martyr John Arnaoutogiannis", "5-19", 19, "m", "Greece", "Crete",
     "New Martyr, Martyr", "John the Field Guard", "",
     "An Albanian soldier who was baptised, served as a field guard near Phaistos in Crete, and was martyred in "
     "1845."),
    ("arsenius-of-veria", "Hieromartyr Arsenius, Bishop of Veria", "5-28", 15, "m", "Greece", "Veria",
     "Hieromartyr, Martyr, Hierarch", "Arsenios of Veria", "",
     "Bishop of Veria about the turn of the fifteenth century, put to death at the Old Metropolis of the city."),
    ("kore-of-olympus", "Saint Kore of Olympus", "6-1", None, "f", "Greece", "Mount Olympus", "Righteous", "", "",
     "A young woman from the region of Ioannina who, by the tradition of Vrontou, fled to Mount Olympus rather "
     "than be taken by a Turkish agha."),
    ("synesios-of-konstamonitou", "Venerable-martyr Synesius of Konstamonitou", "6-12", 19, "m", "Greece",
     "Mount Athos", "New Martyr, Martyr, Monastic", "Synesios of Thessaloniki", "",
     "A monk of the Konstamonitou Monastery on Mount Athos, martyred at Thessaloniki with other monks of the "
     "monastery in the persecution that followed the outbreak of the Greek Revolution in 1821."),
    ("paul-of-ioannina", "Venerable-martyr Paul of Ioannina", "6-12", 19, "m", "Greece", "Ioannina",
     "New Martyr, Martyr, Monastic", "", "",
     "A monk from Ioannina, martyred at Thessaloniki about 1821."),
    ("timothy-the-new-of-thessaloniki", "Venerable-martyr Timothy the New, of Thessaloniki", "6-12", 19, "m",
     "Greece", "Thessaloniki", "New Martyr, Martyr, Monastic", "", "",
     "A monk martyred at Thessaloniki during the Greek War of Independence."),
    ("daniel-of-patras", "Venerable Daniel of the Castle of Patras", "6-23", 11, "m", "Greece", "Patras", "Monastic",
     "", "",
     "An ascetic of Patras in the eleventh century, a man of prayer whom Saint Nicetas of Thebes visited."),
    ("melo-of-kos", "Venerable Melo of Kos", "7-4", None, "f", "Greece", "Kos", "Monastic", "", "",
     "A woman ascetic of Kos, honoured at Vourina on the island."),
    ("sabbas-martyr-with-procopius", "Martyr Sabbas, companion of Saint Procopius", "7-8", 4, "m",
     "Israel/Palestine", "Caesarea", "Martyr", "", "",
     "A martyr put to the sword at Caesarea in Palestine, kept with the Great-martyr Procopius."),
    ("antiochus-and-nicostratus-the-tribunes", "Martyrs Antiochus and Nicostratus the Tribunes", "7-8", 4, "g",
     "Israel/Palestine", "Caesarea", "Martyr, Soldier", "", "",
     "Two tribunes put to the sword at Caesarea in Palestine together with the Great-martyr Procopius."),
    ("twelve-senatorial-women-of-caesarea", "Twelve Holy Women of Senatorial Rank, at Caesarea", "7-8", 4, "g",
     "Israel/Palestine", "Caesarea", "Martyr", "", "",
     "Twelve women of senatorial families, put to the sword at Caesarea in Palestine and kept with the "
     "Great-martyr Procopius."),
    ("george-the-sweet-of-thessaloniki", "Saint George the Sweet, Archbishop of Thessalonica", "7-10", 11, "m",
     "Greece", "Thessaloniki", "Hierarch", "George Glykys", "",
     "Archbishop of Thessalonica in the eleventh century, known as the Sweet. He is listed in the Synodikon of the "
     "Church of Thessalonica and painted in the main church of the Vatopedi Monastery. Little else is known of "
     "him."),
    ("agapius-and-porphyrius-of-thera", "Venerables Agapius and Porphyrius of Thera", "8-18", 19, "g", "Greece",
     "Santorini", "Monastic", "", "",
     "Two ascetics of the Kollyvades movement who founded a hermitage on Mesa Vouno in Santorini in the nineteenth "
     "century."),
    ("constantia-of-paphos", "Saint Constantia of Paphos", "8-25", 4, "f", "Cyprus", "Paphos", "Righteous", "", "",
     "A woman of Paphos and disciple of Saint Hilarion the Great, who kept watch at his grave."),
    ("lygeri-of-chios", "New Martyr Lygeri of Chios", "9-6", 19, "f", "Greece", "Chios", "New Martyr, Martyr", "",
     "",
     "Born in the early nineteenth century in the village of Anavatos on Chios. She refused to marry a Turkish "
     "ruler who wanted her, and on September 6, 1822 his men seized her. On the way she held on to a tree, "
     "declared that she would not deny Christ, and was beheaded."),
    ("kournoutas-of-achera", "Venerable Kournoutas of Achera", "9-12", None, "m", "Cyprus", "Achera", "Monastic", "",
     "",
     "One of the saints who came to Cyprus from Palestine. He lived as a hermit at Achera, near Agrokipia, and "
     "many ruined churches of the island bear his name."),
    ("basil-of-gortyna", "Saint Basil, Bishop of Gortyna", "9-16", 7, "m", "Greece", "Crete", "Hierarch", "", "",
     "Bishop of Gortyna in Crete, who took part in the Sixth Ecumenical Council in 680 and 681."),
    ("gereon-of-cologne", "Martyr Gereon of Cologne", "10-10", 4, "m", "Germany", "Cologne",
     "Martyr, Soldier, Western (pre-Schism)", "", "Q2142772",
     "By tradition an officer of the Theban Legion, put to death at Cologne with his companions in the early "
     "fourth century for refusing to sacrifice to the gods. The Basilica of Saint Gereon, built over their tomb in "
     "late Roman times, is one of the oldest churches in Germany."),
    ("leontius-of-vlacherna", "Venerable Leontius of Vlacherna", "bright-wednesday", 18, "m", "Greece", "Arcadia",
     "Monastic", "", "",
     "An ascetic from Stemnitsa who lived at Vlacherna in Arcadia before 1770."),
    ("agatharchos-of-lefkada", "Saint Agatharchus, Bishop of Lefkada, and five Fathers with him", "council-1", 4,
     "g", "Greece", "Lefkada", "Hierarch, Monastic", "Agatharchos of Lefkada", "",
     "Agatharchus, bishop of Lefkada, was one of the Fathers of the First Ecumenical Council at Nicaea in 325. By "
     "tradition five other Fathers of the Council, whose names are not known, followed him to Lefkada and lived "
     "there as ascetics on the slopes of Mount Skaros. Pilgrims come to their hermitage, on the road from "
     "Alexandros to Nikiana, on the Sunday of the Holy Fathers."),
    ("fanentes-of-kefalonia", "Venerables Gregory, Theodore and Leo of Kefalonia, the Fanentes", "all-saints", None,
     "g", "Greece", "Kefalonia", "Monastic", "", "",
     "Three ascetics who lived and died near Sami in eastern Kefalonia in the early Christian centuries. They are "
     "called the Fanentes, \"the revealed ones\", because their relics were revealed by a miracle long after their "
     "death. The Monastery of the Holy Fanentes was built there."),
    ("jeremiah-of-stylos", "New Martyr Jeremiah of Stylos", "matthew-2", 19, "m", "Greece", "Crete",
     "New Martyr, Martyr, Monastic", "", "",
     "A monk in charge of the dependency of the Monastery of Saint John the Theologian at Stylos in Crete, killed "
     "by the Turks in July 1821."),
    ("titius-justus-chloe-and-crispus-of-corinth", "Saints Titius, Justus, Chloe and Crispus of Corinth", "corinth",
     1, "g", "Greece", "Corinth", "Righteous", "", "",
     "Members of the first church of Corinth who worked with the Apostle Paul, among them Crispus, the ruler of "
     "the synagogue who came to faith, and Chloe, through whose people Paul learned of the quarrels in the "
     "Corinthian church. They are honoured together in Ancient Corinth."),
    ("gregory-of-neopatras", "Hieromartyr Gregory, Metropolitan of Neopatras", "before-annunciation", 18, "m",
     "Greece", "Hypati", "Hieromartyr, New Martyr, Martyr, Hierarch", "", "",
     "A native of Thebes who became metropolitan of Neopatras, today's Hypati. In 1711, on the eve of the "
     "Akathist, he was killed at the altar during the Divine Liturgy with the chalice in his hands."),
    ("george-of-gomati", "Venerable George of Gomati", "may-saturday", 19, "m", "Greece", "Chalkidiki", "Monastic",
     "", "",
     "A married miller of Gomati in Chalkidiki in the early nineteenth century, known for grinding grain for the "
     "poor without charge. After he lost his family in the turmoil of Ottoman rule, he withdrew to the mountain "
     "above his mill and lived there as an ascetic."),
    ("gervasios-of-gomati", "Venerable Gervasius of Gomati, Fool-for-Christ", "may-saturday", 19, "m", "Greece",
     "Mount Athos", "Monastic, Fool-for-Christ", "Gervasios of Karakallou", "",
     "Born in Gomati in Chalkidiki, he became a monk of the Karakallou Monastery on Mount Athos in the late "
     "eighteenth and early nineteenth centuries and lived as a fool for Christ, wandering the Holy Mountain."),
    ("six-virgin-martyrs-of-geroplatanos", "Six Virgin-martyrs of Geroplatanos", "may-sunday", 19, "g", "Greece",
     "Chalkidiki", "New Martyr, Martyr, Virgin", "", "",
     "Young women of Geroplatanos in Chalkidiki who, after the failed uprising of 1854, were shut in a mill with a "
     "seventh girl by Ottoman troops. The six refused to give up their faith and were burned alive."),
    ("john-of-messene", "Saint John, Bishop of Messene", "council-4", 5, "m", "Greece", "Messene", "Hierarch", "",
     "",
     "Bishop of Messene in the Peloponnese, who took part in the Fourth Ecumenical Council at Chalcedon in 451."),
    ("martyrius-of-gortyna", "Saint Martyrius, Bishop of Gortyna", "council-4", 5, "m", "Greece", "Crete",
     "Hierarch", "", "",
     "Bishop of Gortyna in Crete, who took part in the Fourth Ecumenical Council at Chalcedon in 451."),
    ("apostolos-zacharias-and-demetrios-of-moulia", "New Martyrs Apostolos, Zacharias and Demetrius of Moulia",
     "after-dormition", 19, "g", "Greece", "Crete", "New Martyr, Martyr", "", "",
     "Three Christians of Ano Moulia in central Crete, seized by Ottoman troops in 1867, during the Cretan revolt, "
     "and tortured and killed for refusing to change their faith. Their relics are kept in the village church of "
     "the Holy Apostles."),
    ("paul-of-gortyna", "Saint Paul, Bishop of Gortyna", "october-sunday", 4, "m", "Greece", "Crete", "Hierarch", "",
     "",
     "Bishop of Gortyna in Crete at the end of the persecutions, who asked the Emperor Constantine the Great for "
     "permission to translate the relics of the Ten Martyrs of Crete."),
    ("elias-of-gortyna", "Saint Elias, Archbishop of Gortyna", "council-7", 8, "m", "Greece", "Crete", "Hierarch",
     "", "",
     "Archbishop of Gortyna in Crete, who took part in the Seventh Ecumenical Council at Nicaea in 787, which "
     "restored the veneration of the icons."),
)]
