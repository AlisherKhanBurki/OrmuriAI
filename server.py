"""
Ormuri AI web server: static frontend + JSON API. Standard library only.

  POST /api/ask         {prompt, language, history[], mode?}  → server-sent events: stage…, then result or error
  POST /api/generate    same body, one JSON answer
  POST /api/check       {text}           rule check of an Ormuri sentence
  POST /api/build       {frame}          one clause built by the grammar rules
  GET  /api/dictionary  ?q=&class=&offset=   |  ?id=
  GET  /api/verbs       |  ?id=eat
  GET  /api/corpus      |  ?work=&item=  |  ?q=
  GET  /api/books       the original books and their sections
  GET  /books/ID/N      file of section N, in ranges
  GET  /api/offline     all of the above without the AI, for phones without internet
  GET  /api/status
"""
import gzip
import json
import os
import re
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from ormuri import grammar, llm, offline
from ormuri.pipeline import CORE, MODES, Tutor
from ormuri.text import fold

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
PORT = int(os.environ.get("PORT", 8080))
MAX_BODY, MAX_PROMPT = 64_000, 2_000
PAGE = 40
BUILDER_PLACES = ("house", "village", "mountain", "field")
BUILDER_NOUNS = ("man", "woman", "boy", "girl", "mother", "father", "brother", "sister", "son", "daughter", "dog", "cat", "guest", "bread", "milk", "tea", "meat", "water",
                 "letter", "word", "money", "work", "door", "name", *BUILDER_PLACES)
TUTOR = Tutor()
K = TUTOR.k
with open(os.path.join(BASE_DIR, "data", "books.json"), encoding="utf-8") as _f:
    BOOKS = [b for b in json.load(_f) if all(os.path.exists(os.path.join(BASE_DIR, p["file"])) for p in b["parts"])]


def _daily():
    """Entries for the word of the day, chosen by hand in data/daily.json."""
    with open(os.path.join(BASE_DIR, "data", "daily.json"), encoding="utf-8") as f:
        found = [next((e["id"] for e in K.entries if e["hw"] == w and e["en"].startswith(en)), None) for w, en in json.load(f)]
    return [i for i in found if i is not None]


DAILY = _daily()


def _practice():
    """The course of the Practice page. data/practice.json has the chosen words with short meanings, the gaps: sentences in which one of them is hidden,
    and the pairs so close in meaning that they must not stand apart as right and wrong.
    A word is an entry number, "v:" and a verb, or "x:" and an example sentence (entry number.position)."""
    with open(os.path.join(BASE_DIR, "data", "practice.json"), encoding="utf-8") as f:
        course = json.load(f)

    def example(ref):
        n, i = ref.split(".")
        return K.entries[int(n)]["ex"][int(i)]

    def ipa(key):
        if isinstance(key, int):
            return K.entries[key]["ipa"]
        return TUTOR.verb_table(key[2:])["ipa"] if key.startswith("v:") else example(key[2:])["ipa"]
    return {"topics": [{"id": t["id"], "name": t["name"], "words": [{"k": k, "w": w, "ipa": ipa(k), "m": m} for k, w, *m in t["words"]]} for t in course["topics"]],
            "gaps": [{"k": k, "or": " ".join(example(ref)["or"].split()), "ipa": example(ref)["ipa"], "m": m} for k, ref, *m in course["gaps"]],
            "apart": course["apart"]}


PRACTICE = _practice()


class BadRequest(ValueError):
    pass


def ask(body, progress=lambda *a, **k: None):
    prompt = body.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise BadRequest("Please type a question or a sentence first.")
    if len(prompt) > MAX_PROMPT:
        raise BadRequest(f"Please keep it under {MAX_PROMPT:,} characters.")
    history = [h[:700] for h in body.get("history") or [] if isinstance(h, str)]
    started = time.time()
    result = TUTOR.answer(prompt.strip(), body.get("mode") or "auto", body.get("language") or "auto", history, (body.get("shown") or [])[-400:] if isinstance(body.get("shown"), list) else [], progress)
    result["seconds"] = round(time.time() - started, 1)
    return result


def problem(exc):
    if isinstance(exc, BadRequest):
        return {"success": False, "error": str(exc), "code": "bad_request"}
    if isinstance(exc, llm.LLMError):
        if exc.quota:
            return {"success": False, "code": "quota", "error": "The daily or per-minute limit of the language model is used up. Please try again in a minute."}
        return {"success": False, "code": "model", "error": "The language model did not answer. Please try again."}
    print(f"[server] {type(exc).__name__}: {exc}", flush=True)
    return {"success": False, "code": "server", "error": "Something went wrong on the server. Please try again."}


