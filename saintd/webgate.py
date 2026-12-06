"""Web pages in English, for the web window.

With Translate web pages on, w3m reads pages through this small web server on your own
computer (127.0.0.1, behind a key no other program knows). It fetches each page, puts its
text into English with saintd's translator and points the page's links back through
itself, so the pages you go on to come in English too. A page already in English passes
through unchanged. A banner at the top says what was done, with links to the original and
to your web browser.

Translating is slow and free translators have a daily quota, so the page comes after a
few seconds with what is ready (the title and the main text first) and reloads by itself
when the rest is. Nothing is kept: the pages and their translations live in memory while
saintd runs."""

from __future__ import annotations

import html
import re
import secrets
import threading
import time
from collections import OrderedDict
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit

from .net import Cancelled, Http, NetError
from .translate import BACKEND_INFO, TranslationError

LANGUAGES = {
    "ru": "Russian", "uk": "Ukrainian", "be": "Belarusian", "bg": "Bulgarian", "sr": "Serbian", "mk": "Macedonian",
    "el": "Greek", "ka": "Georgian", "hy": "Armenian", "ro": "Romanian", "pl": "Polish", "cs": "Czech",
    "sk": "Slovak", "sl": "Slovenian", "hr": "Croatian", "bs": "Bosnian", "hu": "Hungarian", "de": "German",
    "fr": "French", "it": "Italian", "es": "Spanish", "pt": "Portuguese", "nl": "Dutch", "sv": "Swedish",
    "da": "Danish", "no": "Norwegian", "nb": "Norwegian", "fi": "Finnish", "et": "Estonian", "lv": "Latvian",
    "lt": "Lithuanian", "sq": "Albanian", "tr": "Turkish", "ar": "Arabic", "he": "Hebrew", "am": "Amharic",
    "la": "Latin", "ja": "Japanese", "zh": "Chinese", "ko": "Korean", "id": "Indonesian", "sw": "Swahili",
}
FIRST_WAIT = 6.0            # seconds a page waits for its translation before it comes as it is
AGAIN_WAIT = 2.0            # ... when it is asked again (a reload)
MAX_PAGE = 6_000_000        # bytes

_DROP = {"script", "style", "template"}                 # left out, with what is in them
_AS_IS = {"pre", "code", "kbd", "samp", "var", "textarea", "tt", "math"}      # their text is not translated
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track",
         "wbr", "keygen"}
_MAIN_ID = re.compile(r"^(content|mw-content-text|bodycontent|main|main-content|maincontent|article|primary|"
                      r"post|text|page-content)$", re.I)
_MAIN_CLASS = re.compile(r"\b(mw-parser-output|post-body|entry-content|article-body|post-content|article-text|"
                         r"field-item|text-content|main-content)\b", re.I)
_LETTER = re.compile(r"[^\W\d_]")
_SCRIPTS = {"cyrillic": re.compile(r"[Ѐ-ӿ]"), "greek": re.compile(r"[Ͱ-Ͽἀ-῿]"),
            "georgian": re.compile(r"[Ⴀ-ჿ]"), "armenian": re.compile(r"[԰-֏]"),
            "arabic": re.compile(r"[؀-ۿ]"), "hebrew": re.compile(r"[֐-׿]"),
            "ethiopic": re.compile(r"[ሀ-፿]")}
_SCRIPT_OF = {"ru": "cyrillic", "uk": "cyrillic", "be": "cyrillic", "bg": "cyrillic", "sr": "cyrillic",
              "mk": "cyrillic", "el": "greek", "ka": "georgian", "hy": "armenian", "ar": "arabic", "he": "hebrew",
              "am": "ethiopic"}
_ENGLISH = re.compile(r"\b(the|and|of|to|in|is|was|that|with|for|his|her|which|by|as|from)\b", re.I)


def language_name(code: str) -> str:
    return LANGUAGES.get(code, code)


