"""
The data the app keeps on the phone, so that dictionary, grammar, library and checker work without internet.

frontend/offline.js answers the same requests as server.py from this one file. It repeats the look-up,
checking and building rules in JavaScript; tests/test_offline.py compares the two.
"""
import gzip
import hashlib
import json
import os
import threading

from . import checker, grammar, knowledge

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SOURCES = ("data/dictionary.json", "data/corpus.json", "data/evidence.json", "data/books.json", "data/daily.json", "data/practice.json", "ormuri/grammar.py", "ormuri/knowledge.py",
            "ormuri/checker.py", "ormuri/pipeline.py", "ormuri/offline.py", "ormuri/text.py", "server.py")


def _version():
    h = hashlib.sha1()
    for name in _SOURCES:
        with open(os.path.join(BASE, name), "rb") as f:
            h.update(f.read().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:12]


VERSION = _version()


def bundle(tutor, extra):
    """extra: the ready answers of the server that need no input (status, verbs, books, corpus, practice)."""
    k = tutor.k
    k_gender = {w: g for w in k.by_word if (g := k.gender(w))}
    names = ["be", *grammar.VERBS]
    return {
        "version": VERSION, **extra,
        "entries": [{**tutor.entry(e), "examples": e["ex"]} for e in k.entries],
        "tables": {n: tutor.verb_table(n) for n in names},
        "texts": k.corpus,
        "count": k.count, "gender": k_gender, "votes": k.gender_votes, "names": sorted(k.names), "forms": {w: f[0]["label"] for w, f in k.forms.items()},
        "ipa": k.ipa_exact, "ipaFold": k.ipa_fold, "letters": knowledge._LETTERS, "vowels": knowledge._VOWELS, "enclitics": knowledge.ENCLITICS,
        "clitic": knowledge.CLITIC_NOTES, "fnEn": knowledge.FUNCTION_WORDS, "fnUr": knowledge.FUNCTION_UR, "fnIpa": knowledge.FUNCTION_IPA,
        "grammar": {"verbs": {n: {**v, "compound": bool(v.get("compound"))} for n, v in grammar.VERBS.items()}, "persons": grammar.PERSONS, "pronouns": grammar.PRONOUNS,
                    "agent": grammar.AGENT, "copula": grammar.COPULA, "relation": grammar.RELATION,
                    "plural": {n["word"]: k.plural(n["word"]) for n in extra["verbs"]["nouns"]}},
        "foreign": checker._FOREIGN, "clitics": sorted(checker._CLITICS), "verbish": sorted(checker._VERBISH(None)),
    }


_lock, _ready = threading.Lock(), None


def packed(tutor, extra):
    """The compressed file, made once."""
    global _ready
    with _lock:
        if _ready is None:
            _ready = gzip.compress(json.dumps(bundle(tutor, extra()), ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)
        return _ready
