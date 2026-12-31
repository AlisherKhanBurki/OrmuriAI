"""The phone copy (frontend/offline.js) must answer exactly like the server."""
import itertools
import json
import os
import random
import shutil
import subprocess
import sys
from urllib.parse import parse_qs, urlencode, urlparse

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gzip  # noqa: E402

import server  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


@pytest.fixture(scope="module")
def phone(tmp_path_factory):
    folder = tmp_path_factory.mktemp("offline")
    (folder / "bundle.json").write_bytes(gzip.decompress(server.offline_file()))

    def run(requests):
        (folder / "requests.json").write_text(json.dumps(requests, ensure_ascii=False), encoding="utf-8")
        out = subprocess.run(["node", os.path.join(HERE, "offline_run.js"), str(folder / "bundle.json"), str(folder / "requests.json")], capture_output=True, timeout=120)
        assert out.returncode == 0, out.stderr.decode("utf-8", "replace")[-2000:]
        return json.loads(out.stdout)
    return run


def compare(phone, requests):
    def ask(path, body):
        url = urlparse(path)
        if body is not None:
            return server.POST[url.path](body)
        return server.GET[url.path]({k: v[0] for k, v in parse_qs(url.query).items()})
    bad = []
    for (path, body), got in zip(requests, phone(requests)):
        want = json.loads(json.dumps(ask(path, body)))
        if got != want:
            bad.append((path, body, want, got))
    assert not bad, f"{len(bad)} of {len(requests)} differ, first: {bad[0]}"


def test_dictionary(phone):
    rnd = random.Random(1)
    entries = server.K.entries
    queries = ["water", "to go", "go", "Bread", "houses", "wok", "پانی", "وک", "نوړ", "ماں", "کرنا", "x", "؟", "name", "زه", "big man", "  house "]
    for e in rnd.sample(entries, 150):
        queries += [e["hw"], e["en"].split(",")[0][:40], e["ur"].split("،")[0], e["ipa"]]
    r = [("/api/dictionary?" + urlencode({"q": q}), None) for q in queries if q.strip()]
    r += [("/api/dictionary?" + urlencode({"q": q, "class": c}), None) for q in ("go", "کرنا") for c in ("verb", "noun")]
    r += [("/api/dictionary?" + urlencode({"offset": o, "class": c}), None) for o in (0, 40, 6960) for c in ("", "noun", "phrase")]
    r += [(f"/api/dictionary?id={i}", None) for i in [0, 6967, 9999, *rnd.sample(range(6968), 700)]]
    compare(phone, r)


def test_library_and_grammar(phone):
    r = [("/api/status", None), ("/api/books", None), ("/api/corpus", None), ("/api/practice", None), ("/api/verbs", None), ("/api/verbs?id=nothing", None), ("/api/corpus?work=nothing", None)]
    r += [(f"/api/verbs?id={v['id']}", None) for v in server.verbs({})["verbs"]]
    for w in server.K.corpus.values():
        r.append((f"/api/corpus?work={w['id']}", None))
        r += [("/api/corpus?" + urlencode({"work": w["id"], "item": it["id"]}), None) for it in w["items"][:15]]
    r += [("/api/corpus?" + urlencode({"q": q}), None) for q in ("وک", "نوړی", "پېڅه", "کانیګرم", "zzz", "سَړَئ")]
    compare(phone, r)


def test_checker(phone):
    rnd = random.Random(2)
    lines = [x["or"] for x in rnd.sample(server.K.lines, 1500)] + [x["or"] for x in rnd.sample(server.K.examples, 300)]
    pool = [w for x in lines[:200] for w in x.split()]
    subjects, ends = ["از", "تُو", "ماخ", "تیوس", "او", "بُو", "مک"], [f for v in server.grammar.VERBS.values() for f in (*v["present"], v["m"], v["f"], v["inf"]) if f]
    for _ in range(1500):  # wrong sentences, so that every rule is used
        w = [rnd.choice(subjects), *rnd.sample(pool, rnd.randint(0, 3)), *rnd.sample(["بُو", "سُو", "نر", "کی", "ته", "که", "او", "مک", "نوړی", "وک"], 2), rnd.choice(ends)]
        lines.append(" ".join(w))
    for x in lines[:200]:  # misspelt words
        w = x.split()
        w[0] = w[0][:-1] + rnd.choice("ټښګفظۀ")
        lines.append(" ".join(w) + rnd.choice(["۔", "؟", "!", " 12 ۱۲", " (abc) / – x"]))
    few = [k for k, v in server.K.gender_votes.items() if 0 < sum(v) <= 12]  # nouns around the limit of the gender rule
    lines += [f"{k} م {form}" for k in rnd.sample(few, min(400, len(few))) for form in ("خولَّک", "خوالک", "ڒیوک", "ڒُوک")]
    lines += ["تُو ولې راغی", "از کی ډوډی", "نر شور نر", "از خورم نوړی", "کور", "،"]
    compare(phone, [("/api/check", {"text": x}) for x in lines if x.strip()])


def test_builder(phone):
    rnd = random.Random(3)
    v = server.verbs({})
    subjects = [{"person": p, "gender": g} for p in server.grammar.PERSONS for g in ("m", "f")] + [{"word": n["word"]} for n in v["nouns"][:13]]
    objects = [None] + [{"word": n["word"], "pl": pl} for n in v["nouns"] for pl in (False, True)]
    places = [None] + [{"word": n["word"], "rel": r} for n in v["nouns"] if n["en"] in v["places"] for r in ("to", "in", "from")]
    tenses = ["present", "future", "past", "past_continuous", "past_perfect", "imperative", "prohibitive"]
    frames = [{"subject": s, "verb": x["id"], "tense": t, "negative": rnd.random() < .3, "object": rnd.choice(objects), "place": rnd.choice(places), "time": rnd.choice(["", *v["times"]])}
              for x, t, s in itertools.product(v["verbs"], tenses, subjects)]
    compare(phone, [("/api/build", {"frame": f}) for f in frames])


def test_questions_find_their_words(phone):
    found = phone([("look-up", q) for q in ("پانی کو کیا کہتے ہیں؟", "How do you say water?", "ماں", "zzzz")])
    assert "وک" in found[0] and "وک" in found[1] and "ماوه" in found[2] and found[3] == []