def page_language(page: str, header: str = "") -> str:
    """The language of a page: from <html lang>, the Content-Language header or meta tag, or
    its letters. "en" for English, "" when it cannot be told."""
    m = re.search(r"<html\b[^>]*?\b(?:xml:)?lang\s*=\s*[\"']?([A-Za-z]{2,3})\b", page[:8000], re.I)
    if m is None:
        m = re.search(r"<meta\b[^>]*?http-equiv\s*=\s*[\"']?content-language[\"']?[^>]*?content\s*=\s*[\"']?"
                      r"([A-Za-z]{2,3})\b", page[:30000], re.I)
    code = m.group(1).lower() if m else re.split(r"[-_,; ]", header.strip() + " ")[0].lower()
    if code == "cu":                        # Church Slavonic: as near as a translator comes is Russian
        code = "ru"
    if code:
        return code
    return guess_language(re.sub(r"<[^>]+>", " ", page[:200_000]))


def guess_language(text: str) -> str:
    """The language its letters suggest ("" when the alphabet is Latin and the text is not English)."""
    sample = text[:30000]
    letters = len(_LETTER.findall(sample))
    if not letters:
        return ""
    counts = {name: len(rx.findall(sample)) for name, rx in _SCRIPTS.items()}
    script, n = max(counts.items(), key=lambda kv: kv[1])
    if n > letters * 0.3:
        if script == "cyrillic":
            if re.search(r"[ђћџљњј]", sample, re.I):
                return "sr"
            if len(re.findall(r"[іїєґ]", sample, re.I)) > n * 0.01:
                return "uk"
            return "ru"
        return {"greek": "el", "georgian": "ka", "armenian": "hy", "arabic": "ar", "hebrew": "he",
                "ethiopic": "am"}[script]
    words = max(1, len(re.findall(r"\w+", sample)))
    return "en" if len(_ENGLISH.findall(sample)) > words * 0.04 else ""


def _decode(raw: bytes, header_type: str) -> str:
    m = re.search(r"charset=[\"']?([\w-]+)", header_type or "", re.I) or \
        re.search(rb"<meta\b[^>]*?charset\s*=\s*[\"']?([\w-]+)", raw[:4096], re.I)
    names = []
    if m:
        name = m.group(1)
        names.append(name.decode("ascii", "replace") if isinstance(name, bytes) else name)
    names += ["utf-8", "cp1251" if len(re.findall(rb"[\xc0-\xff]", raw[:20000])) > 200 else "cp1252"]
    for name in names:
        try:
            return raw.decode(name)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", "replace")


class _Text:
    """A piece of text of the page, with the white space around it (in an attribute: its value)."""

    __slots__ = ("data", "core", "lead", "trail", "rank", "todo", "attr")

    def __init__(self, data: str, rank: int, attr: bool = False) -> None:
        self.data = data
        self.core = " ".join(data.split())
        self.lead = " " if data[:1].isspace() and not attr else ""
        self.trail = " " if data[-1:].isspace() and self.core and not attr else ""
        self.rank = rank                    # 0 the title, 1 the main text, 2 the rest
        self.todo = False
        self.attr = attr