def check(body):
    text = body.get("text")
    if not isinstance(text, str) or not text.strip():
        raise BadRequest("Please type an Ormuri sentence first.")
    text = text.strip()[:MAX_PROMPT]
    return {"success": True, **TUTOR.annotate(text), **TUTOR.checker.check(text)}


def _phrase(spec):
    """Noun phrase chosen in the sentence builder, with gender from the evidence."""
    if not isinstance(spec, dict) or not isinstance(spec.get("word"), str):
        return None
    return {"word": spec["word"], "gender": K.gender(spec["word"]), "pl": bool(spec.get("pl")),
            "poss": spec.get("poss") if spec.get("poss") in grammar.PERSONS else None}


def build(body):
    f = body.get("frame")
    if not isinstance(f, dict):
        raise BadRequest("frame missing")
    subject = f.get("subject") or {}
    frame = {"subject": _phrase(subject) or {"person": subject.get("person"), "gender": subject.get("gender")},
             "verb": f.get("verb"), "tense": f.get("tense") or "present", "negative": bool(f.get("negative")), "object": _phrase(f.get("object"))}
    if f.get("time") in CORE:
        frame["time"] = CORE[f["time"]]
    place = f.get("place") or {}
    if place.get("word") and place.get("rel") in grammar.RELATION:
        frame["place"] = {"word": place["word"], "rel": place["rel"]}
    try:
        text = grammar.build(frame, K.plural)
    except grammar.CannotBuild as why:
        return {"success": False, "error": str(why)}
    except (KeyError, TypeError, IndexError, AttributeError):
        raise BadRequest("incomplete frame")
    return {"success": True, **TUTOR.annotate(text), "check": TUTOR.checker.check(text)}


def dictionary(q):
    if "id" in q:
        n = int(q["id"]) if q["id"].isdigit() else -1
        return {"entry": TUTOR.entry(K.entries[n], full=True)} if 0 <= n < len(K.entries) else None
    cls, offset = q.get("class") or None, int(q["offset"]) if q.get("offset", "").isdigit() else 0
    if q.get("q", "").strip():
        hits = K.search(q["q"][:100], 400, cls)
    else:
        hits = [e for e in K.entries if not cls or e["class"] == cls]
    return {"total": len(hits), "offset": offset, "entries": [TUTOR.entry(e) for e in hits[offset: offset + PAGE]]}


def verbs(q):
    if "id" in q:
        return TUTOR.verb_table(q["id"])
    names = ["be"] + list(grammar.VERBS)
    return {"verbs": [{"id": n, "en": v["en"], "ur": v["ur"], "infinitive": v["inf"]}
                      for n, v in ((n, grammar.VERBS_BE if n == "be" else grammar.VERBS[n]) for n in names)],
            "nouns": [{"en": en, "word": w, "gender": K.gender(w)} for en, w in CORE.items() if en in BUILDER_NOUNS],
            "times": {t: CORE[t] for t in ("today", "tomorrow", "yesterday", "now", "always")}, "places": list(BUILDER_PLACES)}


def corpus(q):
    works = list(K.corpus.values())
    if q.get("q", "").strip():
        needle, hits = fold(q["q"].strip()), []
        for w in works:
            for it in w["items"]:
                for line in it["text"].split("\n"):
                    if needle in fold(line):
                        hits.append({"work": w["id"], "work_title": w["title"], "item": it["id"], "title": it["title"], "line": line.strip()[:300]})
                        if len(hits) >= 60:
                            return {"hits": hits, "more": True}
        return {"hits": hits, "more": False}
    if "work" in q:
        work = next((w for w in works if w["id"] == q["work"]), None)
        if not work:
            return None
        if "item" in q:
            return next(({"work": work["title"], **it} for it in work["items"] if str(it["id"]) == q["item"]), None)
        return {**{k: v for k, v in work.items() if k != "items"}, "items": [{"id": i["id"], "title": i["title"], "size": len(i["text"])} for i in work["items"]]}
    return {"works": [{**{k: v for k, v in w.items() if k != "items"}, "count": len(w["items"])} for w in works]}


def books(_):
    return {"books": [{**b, "parts": [{**{k: v for k, v in p.items() if k != "file"}, "url": f"/books/{b['id']}/{i}", "name": os.path.basename(p["file"])}
                                      for i, p in enumerate(b["parts"])], "bytes": sum(os.path.getsize(os.path.join(BASE_DIR, p["file"])) for p in b["parts"])} for b in BOOKS]}


