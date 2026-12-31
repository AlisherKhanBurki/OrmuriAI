"""The books are served in ranges, and nothing outside data/books.json can be fetched."""
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import server  # noqa: E402


@pytest.fixture(scope="module")
def base():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def get(url, **headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def test_every_section_of_every_book_opens(base):
    assert len(server.BOOKS) == 25 == len({b["id"] for b in server.BOOKS})
    for b in server.BOOKS:
        assert b["pages"] == sum(p["pages"] for p in b["parts"])
        assert b["shelf"] in ("ormuri", "learn", "history", "research") and b["lang"] and 1 <= b.get("start", 1) <= b["pages"]
        assert os.path.exists(os.path.join(server.FRONTEND_DIR, "covers", b["id"] + ".webp"))
        for i, p in enumerate(b["parts"]):
            code, h, data = get(f"{base}/books/{b['id']}/{i}", Range="bytes=0-9")
            assert code == 206 and len(data) == 10 and data.startswith(b"%PDF" if p["type"] == "pdf" else b"\xff\xd8")


def test_every_cover_is_saved_for_offline_use():
    with open(os.path.join(server.FRONTEND_DIR, "sw.js"), encoding="utf-8") as f:
        sw = f.read()
    assert all(f"'/covers/{b['id']}.webp'" in sw for b in server.BOOKS)


def test_every_word_of_the_day_is_found():
    with open(os.path.join(server.BASE_DIR, "data", "daily.json"), encoding="utf-8") as f:
        assert len(server.DAILY) == len(json.load(f)) == len(set(server.DAILY)) > 100
    assert all(server.K.entries[i]["ur"] and server.K.entries[i]["ipa"] for i in server.DAILY)


def test_practice_uses_the_words_of_the_dictionary():
    with open(os.path.join(server.BASE_DIR, "data", "practice.json"), encoding="utf-8") as f:
        course = json.load(f)
    entries, verbs = server.K.entries, {v["id"]: v["infinitive"] for v in server.verbs({})["verbs"]}

    def example(ref):
        n, i = ref.split(".")
        return " ".join(entries[int(n)]["ex"][int(i)]["or"].split())
    seen = {}
    for topic in course["topics"]:
        assert len(topic["name"]) == 3 and all(topic["name"]) and len(topic["words"]) >= 5
        for key, word, *sense in topic["words"]:
            assert word == (entries[key]["hw"] if isinstance(key, int) else verbs[key[2:]] if key.startswith("v:") else example(key[2:]))
            assert len(sense) == 3 and all(sense) and key not in seen
            seen[key] = word
    for key, ref, *sense in course["gaps"]:
        assert seen[key] in [re.sub(r"[^\w\u064b-\u065f]", "", w) for w in example(ref).split()] and len(sense) == 3 and all(sense)
    assert all(len(pair) == 2 and set(pair) <= set(seen) for pair in course["apart"])
    assert all(w["ipa"] for t in server.PRACTICE["topics"] for w in t["words"])


def test_ranges(base):
    url = f"{base}/books/ormuri-language/0"
    code, h, whole = get(url)
    assert code == 200 and h["Accept-Ranges"] == "bytes"
    assert get(url, Range="bytes=100-199")[2] == whole[100:200]
    assert get(url, Range="bytes=-50")[2] == whole[-50:]
    assert get(url, Range=f"bytes={len(whole)}-")[0] == 416


@pytest.mark.parametrize("path", ["/books/ormuri-language/9", "/books/nope/0", "/books/../server.py", "/books/ormuri-language/..%2f..%2f.env", "/books/"])
def test_nothing_else_is_served(base, path):
    assert get(base + path)[0] == 404