class _Page(HTMLParser):
    """The page as pieces of markup and pieces of text, its links pointed through the gateway."""

    def __init__(self, base: str, link, form: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base = base
        self.link = link                    # address -> the address w3m follows
        self.form = form                    # where a GET form goes
        self.out: list = []
        self.texts: list[_Text] = []
        self.stack: list[tuple[str, bool, bool]] = []      # (tag, main, as is)
        self.drop: str | None = None
        self.main = self.as_is = 0
        self.in_title = False
        self.body_at: int | None = None
        self.title = ""

    # -- addresses
    def _abs(self, v: str) -> str:
        v = v.strip()
        if v.lower().startswith(("data:", "javascript:", "mailto:", "tel:", "#")):
            return v
        try:
            return urljoin(self.base, v)
        except ValueError:
            return v

    def _follow(self, v: str) -> str:
        a = self._abs(v)
        return self.link(a) if a.startswith(("http://", "https://")) else a

    # -- markup
    def _tag(self, tag: str, attrs, close: bool) -> None:
        if self.drop:
            return
        if tag in _DROP:
            if not close:
                self.drop = tag
            return
        d = {k: v for k, v in attrs}
        if tag == "base":
            if d.get("href"):
                self.base = self._abs(d["href"])
            return
        if tag == "meta":
            if "charset" in d or (d.get("http-equiv") or "").lower() == "content-type":
                return                          # the page goes to w3m in UTF-8
            if (d.get("http-equiv") or "").lower() == "refresh" and d.get("content"):
                d["content"] = re.sub(r"(?i)(url\s*=\s*['\"]?)([^'\";]+)",
                                      lambda m: m.group(1) + self._follow(m.group(2)), d["content"])
                attrs = list(d.items())
        hidden = ""
        out = []
        for k, v in attrs:
            if v is not None:
                if k.startswith("on") or k in ("srcset", "integrity", "nonce", "ping"):
                    continue
                if k == "href" and tag in ("a", "area"):
                    v = self._follow(v)
                elif (k == "src" and tag in ("iframe", "frame")) or (k == "longdesc"):
                    v = self._follow(v)
                elif k in ("src", "href", "poster", "lowsrc", "background", "data"):
                    v = self._abs(v)
                elif k == "action" and tag == "form":
                    continue
            out.append((k, v))
        if tag == "form":
            action = self._abs(d.get("action") or self.base)
            if (d.get("method") or "get").lower() == "get" and action.startswith(("http://", "https://")):
                out.append(("action", self.form))
                hidden = f'<input type="hidden" name="_saintd_action" value="{html.escape(action)}">'
            else:
                out.append(("action", action))
        said = ("alt",) if tag in ("img", "area") else ("value",) if tag == "input" and \
            (d.get("type") or "").lower() in ("submit", "button", "reset") else ()
        piece = f"<{tag}"
        for k, v in out:
            if v is None:
                piece += f" {k}"
            elif k in said and len(v.strip()) >= 2 and _LETTER.search(v):
                node = _Text(v, 1 if self.main else 2, attr=True)     # words the page shows: put into English
                node.todo = True
                self.texts.append(node)
                self.out += [piece + f' {k}="', node]
                piece = '"'
            else:
                piece += f' {k}="{html.escape(v)}"'
        self.out.append(piece + f"{' /' if close and tag in _VOID else ''}>" + hidden)
        if tag == "body" and self.body_at is None:
            self.body_at = len(self.out)
        if tag == "title":
            self.in_title = not close
        if close or tag in _VOID:
            return
        main = bool(_MAIN_ID.match(d.get("id") or "") or _MAIN_CLASS.search(d.get("class") or "")
                    or tag in ("main", "article") or (d.get("role") or "") == "main")
        as_is = tag in _AS_IS or (d.get("translate") or "").lower() == "no" or "notranslate" in (d.get("class") or "")
        self.stack.append((tag, main, as_is))
        self.main += main
        self.as_is += as_is

    def handle_starttag(self, tag, attrs):
        self._tag(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._tag(tag, attrs, True)

    def handle_endtag(self, tag):
        if self.drop:
            if tag == self.drop:
                self.drop = None
            return
        if tag in _DROP or tag == "base":
            return
        if tag == "title":
            self.in_title = False
        if any(t == tag for t, _, _ in self.stack):
            while self.stack:
                t, main, as_is = self.stack.pop()
                self.main -= main
                self.as_is -= as_is
                if t == tag:
                    break
        self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if self.drop or not data:
            return
        if self.in_title:
            self.title += data
        node = _Text(data, 0 if self.in_title else 1 if self.main else 2)
        if not self.as_is and len(node.core) >= 2 and _LETTER.search(node.core):
            node.todo = True
            self.texts.append(node)
        self.out.append(node)

    def handle_decl(self, decl):
        self.out.append(f"<!{decl}>")

    def handle_comment(self, data):
        pass

    def handle_pi(self, data):
        pass

    def unknown_decl(self, data):
        pass

    def render(self, said, banner: str) -> str:
        """The page, each piece of text as `said` has it (None: as it is), with the banner first."""
        parts = []
        for i, piece in enumerate(self.out):
            if i == self.body_at and banner:
                parts.append(banner)
            if isinstance(piece, str):
                parts.append(piece)
            else:
                t = said(piece) if piece.todo else None
                parts.append(html.escape(piece.data if t is None else piece.lead + t + piece.trail,
                                         quote=piece.attr))
        if self.body_at is None and banner:
            parts.insert(0, banner)
        return "".join(parts)


class _Job:
    """Putting one page into English, in the background: the title first, then the main text,
    then the rest."""

    def __init__(self, key: tuple, src: str, cores: list[str]) -> None:
        self.key, self.src, self.cores = key, src, cores
        self.total = sum(len(c) for c in cores) or 1
        self.done_chars = 0
        self.stop = threading.Event()
        self.done = threading.Event()
        self.error = ""                 # "quota", "off", or what went wrong
        self.started = time.monotonic()
        self.partial = False            # w3m was sent the page before all of it was in English

    def share(self) -> int:
        return min(100, round(100 * self.done_chars / self.total))


class Gateway:
    """The web server the web window's w3m reads pages through, to have them in English."""

    def __init__(self, cfg, translator, fetch_http: Http | None = None) -> None:
        self.cfg = cfg
        self.tr = translator
        self.http = fetch_http or Http(timeout=float(cfg["timeout"]), contact="", foreground=True)
        self.token = secrets.token_urlsafe(16)
        self.server: ThreadingHTTPServer | None = None
        self.port = 0
        self.lock = threading.Lock()
        self.pages: OrderedDict[str, tuple] = OrderedDict()     # address -> (final address, html, type, language, time)
        self.jobs: OrderedDict[tuple, _Job] = OrderedDict()
        self.last_page: tuple | None = None                     # the page w3m was sent last
        self.listener = None                                    # (event, key, job) for the web window
        self.on_browser = None                                  # address -> opened in the web browser?

    # ------------------------------------------------------------ the server
    def start(self) -> None:
        if self.server is not None:
            return
        gate = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *args) -> None:       # never write over the interface
                pass

            def do_GET(self) -> None:
                try:
                    gate._serve(self)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception as e:
                    try:
                        gate._send(self, 500, _message("saintd could not show the page", str(e)))
                    except Exception:
                        pass

            do_HEAD = do_GET

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, name="saintd-webgate", daemon=True).start()

    def stop(self) -> None:
        server, self.server = self.server, None
        with self.lock:
            for job in self.jobs.values():
                job.stop.set()
            self.jobs.clear()
            self.pages.clear()
        if server is not None:
            threading.Thread(target=server.shutdown, daemon=True).start()

    def address(self, url: str, original: bool = False) -> str:
        """The address w3m opens for a page: through the gateway, in English (or as it is)."""
        self.start()
        page, _, frag = url.partition("#")
        out = f"http://127.0.0.1:{self.port}/{self.token}/page?u={quote(page, safe='')}"
        return out + ("&o=1" if original else "") + (f"#{frag}" if frag else "")

    def _form_address(self) -> str:
        return f"http://127.0.0.1:{self.port}/{self.token}/form"

    def _browser_address(self, url: str) -> str:
        return f"http://127.0.0.1:{self.port}/{self.token}/browser?u={quote(url, safe='')}"

    # ------------------------------------------------------------ pages
    def fetch(self, url: str) -> tuple:
        """(final address, page text, content type, language) of a page, kept in memory a few minutes."""
        with self.lock:
            hit = self.pages.get(url)
            if hit is not None and time.monotonic() - hit[4] < 600:
                self.pages.move_to_end(url)
                return hit[:4]
        r = self.http.request("GET", url, timeout=20, retries=1, headers={
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5", "Accept-Language": "en, *;q=0.5"})
        ctype = r.headers.get("content-type", "")
        final = str(r.url)
        if "html" not in ctype.lower():
            item = (final, "", ctype, "")
        else:
            raw = r.content[:MAX_PAGE]
            page = _decode(raw, ctype)
            item = (final, page, ctype, page_language(page, r.headers.get("content-language", "")))
        with self.lock:
            self.pages[url] = (*item, time.monotonic())
            while len(self.pages) > 16:
                self.pages.popitem(last=False)
        return item

    def _serve(self, req: BaseHTTPRequestHandler) -> None:
        parts = urlsplit(req.path)
        prefix = f"/{self.token}/"
        if not parts.path.startswith(prefix):
            self._send(req, 404, _message("Not found", ""))
            return
        what = parts.path[len(prefix):]
        q = parse_qs(parts.query, keep_blank_values=True)
        if what == "form":
            action = q.pop("_saintd_action", [""])[0]
            rest = urlencode([(k, v) for k, vs in q.items() for v in vs])
            url = action.split("#")[0].split("?")[0] + ("?" + rest if rest else "")
            original = False
        else:
            url = q.get("u", [""])[0]
            original = q.get("o", [""])[0] == "1"
        if not url.startswith(("http://", "https://")):
            self._send(req, 400, _message("Not a web address", url))
            return
        if what == "browser":
            ok = False
            if self.on_browser is not None:
                try:
                    ok = self.on_browser(url)
                except Exception:
                    ok = False
            body = (f"<p>{'saintd opened it in your web browser' if ok else 'No web browser opened it'}: "
                    f"{html.escape(url)}</p><p>Press <b>B</b> to go back to the page.</p>")
            self._send(req, 200, _message("Your web browser", "", body))
            return
        if what not in ("page", "form"):
            self._send(req, 404, _message("Not found", ""))
            return
        try:
            final, page, ctype, lang = self.fetch(url)
        except (NetError, Cancelled) as e:
            body = (f"<p>{html.escape(str(e) or 'It did not answer')}.</p><p><a href=\"{html.escape(url)}\">Try it "
                    f"without saintd's translation</a> · <a href=\"{html.escape(self._browser_address(url))}\">Open it "
                    f"in your web browser</a></p>")
            self._send(req, 502, _message("The page did not open", "", body))
            return
        if not page:                                    # not a web page: w3m reads it itself
            req.send_response(302)
            req.send_header("Location", final)
            req.end_headers()
            return
        self._send(req, 200, self.render(url, final, page, lang, original))

    def render(self, url: str, final: str, page: str, lang: str, original: bool) -> str:
        """The page for w3m: in English (as far as the translator has come), or as it is."""
        doc = _Page(final, self.address, self._form_address())
        try:
            doc.feed(page)
            doc.close()
        except Exception:
            pass
        key = (url, original)
        self.last_page = key
        name = language_name(lang)
        share = 0
        if lang in ("en", "") or not doc.texts:
            status, out = "english", doc.render(lambda n: None, "")
        elif original:
            status, out = "original", doc.render(lambda n: None, self._banner(url, "original", name))
        else:
            src = lang
            backend = BACKEND_INFO.get(self.cfg["translator"], ("the translator",))[0]
            if not self.tr.available():
                status = "quota" if self.tr.quota_hit else "off"
            else:
                job = self._job(key, src, doc.texts)
                job.done.wait(FIRST_WAIT if job.started > time.monotonic() - 0.5 else AGAIN_WAIT)
                status = "done" if job.done.is_set() and not job.error else job.error or "working"
                job.partial = status == "working"
                share = job.share()
            out = doc.render(lambda n: self._known(src, n.core), self._banner(url, status, name, backend, share))
        if self.listener is not None:
            try:
                self.listener("page", key, share, status, False)
            except Exception:
                pass
        return out

    def _known(self, src: str, core: str) -> str | None:
        try:
            return self.tr.translate(core, src, "en", cached_only=True, keep=False) or None
        except Exception:
            return None

    def _banner(self, url: str, state: str, name: str, backend: str = "", share: int = 0) -> str:
        e = html.escape
        orig = f'<a href="{e(self.address(url, original=True))}">Show the original</a>'
        english = f'<a href="{e(self.address(url))}">Put it into English</a>'
        browser = f'<a href="{e(self._browser_address(url))}">Open in your web browser</a>'
        if state == "done":
            text = f"In English, from {name}: machine translation by {e(backend)}. {orig} · {browser}"
        elif state == "working":
            text = (f"Putting the page into English, from {name} ({e(backend)}): {share}% so far. It comes again by "
                    f"itself when the rest is ready. {orig} · {browser}")
        elif state == "original":
            text = f"The page as it is, in {name}. {english} · {browser}"
        elif state == "quota":
            text = (f"Only part of the page is in English: {e(backend)}'s free daily quota is used up. Settings → "
                    f"Translation can add an e-mail address (ten times as much) or choose another translator. "
                    f"{orig} · {browser}")
        elif state == "off":
            text = f"The page is in {name}; saintd's translator is off (Settings → Translation). {browser}"
        else:
            text = (f"Only part of the page is in English: the translator did not answer ({e(state)}). R tries "
                    f"again. {orig} · {browser}")
        return f"<p><b>saintd:</b> {text}</p><hr>"

    # ------------------------------------------------------------ translating
    def _job(self, key: tuple, src: str, texts: list[_Text]) -> _Job:
        with self.lock:
            job = self.jobs.get(key)
            if job is not None and not (job.done.is_set() and job.error and job.error != "quota"):
                self.jobs.move_to_end(key)
                return job                      # running, or done (a failed one starts again)
            seen, cores = set(), []
            for node in sorted(texts, key=lambda n: n.rank):
                if node.core not in seen and self._known(src, node.core) is None:
                    seen.add(node.core)
                    cores.append(node.core)
            job = _Job(key, src, cores)
            self.jobs[key] = job
            running = [j for j in self.jobs.values() if not j.done.is_set() and j is not job]
            for old in running[:-1]:            # two at most: the page before goes on, older ones stop
                old.stop.set()
            while len(self.jobs) > 24:
                self.jobs.popitem(last=False)
        if not cores:
            job.done.set()
        else:
            threading.Thread(target=self._work, args=(job,), name="saintd-web-translate", daemon=True).start()
        return job

    def _work(self, job: _Job) -> None:
        limit = max(100, self.tr.limit(job.src))
        i, n, failures = 0, len(job.cores), 0
        last_note = 0.0
        while i < n and not job.stop.is_set():
            if not self.tr.available():
                job.error = "quota" if self.tr.quota_hit else "off"
                break
            batch = [job.cores[i]]
            size = len(batch[0])
            i += 1
            while size <= limit and i < n and size + 1 + len(job.cores[i]) <= limit:
                batch.append(job.cores[i])
                size += 1 + len(job.cores[i])
                i += 1
            try:
                self._translate(batch, job.src, limit)
                failures = 0
            except TranslationError as e:
                if self.tr.quota_hit:
                    job.error = "quota"
                    break
                failures += 1
                if failures >= 3:
                    job.error = str(e) or "no answer"
                    break
            except Cancelled:
                job.error = "stopped"
                break
            except Exception as e:
                job.error = str(e) or e.__class__.__name__
                break
            job.done_chars += size
            if self.listener is not None and time.monotonic() - last_note > 0.5:
                last_note = time.monotonic()
                self._tell("progress", job)
        if job.stop.is_set() and not job.error:
            job.error = "stopped"
        job.done.set()
        self._tell("done", job)

    def _tell(self, event: str, job: _Job) -> None:
        """Tell the web window: event "progress" or "done", the page, how far, what went wrong,
        and whether w3m has only part of the page in English (then it should load it again)."""
        if self.listener is not None:
            try:
                self.listener(event, job.key, job.share(), job.error, job.partial)
            except Exception:
                pass

    def _translate(self, batch: list[str], src: str, limit: int) -> None:
        tr = self.tr
        if len(batch) > 1:
            out = tr.translate("\n".join(batch), src, "en", keep=False) or ""
            lines = out.split("\n")
            if len(lines) == len(batch):
                for core, line in zip(batch, lines):
                    if line.strip():
                        tr.session[(src, "en", core)] = line.strip()
                return
        for core in batch:                      # one by one (a long one in sentences)
            if len(core) <= limit:
                tr.translate(core, src, "en", keep=False)
                continue
            pieces = tr._chunks(core, limit)
            done = [tr.translate(p, src, "en", keep=False) for p in pieces]
            if all(done):
                tr.session[(src, "en", core)] = " ".join(d.strip() for d in done)

    # ------------------------------------------------------------ answers
    @staticmethod
    def _send(req: BaseHTTPRequestHandler, status: int, body: str) -> None:
        data = body.encode("utf-8")
        req.send_response(status)
        req.send_header("Content-Type", "text/html; charset=utf-8")
        req.send_header("Content-Length", str(len(data)))
        req.send_header("Cache-Control", "no-store")
        req.end_headers()
        if req.command != "HEAD":
            req.wfile.write(data)


def _message(title: str, text: str, body: str = "") -> str:
    return (f'<html><head><meta charset="utf-8"><title>{html.escape(title)}</title></head><body>'
            f"<h1>{html.escape(title)}</h1>{('<p>' + html.escape(text) + '</p>') if text else ''}{body}</body></html>")


__all__ = ["Gateway", "page_language", "guess_language", "language_name"]