def status(_):
    works = K.corpus
    return {"status": "online", "ai": bool(llm.POOL.keys), "model": llm.MODEL, "entries": len(K.entries),
            "running_words": sum(K.count.values()), "works": len(works), "books": len(BOOKS), "verbs": len(grammar.VERBS) + 1, "modes": list(MODES), "offline_version": offline.VERSION, "daily": DAILY}


GET = {"/api/status": status, "/api/dictionary": dictionary, "/api/verbs": verbs, "/api/corpus": corpus, "/api/books": books, "/api/practice": lambda q: PRACTICE}
POST = {"/api/generate": ask, "/api/check": check, "/api/build": build}


def offline_file():
    return offline.packed(TUTOR, lambda: {"status": status({}), "verbs": verbs({}), "books": books({}), "corpus": corpus({}), "practice": PRACTICE})


class Handler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".mjs": "text/javascript", ".webp": "image/webp", ".woff2": "font/woff2", ".json": "application/json", ".svg": "image/svg+xml"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=FRONTEND_DIR, **kwargs)

    def log_message(self, fmt, *args):
        if "/api/" in str(args[0] if args else ""):
            super().log_message(fmt, *args)

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        if not self.path.startswith(("/api/", "/books/")):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api/offline":
            return self.send_offline()
        if url.path in GET:
            try:
                data = GET[url.path]({k: v[0] for k, v in parse_qs(url.query).items()})
            except Exception as exc:
                return self.send_json(problem(exc), 500)
            return self.send_json(data if data is not None else {"error": "Not found"}, 200 if data is not None else 404)
        if url.path.startswith("/api/"):
            return self.send_json({"error": "Not found"}, 404)
        if url.path.startswith("/books/"):
            return self.send_book(url.path)
        return super().do_GET()

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if not 0 < size <= MAX_BODY:
            self.close_connection = True
            return self.send_json({"success": False, "code": "bad_request", "error": "The request is empty or too large."}, 400)
        raw = self.rfile.read(size)
        try:
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self.send_json({"success": False, "code": "bad_request", "error": "The request is not valid JSON."}, 400)
        if path == "/api/ask":
            return self.stream(body)
        if path not in POST:
            return self.send_json({"error": "Not found"}, 404)
        try:
            self.send_json(POST[path](body))
        except (BrokenPipeError, ConnectionError):
            pass
        except Exception as exc:
            self.send_json(problem(exc), 400 if isinstance(exc, BadRequest) else 503 if isinstance(exc, llm.LLMError) else 500)

    def stream(self, body):
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()

        def send(event, data):
            self.wfile.write(f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8"))
            self.wfile.flush()

        try:
            send("result", ask(body, lambda stage, **info: send("stage", {"stage": stage, **info})))
        except (BrokenPipeError, ConnectionError):
            pass  # the reader closed the page
        except Exception as exc:
            try:
                send("error", problem(exc))
            except OSError:
                pass

    def send_book(self, path):
        """Only files listed in data/books.json; in ranges, so a reader fetches just the page it shows."""
        m = re.fullmatch(r"/books/([\w-]+)/(\d{1,3})", path)
        book = next((b for b in BOOKS if m and b["id"] == m[1]), None)
        if not book or int(m[2]) >= len(book["parts"]):
            return self.send_json({"error": "Not found"}, 404)
        part = book["parts"][int(m[2])]
        with open(os.path.join(BASE_DIR, part["file"]), "rb") as f:
            size = os.fstat(f.fileno()).st_size
            start, end, code = 0, size - 1, 200
            r = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
            if r and (r[1] or r[2]):
                start = int(r[1]) if r[1] else max(0, size - int(r[2]))
                end = min(int(r[2]), size - 1) if r[1] and r[2] else size - 1
                code = 206
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
            self.send_response(code)
            self.send_header("Content-Type", "application/pdf" if part["type"] == "pdf" else "image/jpeg")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Cache-Control", "public, max-age=86400")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0 and (chunk := f.read(min(65536, left))):
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionError):
                self.close_connection = True  # the reader turned the page

    def send_offline(self):
        data = offline_file()
        plain = "gzip" not in (self.headers.get("Accept-Encoding") or "")
        data = gzip.decompress(data) if plain else data
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("X-Offline-Version", offline.VERSION)
        if not plain:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if len(body) > 2000 and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            body = gzip.compress(body, 5)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def run_server(port=PORT):
    ThreadingHTTPServer.request_queue_size = 128  # the default of 5 refuses visitors who arrive at the same moment
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"Ormuri AI on http://localhost:{port}  ({len(K.entries):,} dictionary entries, {len(llm.POOL.keys)} API keys, model {llm.MODEL})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    run_server(int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else PORT)
