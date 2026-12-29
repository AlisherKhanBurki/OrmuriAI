"""
The rules are tested against real Ormuri, not against themselves.
Run: python -m pytest -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ormuri import grammar  # noqa: E402
from ormuri.pipeline import CORE, Tutor, reply_language, unexpressed  # noqa: E402
from ormuri.text import keys  # noqa: E402

T = Tutor()
K, C = T.k, T.checker


def rules(text, **kw):
    return {e["rule"] for e in C.check(text, **kw)["errors"]}


def test_paradigms_are_attested():
    cells = [c for n in ["be", *grammar.VERBS] for r in T.verb_table(n)["rows"] for c in r["cells"] if c["text"]]
    good = sum(c["attested"] for c in cells)
    # the rest are regular endings of rare persons ("you slept"); the app marks them as predicted
    assert len(cells) > 800 and good / len(cells) > 0.9, f"{good}/{len(cells)}"
    he = [r["cells"][2] for n in ["be", *grammar.VERBS] for r in T.verb_table(n)["rows"] if r["label"] == "Present"]
    assert all(c["attested"] for c in he if c["text"])


def test_checker_accepts_real_sentences():
    lines = [x["or"] for x in K.examples] + [r["or"] for r in K.lines[::5]]
    wrong = [x for x in lines if not C.check(x)["ok"]]
    assert len(lines) > 2000 and len(wrong) / len(lines) < 0.005, wrong[:10]


@pytest.mark.parametrize("text, rule", [
    ("از بُو څوا", "agreement"), ("ماخ بُو نوړی خورم", "agreement"), ("نوړی م خولک", "object-agreement"),
    ("از کی نوړی اِر ڒَۀ", "oblique"), ("بُو از شور کی څوم", "clitic-position"), ("از سُو سُبا شور کی څوم", "borrowed"),
    ("از بُو سُو څوم", "tense"), ("از بُو چکلمټ ځُونېم", "unknown-word"),
])
def test_checker_finds_planted_errors(text, rule):
    assert rule in rules(text)


def test_strict_checks_only_affect_model_lines():
    assert C.check("از سۀ جاز ځُونېم")["ok"] and "present-marker" in rules("از سۀ جاز ځُونېم", strict=True)
    assert "place" in rules("جاز نر اسمان نر هۀ", strict=True)
    assert not rules("سمیر نر نر هۀ", strict=True)


I, HE = {"subject_person": "1sg"}, {"subject_person": "3sg"}


@pytest.mark.parametrize("clause, expected", [
    ({**I, "verb": "eat", "tense": "past", "object": {"noun_en": "bread"}}, "نوړی م خوالک"),
    ({**I, "verb": "go", "tense": "future", "time_en": "tomorrow", "place": {"noun_en": "village", "relation": "to"}}, "از سُو صبا شور کی څوم"),
    ({**HE, "verb": "be", "tense": "present", "predicate": {"noun_en": "father", "possessor": "1sg"}}, "او يې ترمُن پيے هۀ"),
    ({**I, "verb": "be", "tense": "present", "negative": True, "place": {"noun_en": "home", "relation": "at"}}, "از نر نر نَک هوم"),
])
def test_builder(clause, expected):
    assert keys(T.build(clause)) == keys(expected)


def test_builder_refuses_what_is_not_settled():
    with pytest.raises(grammar.CannotBuild):
        T.build({**I, "verb": "drink", "tense": "past", "object": {"noun_en": "water"}})  # gender of وک varies in the texts
    with pytest.raises(grammar.CannotBuild):
        T.build({**I, "verb": "see", "tense": "present", "object": {"noun_en": "computer"}})


def test_no_meaning_is_dropped():
    father = {**HE, "verb": "be", "tense": "present", "predicate": {"noun_en": "father"}}
    assert unexpressed("He is my father.", father) == ["my"]
    father["predicate"]["possessor"] = "1sg"
    assert not unexpressed("He is my father.", father)
    assert unexpressed("The man works all day.", {"verb": "work", "tense": "present", "subject_noun": {"noun_en": "man"}}) == ["all", "day"]
    assert unexpressed("I don't eat bread.", {**I, "verb": "eat", "tense": "present", "object": {"noun_en": "bread"}}) == ["not"]


def test_pronunciation_and_notes():
    assert K.ipa("وک")[0] == "wək" and K.ipa("سُو")[0] == "su"
    assert not T._note_ok("The word وک is feminine.") and T._note_ok("The word نوړی is feminine.") and not T._note_ok("نوړی is masculine.")


@pytest.mark.parametrize("query, word", [("water", "وک"), ("plane", "جاز"), ("پانی", "وک"), ("tomorrow", "صبا"), ("نوړی", "نوړی")])
def test_dictionary_search(query, word):
    assert word in [e["hw"] for e in K.search(query, 5)]


def test_wrong_word_in_the_prose_is_overruled():
    """Seen live: an Urdu answer named اوک for water while the dictionary has وک."""
    water = next(e for e in K.by_word["وک"] if e["en"].startswith("Water"))
    plan = {"intent": "vocabulary", "asked_words_en": ["water"], "sentences": []}
    reply = {"answer": "پانی کو «اوک» کہتے ہیں۔", "headword_ids": [water["id"]], "lines": [], "notes": []}
    out = T._present(reply, T._review(reply, [], "ur"), [], "پانی", "ask", "ur", plan, "m", None)
    assert "«وک»" in out["answer"] and out["headwords"][0]["word"] == "وک"
    line = {"answer": "", "notes": [], "lines": [{"ormuri": "از بُو وک ترِم", "translation": "I drink water."}]}
    assert T._review(line, [], "ur")[0]["errors"][0]["rule"] == "language" and not T._review(line, [], "en")[0]["errors"]


def test_reply_language():
    assert reply_language("میں نے روٹی کھائی", "en", "en") == "ur"
    assert reply_language("مور ته څه وایي ښه", "ur", "en") == "ps"
    assert reply_language("What is water?", "en", "ur") == "en"
    assert reply_language("از بُو نوړی خورم", "en", "ur") == "ur"


def test_unsupported_gender_claims_are_dropped():
    assert not T._note_ok("Water is treated as feminine in the past tense.")
    assert not T._note_ok("Use «خرونک» for a man and «خرونک» as the feminine form.")
    assert T._note_ok("If the object were masculine, the form would be «خولَّک».")


def test_core_words_are_sourced():
    assert not [w for w in CORE.values() if not K.attested(w) or K.count.get(keys(w)[0], 0) < 2]
