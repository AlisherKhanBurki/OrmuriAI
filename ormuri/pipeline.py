"""
Answer a request in Ormuri.

  1 understand  the model turns the request into a structured plan (no Ormuri involved)
  2 look up     dictionary entries, attested sentences and verb tables for that plan
  3 build       simple clauses are written by the grammar rules, not by the model
  4 write       the model composes the reply from 2 and 3
  5 check       every line is verified; failures go back once with the exact reason
Pronunciation, word glosses and headword cards always come from the dictionary.
"""
import json
import re

from . import grammar, llm
from .checker import Checker
from .knowledge import FUNCTION_WORDS, Knowledge, en_tokens, short
from .text import fold, keys, words

LANGS = {"en": "English", "ur": "Urdu (اردو)", "ps": "Pashto (پښتو)"}
MODES = {
    "ask": "Answer exactly what was asked, in the form and amount asked for.",
    "list": "List dictionary words.",
    "translate": "Translate the user's text into Ormuri, sentence by sentence. One line per sentence, nothing extra.",
    "lesson": "Teach the topic: useful lines from easy to harder (about 6 unless the user asks for another amount), with short grammar notes a beginner can follow.",
    "dialogue": "Write a natural conversation (about 6 lines unless the user asks for another length). Put who speaks in the speaker field (in the reply language), never inside the line.",
    "story": "Write a short, simple story in short sentences (about 7 unless the user asks for another length).",
    "meaning": "The user gives Ormuri text and wants to understand it. Copy it unchanged into the Ormuri lines, one sentence per line, and translate each. If a word is unclear, say so.",
    "check": "The user gives an Ormuri sentence. Return it corrected (or unchanged if it is right) and explain each change.",
}
_P = {"type": "string", "enum": list(grammar.PERSONS)}
_S = {"type": "string"}
_B = {"type": "boolean"}
_NOUN = {"type": "object", "properties": {
    "noun_en": _S, "adjective_en": _S, "plural": _B, "possessor": _P, "determiner": {"type": "string", "enum": ["a", "the", "this", "that", "none"]}}, "required": ["noun_en"]}
PLAN_SCHEMA = {"type": "object", "properties": {
    "kind": {"type": "string", "enum": list(MODES)},
    "ormuri_text": _S,
    "list": {"type": "object", "properties": {
        "count": {"type": "integer"}, "words": {"type": "array", "items": {"type": "object", "properties": {"en": _S, "local": _S}, "required": ["en"]}},
        "class": {"type": "string", "enum": ["any", "noun", "verb", "adjective", "adverb", "pronoun", "particle", "phrase"]},
        "gender": {"type": "string", "enum": ["any", "m", "f"]}, "starts_with": _S, "examples": _B, "more": _B},
        "required": ["count", "words", "class", "gender", "starts_with", "examples", "more"]},
    "intent": {"type": "string", "enum": ["vocabulary", "translation", "conversation", "grammar", "creative", "question"]},
    "reply_language": {"type": "string", "enum": ["en", "ur", "ps"]},
    "asked_words_en": {"type": "array", "items": _S},
    "synonyms_en": {"type": "array", "items": _S},
    "related_words_en": {"type": "array", "items": _S},
    "names": {"type": "array", "items": _S},
    "sentences": {"type": "array", "items": {"type": "object", "properties": {
        "en": _S,
        "clause": {"type": "object", "properties": {
            "subject_person": _P, "subject_gender": {"type": "string", "enum": ["m", "f", "unknown"]}, "subject_noun": _NOUN,
            "verb": {"type": "string", "enum": ["be"] + list(grammar.VERBS)},
            "tense": {"type": "string", "enum": ["present", "future", "past", "past_continuous", "past_perfect", "imperative", "prohibitive"]},
            "negative": _B, "object": _NOUN, "recipient": _P,
            "place": {"type": "object", "properties": {"noun_en": _S, "relation": {"type": "string", "enum": list(grammar.RELATION)}}, "required": ["noun_en", "relation"]},
            "time_en": _S, "question_word": {"type": "string", "enum": ["what", "who", "when", "where", "how", "why"]},
            "predicate": _NOUN, "predicate_adjective_en": _S}, "required": ["verb", "tense"]}},
        "required": ["en"]}}},
    "required": ["kind", "list", "intent", "reply_language", "asked_words_en", "related_words_en", "sentences"]}
PLAN_SYSTEM = f"""You plan the look-ups for an Ormuri language tutor. Never write any Ormuri.
Return JSON:
- kind: what the user needs. Judge by what they want back, not by single words.
  ask: a question about a word, a phrase, grammar, the language or its culture. "How do I say X" is ask.
  list: they want several words, not one ("list some Ormuri words", "20 verbs", "names of animals", "words starting with څ", "some idioms", "more words"). Fill in "list" and leave sentences empty. It is for words, idioms and proverbs only: a request for sentences ("10 sentences about daily life") is lesson, with that many planned sentences.
  translate: they give one or more sentences, or a passage, to be put into Ormuri, with or without saying "translate". A bare statement such as "I ate bread." is translate.
  lesson: they want to learn or practise a topic (a bare topic such as "colours" or "family members" is lesson).
  dialogue: they want a conversation between people. story: they want a story or a narrative.
  meaning: they give Ormuri text and want to know what it means. Bare Ormuri text without a question is meaning.
  check: they give Ormuri text and want it checked or corrected.
- list: for any other kind give count 0, words [], class any, gender any, starts_with "", examples false, more false. For kind list: count = the number asked for, or 0 if none was named. class, gender, starts_with (one Ormuri letter): only if the user restricts them; idioms and proverbs are class phrase.
  words = plain English base words for the items, common ones first, about half as many again as needed (25 if no number was named), all of the requested topic; without a topic choose varied everyday words (nature, home, food, people, body, actions, qualities). "local" = the same word in the user's language if that is Urdu or Pashto. Leave words empty when the list is defined only by letter, gender, class phrase or particle.
  examples = true only if they ask for examples or sentences too. more = true if they want further items after an earlier list; then do not repeat words already shown.
- ormuri_text: for meaning and check only, the user's Ormuri text copied exactly, without their question around it.
- reply_language: the language the user writes in (en, ur or ps). Ormuri input: en.
- asked_words_en: words whose Ormuri the user explicitly wants, as base English words.
- synonyms_en: for the asked words, other words and spellings an old dictionary might use (airplane: plane, aircraft, air craft). At most 6.
- related_words_en: 6-14 more base English words (nouns, verbs, adjectives, time words) the reply will need. Include near synonyms for rare words.
- names: people or places, in Arabic script and as written by the user.
- sentences: short plain English sentences the reply should contain, as many as the user asks for (at most 15). For a translation: exactly the user's sentences, in order. For one word: one or two everyday examples, or none if they only want the word. For a question about the language, its speakers or its history: none, unless an example explains the point.
- clause: give it ONLY when the sentence is one simple clause that these fields express completely. Leave it out if anything would be lost.
  subject_person always; subject_noun only if the subject is a noun. subject_gender only if the text shows it, otherwise 'unknown'.
  With verb 'be' and no place, use predicate (a noun phrase: possessor 'my' in 'he is my father') or predicate_adjective_en. Verbs available: be, {', '.join(grammar.VERBS)}. 'enter/arrive/go' take a place; 'say' is not used with objects.
"""
WRITE_SCHEMA = {"type": "object", "properties": {
    "answer": _S,
    "headword_ids": {"type": "array", "items": {"type": "integer"}},
    "lines": {"type": "array", "items": {"type": "object", "properties": {
        "ormuri": _S, "translation": _S, "speaker": _S}, "required": ["ormuri", "translation"]}},
    "notes": {"type": "array", "items": _S},
    "missing_words": {"type": "array", "items": _S}},
    "required": ["answer", "headword_ids", "lines", "notes"]}
RULES = """ORMURI RULES (Kaniguram; every rule is confirmed in the texts)
Order: subject – clitics – time – place – object – نَک – verb. Clitics stand second, after the first word or phrase, in the order agent (م ت وه ن) – direction (اِر 'to me/us', دل 'to you', ال 'to him/her/them') – بُو/سُو.
Present and habitual: بُو + present form. Future: سُو + the same present form. "Not": بُو نَک + verb. "Don't": مک + command form, no بُو.
Past continuous: بُو + infinitive (سمیر بُو څېک 'Sameer was going').
Endings: I -م, you -∅, he/she -ی or -ا, we -يېن, you(pl) -ئ, they -ِن or -ېن.
Past of transitive verbs agrees with the OBJECT: masculine دوک/خولَّک/ڒیوک, feminine داک/خوالک/ڒُوک, plural داکِن/ڒُوکِن. A pronoun agent is the clitic (نوړی م خوالک 'I ate bread'); a full noun or an emphatic pronoun stands without clitic (خاجان نوړی خوالک).
ال is NOT an agent marker; it means 'to him/her/them, thither'. 'He said (to him)': او ال غوېکِن. 'Said' is always غوېکِن.
Past of intransitive verbs agrees with the SUBJECT: زوک he came, زاک she came, زاکِن they came; -م I, -ې you.
To be: هوم هې هۀ يېن هئ یِن; past بیوک (m) بُک (f) بُکِن (pl). A noun predicate takes يې: سمیر يې سِر سړئ هۀ.
To have: از يې … دَرِم، تُو يې … دېری، او يې … دَری.
Possessor first: ترمُن خوار 'my sister', ته سپچی ا غپؤ 'the barking of the dogs'. ا = 'the', سۀ = 'a, one'. يې never means 'a'.
Postpositions: نر in, کی to, لاسته from, زر on, ګیرډ with, ته … پاره for. 'At home' نر نر, 'homeward' نر کی. 'To me' کُومُن کی (never از کی). They stand AFTER the noun: شور لاسته 'from town', never لاسته شور. For a person's name use سمیر.
Questions: څۀ what, کوک who, کان when, ګُده where, څخل/څال how, کيې why; the question word stands before the verb.
Greetings in use: ستِړمک بيې، په خېر سره! (welcome) · څال هې؟ (how are you?) · په خوئ جِںجړيې څخل هې؟ (how is your health?) · سِرم، شکر هۀ! (I am well, thank God).
"""
FACTS = """ABOUT THE LANGUAGE (for questions about it; add nothing you are not sure of)
Ormuri, also called Bargista (بارګِسته), is an endangered Iranian language of the Burki (Ormur) people. It is spoken in Kaniguram, South Waziristan, Pakistan; this app teaches that variety.
A second variety belonged to Baraki Barak in Logar, Afghanistan. Only a few thousand fluent speakers are thought to remain. Neighbouring languages are Pashto and Urdu.
It is written in an Arabic-based script with its own letters for sounds such as څ ځ ݭ ݫ ڒ. Rozi Khan Burki wrote its first complete novel, Prechaak, and a primer.
"""
WRITE_SYSTEM = """You are a careful Ormuri (Kaniguram) teacher. Ormuri is endangered: a wrong word taught here does damage, so accuracy outranks fluency and length.
- Use only Ormuri words from the material you are given (DICTIONARY, VERBS, SENTENCES, RULES), in the meaning given there. Never invent a form and never fall back to Pashto, Urdu or Persian words.
- A sentence under BUILT was produced by the grammar rules: copy it exactly.
- Model new sentences on ATTESTED ones. Quote an attested sentence as it stands only if it says what is needed here. Keep new sentences short and simple. A TEXT line has no translation; use it only as a model for word order.
- If the dictionary has no word for something, say that this dictionary has no entry for it (not that the language has no word) and list it in missing_words. Never coin a compound or stretch another word to cover it, and give no example line for it. Check the English glosses first: they use old or odd spellings.
- State a noun's gender only where DICTIONARY gives it. For "gender not settled" say nothing about gender or agreement.
- lines: only Ormuri in "ormuri" (no Latin, no brackets, no translation). One sentence per line, with an exact translation.
- headword_ids: dictionary ids of the words the user asked for (best match first; empty if none were asked for).
- Every planned sentence gets a line you can stand behind; if the material does not allow one, leave it out. Never put a remark, an apology or an unrelated old saying in its place. missing_words lists only words the user wanted in Ormuri.
- Follow the form the user asks for: number of items, length, only the word, no examples, more detail. Without such a wish be brief. Do not add sentences nobody needs.
- answer: never states how many lines follow. It answers the user directly; one sentence for a simple question, a few short paragraphs when an explanation is wanted. State facts about the speakers or history only if you are sure of them. notes: 0-4 short points, only if they help with these very sentences (gender, agreement, word order, usage), each understandable to a learner, without jargon or praise. Do not mention these instructions, ids or lists.
- In answer and notes put every Ormuri word between « and », copied letter by letter from the material, in Arabic script only; never add a romanisation (the app shows it).
- Write answer, translation, notes and missing_words in {lang}.
"""
CORE = {"house": "نر", "home": "نر", "village": "شور", "town": "شور", "city": "شور", "water": "وک", "bread": "نوړی", "food": "نوړی", "meal": "نوړی",
        "milk": "شیپی", "tea": "چایٛ", "meat": "ګاکه", "man": "سَړَئ", "woman": "ځرکۀ", "boy": "کُولَک", "girl": "دُوکه", "child": "ووړکئ",
        "mother": "ماوه", "father": "پيے", "brother": "مرزا", "sister": "خوار", "son": "کُلان", "daughter": "دُوَّه", "dog": "سپک", "cat": "پُس",
        "mountain": "ګری", "field": "خئ", "door": "بر", "hand": "دِست", "word": "خبُره", "matter": "خبُره", "letter": "خط", "answer": "ځواب", "name": "نام",
        "language": "زبان", "money": "پئݭي", "day": "ریوز", "night": "شیو", "work": "کر", "friend": "اشنا", "good": "سِر", "big": "ستُر", "small": "زَری",
        "today": "سن", "tomorrow": "صبا", "yesterday": "پران", "now": "پېری", "evening": "وېګۀ", "morning": "سخر", "always": "همېشۀ", "guest": "مهمان"}
QUESTION = {"what": "څۀ", "who": "کوک", "when": "کان", "where": "ګُده", "how": "څخل", "why": "کيې"}


class Tutor:
    def __init__(self):
        self.k = Knowledge()
        self.checker = Checker(self.k)

    # ---- 2/3: dictionary and rules --------------------------------------------------
    def word_for(self, english, cls=None):
        """One confident Ormuri word for an English one, or None."""
        q = re.sub(r"^(to|a|an|the) ", "", (english or "").strip().lower())
        for form in (q, q[:-1] if q.endswith("s") else q):
            if form in CORE:
                return CORE[form]
        for e in self.k.search(q, 8, cls):
            terms = [t.strip().lower() for t in re.split(r"[,;:/.]", e["en"])][:2]
            if q in terms and self.k.count.get(fold(e["hw"]), 0) >= 2 and " " not in e["hw"]:
                return e["hw"]
        return None

    def _np(self, spec):
        word = self.word_for(spec.get("noun_en"), "noun")
        if not word:
            raise grammar.CannotBuild(f"no certain word for {spec.get('noun_en')}")
        g = self.k.gender(word)
        np = {"word": word, "gender": g, "pl": bool(spec.get("plural")), "poss": spec.get("possessor"),
              "det": spec.get("determiner") if spec.get("determiner") != "none" else None}
        if np["det"] in ("this", "that") and not g:
            raise grammar.CannotBuild("gender needed for 'this'")
        if spec.get("adjective_en"):
            np["adj"] = self._adj(spec["adjective_en"], g, np["pl"])
        return np

    def _adj(self, english, gender, pl=False):
        adj = self.word_for(english, "adjective")
        if not adj or pl:
            raise grammar.CannotBuild(f"adjective {english}")
        fem = self.k.feminine.get(fold(adj))
        if gender == "f" and fem:
            return fem
        if gender == "f" or (gender is None and fem):
            raise grammar.CannotBuild(f"agreement of {adj}")
        return adj

    def build(self, c):
        """Plan clause → Ormuri, or CannotBuild."""
        subject = {"person": c.get("subject_person"), "gender": c.get("subject_gender") if c.get("subject_gender") in ("m", "f") else None}
        if c.get("subject_noun", {}).get("noun_en"):
            subject = self._np(c["subject_noun"])
        if c["tense"] in ("imperative", "prohibitive"):
            subject = {"person": c.get("subject_person") if c.get("subject_person") in ("2sg", "2pl") else "2sg"}
        frame = {"subject": subject, "verb": c["verb"], "tense": c["tense"], "negative": c.get("negative"), "recipient": c.get("recipient")}
        if c.get("object", {}).get("noun_en"):
            frame["object"] = self._np(c["object"])
        if c.get("place", {}).get("noun_en"):
            place = self.word_for(c["place"]["noun_en"], "noun")
            if not place:
                raise grammar.CannotBuild("place word")
            frame["place"] = {"word": place, "rel": c["place"]["relation"]}
        if c.get("time_en"):
            frame["time"] = self.word_for(c["time_en"], "adverb")
            if not frame["time"]:
                raise grammar.CannotBuild("time word")
        if c.get("question_word"):
            frame["question"] = QUESTION[c["question_word"]]
        noun, adj = (c.get("predicate") or {}).get("noun_en"), c.get("predicate_adjective_en")
        if (noun or adj) and (frame.get("place") or c["verb"] != "be" or (noun and adj)):
            raise grammar.CannotBuild("two predicates")
        if c["verb"] == "be" and not (noun or adj or frame.get("place") or frame.get("question")):
            raise grammar.CannotBuild("'be' without a predicate")
        if noun:
            frame["predicate_kind"] = "noun"
            np = self._np(c["predicate"])
            np["det"] = None
            frame["predicate"] = grammar.noun_phrase(np, self.k.plural)
        elif adj:
            frame["predicate_kind"] = "adj"
            g = subject.get("gender") or (None if subject.get("person") else self.k.gender(subject.get("word", "")))
            frame["predicate"] = self._adj(adj, g, subject.get("pl") or str(subject.get("person", "")).endswith("pl"))
        text = grammar.build(frame, self.k.plural)
        if not self.checker.check(text)["ok"]:
            raise grammar.CannotBuild("built sentence failed its own check")
        return text

    def material(self, plan, prompt):
        built, seen, entries = [], set(), []
        for s in plan.get("sentences", [])[:15]:
            if s.get("clause"):
                try:
                    left = unexpressed(s["en"], s["clause"])
                    if left:
                        raise grammar.CannotBuild(f"clause leaves out {left}")
                    built.append({"en": s["en"], "ormuri": self.build(s["clause"])})
                except (grammar.CannotBuild, KeyError, TypeError) as why:
                    print(f"[build] skipped '{s['en']}': {why}", flush=True)

        def add(hits):
            for e in hits:
                if e["id"] not in seen:
                    seen.add(e["id"])
                    entries.append(e)

        asked = plan.get("asked_words_en", [])[:20]
        synonyms = plan.get("synonyms_en", [])[:6]
        related = plan.get("related_words_en", [])[:16]
        sentence_words = [w for s in plan.get("sentences", []) for w in re.findall(r"[a-z]{4,}", s.get("en", "").lower())]
        for w in asked:
            add(self.k.search(w, 9 if len(asked) < 5 else 4))
        for w in synonyms:
            add(self.k.search(w, 5))
        for w in related:
            add(self.k.search(w, 4))
        for w in dict.fromkeys(sentence_words):
            add(self.k.search(w, 2))
            if w in CORE:
                add(self.k.by_word.get(" ".join(keys(CORE[w])), [])[:1])
        typed = [k for k in keys(prompt)]
        for w in typed[:30]:
            add([e for e in self.k.by_word.get(w, []) if w not in _TINY][:2])
        entries = entries[:120]
        english = " ".join([prompt, *asked, *synonyms, *related, *(s.get("en", "") for s in plan.get("sentences", []))])
        ormuri_keys = {fold(e["hw"]) for e in entries[:30]} | set(typed)
        examples = self.k.find_examples(english, ormuri_keys, 14)
        usage = []
        for w in asked[:3]:
            word = self.word_for(w)
            if word:
                usage += self.k.usage(word, 4)
        verbs = [n for n, v in grammar.VERBS.items()
                 if set(re.findall(r"[a-z]+", english.lower())) & set(re.findall(r"[a-z]{3,}", v["en"]))
                 or any(s.get("clause", {}).get("verb") == n for s in plan.get("sentences", []))]
        return built, entries, examples, usage, verbs[:14]

    def _listed(self, english, cls):
        """What a learner should see for an English word in a list: a dictionary entry, or the name of a verb table."""
        q = re.sub(r"^(to|a|an|the) ", "", english.strip().lower())
        if cls in (None, "verb"):
            verb = next((n for n, v in grammar.VERBS.items() if q in v["en"].split(", ")), None)
            if verb:
                return verb
        hits = [e for e in self.k.by_word.get(" ".join(keys(CORE.get(q, ""))), []) if not cls or e["class"] == cls]
        if hits:
            return max(hits, key=lambda e: bool({q, *en_tokens(q)} & set(en_tokens(e["en"].split(";")[0]))))
        for e in self.k.search(q, 8, cls):
            terms = [re.sub(r"^(to|a|an|the) ", "", t.strip().lower()) for t in re.split(r"[,;:/.]", e["en"])][:3]
            if q in terms and len(keys(e["hw"])) <= 2 and not re.search(r"\bimp", e["pos"], re.I):
                return e
        return None

    def word_list(self, spec, shown=()):
        """Entries for a list request: [(entry, label)], number wanted."""
        n = max(1, min(int(spec.get("count") or 0) or 15, 60))
        cls = spec.get("class") if spec.get("class") not in (None, "", "any") else None
        gender = spec.get("gender") if spec.get("gender") in ("m", "f") else None
        letter = fold(spec.get("starts_with") or "")[:1]
        used = {fold(self.k.entries[i]["hw"]) for i in shown if isinstance(i, int) and 0 <= i < len(self.k.entries)} if spec.get("more") else set()
        out = []

        def take(e, label):
            verb = isinstance(e, str)
            hw = grammar.VERBS[e]["inf"] if verb else e["hw"]
            k = fold(hw)
            if verb:
                if len(out) < n and (k not in used) and not gender and (not letter or k.startswith(letter)):
                    used.add(k)
                    out.append((e, label))
            elif len(out) < n and k not in used and e["en"] and (not letter or k.startswith(letter)) and (not gender or self.k.gender(e["hw"]) == gender):
                used.add(k)
                out.append((e, label))

        words_en = spec.get("words") or []
        if not (words_en or letter or gender or cls):  # nothing to go by: everyday words
            words_en = [{"en": w} for w in CORE if w not in ("home", "town", "city", "food", "meal", "matter", "word")]
        for w in words_en:
            e = self._listed(w.get("en", ""), cls)
            if e:
                take(e, w)
        if letter or gender or (cls and not spec.get("words")):  # defined by a property, so the dictionary itself can fill it
            pool = [e for e in self.k.entries if (e["class"] == cls if cls else e["class"] in ("noun", "verb", "adjective", "adverb"))
                    and (cls == "phrase" or len(keys(e["hw"])) == 1) and fold(e["hw"]) not in FUNCTION_WORDS
                    and (cls == "phrase" or len(re.split(r"[,;:/.(]", e["en"], maxsplit=1)[0].split()) <= 4) and not re.match(r"(the )?name of", e["en"], re.I)]
            for e in sorted(pool, key=lambda e: -self.k.count.get(fold(e["hw"]), 0)):
                take(e, None)
        return out, n

    def _example(self, forms, lang):
        """The shortest translated dictionary sentence that contains one of the forms."""
        want = set(keys(forms))
        ex = min((x for x in self.k.examples if want & x["keys"] and len(x["keys"]) > 2), key=lambda x: len(x["or"]), default=None)
        return {"ormuri": ex["or"], "translation": ex["en"] if lang == "en" else ex["ur"] or ex["en"]} if ex else None

    def _present_list(self, spec, shown, prompt, lang, model):
        rows, n = self.word_list(spec, shown)
        items = []
        for e, w in rows:
            if isinstance(e, str):
                v = grammar.VERBS[e]
                label = v["en"] if lang == "en" else (w or {}).get("local") or v["ur"]
                item = {"id": None, "verb": e, "word": v["inf"], "ipa": self.k.transliterate(v["inf"])[0], "class": "verb", "label": label[:1].upper() + label[1:]}
                if spec.get("examples"):
                    item["example"] = self._example(" ".join(f for f in [*v["present"], v["m"], v["f"]] if f and " " not in f), lang)
                items.append(item)
                continue
            first = e["en"][:160] if e["class"] == "phrase" else re.split(r"[,;:/.(]", e["en"], maxsplit=1)[0].strip()
            label = (w or {}).get("en") or first
            if lang != "en":
                label = (w or {}).get("local") or re.split(r"[،,/]", e["ur"])[0].strip() or label
            item = {**self.entry(e), "label": label[:1].upper() + label[1:]}
            if spec.get("examples"):
                item["example"] = self._example(e["hw"], lang)
            items.append(item)
        text = LIST_TEXT[lang][0 if len(items) >= n or not spec.get("count") else 1].format(len(items), n) if items else LIST_TEXT[lang][2]
        return {"success": True, "prompt": prompt, "mode": "list", "language": lang, "model": model, "answer": text, "items": items, "headwords": [],
                "verbs": [], "lines": [], "notes": [], "missing": [], "note_issues": [], "input_check": None}

    def _entry_line(self, e):
        g = {"m": "masculine", "f": "feminine"}.get(self.k.gender(e["hw"]) or "", "gender not settled") if e["class"] == "noun" else ""
        extra = "; ".join(x for x in (g, f"seen {self.k.count.get(fold(e['hw']), 0)}× in texts") if x)
        return f"#{e['id']} {e['hw']} ({e['pos']}; {extra}) = {e['en'][:110]} | {e['ur'][:50]}"

    def _verb_line(self, name):
        v = grammar.VERBS[name]
        pres = " / ".join(x or "?" for x in v["present"]) if any(v["present"]) else "not attested, avoid"
        return (f"{v['en']}: present I/you/he/we/you(pl)/they = {pres}; past m {v['m'] or '?'}, f {v['f'] or '?'}, pl {v['pl'] or '?'}"
                f" ({'agrees with object' if v['tr'] else 'agrees with subject'}); command {v['imp'][0] or '?'} / {v['imp'][1] or '?'}. {v['note']}")

    # ---- the whole answer -------------------------------------------------------------
    def answer(self, prompt, mode="auto", language="auto", history=(), shown=(), progress=lambda *a, **k: None):
        """mode is normally "auto": the plan decides what kind of reply the request needs."""
        progress("understand")
        context = "".join(f"\nEarlier request: {h}" for h in list(history)[-2:])
        plan, model = llm.ask_json(PLAN_SYSTEM, (f"kind is {mode}. " if mode in MODES else "") + f"{context}\nUser request:\n{prompt}", PLAN_SCHEMA, thinking=512, max_tokens=8000)
        if mode not in MODES:
            mode = plan.get("kind") if plan.get("kind") in MODES else "ask"
        given = plan.get("ormuri_text", "").strip()
        given = given if given and given in prompt else prompt
        lang = reply_language(prompt, plan.get("reply_language"), language)
        names = [n for n in plan.get("names", []) if n]
        progress("lookup")
        if mode == "list":
            return self._present_list(plan.get("list") or {}, shown, prompt, lang, model)
        built, entries, examples, usage, verbs = self.material(plan, prompt)
        original = self.checker.check(given, names) if mode == "check" else None
        progress("write", words=len(entries), built=len(built))
        parts = [
            RULES,
            FACTS if plan.get("intent") == "question" or mode == "ask" else "",
            "VERBS\n" + "\n".join(self._verb_line(n) for n in verbs),
            "DICTIONARY\n" + "\n".join(self._entry_line(e) for e in entries),
            "ATTESTED sentences from the dictionary\n" + "\n".join(f"{x['or']} = {x['en'][:160]}" for x in examples),
            "TEXT lines (untranslated)\n" + "\n".join(u["or"] for u in usage) if usage else "",
            "BUILT by the grammar rules (copy exactly)\n" + "\n".join(f"{b['ormuri']} = {b['en']}" for b in built) if built else "",
            "Planned sentences\n" + "\n".join("- " + s["en"] for s in plan.get("sentences", [])),
            "Problems the rules found in the user's sentence:\n" + json.dumps(original["errors"], ensure_ascii=False) if original else "",
            f"TASK: {MODES[mode]}{context}\nUser request:\n{prompt}",
        ]
        material = "\n\n".join(p for p in parts if p)
        system = WRITE_SYSTEM.replace("{lang}", LANGS[lang])
        draft, model = llm.ask_json(system, material, WRITE_SCHEMA, thinking=2048, max_tokens=9000)
        progress("check")
        draft["dialogue"] = mode == "dialogue"
        report = self._review(draft, names, lang)
        first = sum(len(r["errors"]) for r in report)
        if first and mode != "meaning":  # there the lines are the user's own words, not ours to rewrite
            progress("repair", problems=first)
            fixes = [{"line": r["i"] + 1 if r["i"] >= 0 else "answer/notes", "ormuri": r["text"], "problems": r["errors"]} for r in report if r["errors"]]
            try:
                second, model2 = llm.ask_json(system, f"{material}\n\nYOUR DRAFT\n{json.dumps(draft, ensure_ascii=False)}\n\nThe rule checker rejected parts of it:\n"
                                              f"{json.dumps(fixes, ensure_ascii=False)}\nReturn the whole reply again with these problems fixed. A suggestion is only a similarly spelled "
                                              "word: use it only if its dictionary meaning fits. Otherwise rephrase with words from the material. Leave correct lines unchanged.",
                                              WRITE_SCHEMA, temperature=0.1, thinking=1024, max_tokens=8000)
                second["dialogue"] = mode == "dialogue"
                again = self._review(second, names, lang)
                if second.get("lines") and sum(len(r["errors"]) for r in again) < first:
                    draft, report, model = second, again, model2
            except llm.LLMError as exc:
                print(f"[repair] kept draft: {exc}", flush=True)
        return self._present(draft, report, built, prompt, mode, lang, plan, model, original)

    def _review(self, reply, names, lang):
        out = []
        for i, line in enumerate(reply.get("lines", [])):
            for field in ("ormuri", "translation"):  # "Shopkeeper: …" belongs in the speaker field
                head, colon, rest = line.get(field, "").partition(":")
                if colon and rest.strip() and len(head.split()) <= 4 and (line.get("speaker") or reply.get("dialogue")):
                    line[field] = rest.strip()
            r = self.checker.check(line.get("ormuri", ""), names, strict=True)
            if re.search(r"[A-Za-z]", line.get("ormuri", "")):
                r["errors"].append({"rule": "latin", "word": "", "message": "Latin letters inside the Ormuri line.", "fix": ""})
            said = line.get("translation", "")
            if self.checker.ongoing_past(line.get("ormuri", "")) and lang in ("en", "ur") and not re.search(r"\b(was|were|used to)\b|تھ", said):
                r["errors"].append({"rule": "tense", "word": "بُو", "message": "بُو with the infinitive means 'was …ing'. For the present use بُو with the present form.", "fix": ""})
            if lang != "en" and field_en(line.get("translation", "")):
                r["errors"].append({"rule": "language", "word": "", "message": f"The translation must be in {LANGS[lang]}.", "fix": ""})
            out.append({"i": i, "text": line.get("ormuri", ""), **r})
        prose = " ".join([reply.get("answer", ""), *reply.get("notes", [])])
        # in English prose every Arabic-script word is meant as Ormuri; elsewhere only what stands in «»
        prose = prose if lang == "en" else " ".join(re.findall(r"«([^»]*)»", prose))
        if prose:
            bad = [e for e in self.checker.check(" ".join(words(prose)), names)["errors"] if e["rule"] in ("unknown-word", "borrowed")]
            if not self._note_ok(reply.get("answer", "")):
                bad.append({"rule": "gender-claim", "word": "", "message": "The answer states a gender or a feminine form that the material does not give. Leave it out.", "fix": ""})
            if bad:
                out.append({"i": -1, "text": "", "errors": bad, "notes": []})
        return out

    def _present(self, reply, report, built, prompt, mode, lang, plan, model, original):
        rule_made = {tuple(keys(b["ormuri"])) for b in built}
        known = {tuple(keys(x["or"])): x for x in self.k.examples}
        lines = []
        for i, line in enumerate(reply.get("lines", [])):
            text = re.sub(r"\s+", " ", line["ormuri"]).strip()
            k = tuple(keys(text))
            issues = next((r["errors"] for r in report if r["i"] == i), [])
            status = "flagged" if issues else "yours" if mode == "meaning" and " ".join(k) in " ".join(keys(prompt)) else "source" if k in known else "rule" if k in rule_made else "checked"
            meaning = line["translation"]
            if status == "source" and lang in ("en", "ur"):  # a quoted sentence keeps the meaning the dictionary gives it
                meaning = known[k]["en" if lang == "en" else "ur"] or meaning
            lines.append({**self.annotate(text), "translation": meaning, "speaker": line.get("speaker", ""), "status": status, "issues": issues})
        if mode in ("ask", "lesson") and any(x["status"] != "flagged" for x in lines):
            planned = len(lines)
            lines = [x for x in lines if x["status"] != "flagged"]  # teach only the sound ones
            if lang == "en":  # rule-built sentences the model passed over can take the place of dropped ones
                have = {tuple(keys(x["ormuri"])) for x in lines}
                for b in built:
                    if len(lines) < planned and tuple(keys(b["ormuri"])) not in have:
                        lines.append({**self.annotate(b["ormuri"]), "translation": b["en"], "speaker": "", "status": "rule", "issues": []})
            dropped = planned - len(lines)
        else:
            dropped = 0
        heads, typed = [], set(keys(prompt))
        wanted = {t for w in [*plan.get("asked_words_en", []), *plan.get("synonyms_en", [])] for t in en_tokens(w)}
        for n in dict.fromkeys(reply.get("headword_ids", [])):
            if isinstance(n, int) and 0 <= n < len(self.k.entries) and len(heads) < 20:
                e = self.k.entries[n]
                first = [t for t in re.split(r"[,/]", re.split(r"[;:.]", e["en"], maxsplit=1)[0])[:3] if len(t.split()) <= 3]
                if wanted & set(en_tokens(" ".join(first))) or typed & set(keys(e["hw"])):
                    heads.append(self.entry(e))
        if mode in ("translate", "check", "meaning"):
            heads = []
        if plan.get("intent") == "vocabulary" and mode == "ask" and not heads and reply.get("missing_words"):
            lines, reply = [], {**reply, "notes": []}  # no entry: examples would only distract from that
            reply["answer"] = NO_ENTRY[lang].format(", ".join(reply["missing_words"]))
        if lang != "en":
            for line in lines:  # an untranslated line still helps, but it is not an Ormuri fault
                line["issues"] = [e for e in line["issues"] if e["rule"] != "language"]
                if line["status"] == "flagged" and not line["issues"]:
                    line["status"] = "rule" if tuple(keys(line["ormuri"])) in rule_made else "checked"
            reply = {**reply, "answer": _no_roman(reply.get("answer", "")), "notes": [_no_roman(n) for n in reply.get("notes", [])]}
        # the headword comes from the dictionary; if the prose names something else, the prose loses
        if heads and plan.get("intent") == "vocabulary" and mode == "ask":
            forms = {k for h in heads for k in keys(h["word"])}
            if not forms & set(keys(reply.get("answer", ""))):
                reply = {**reply, "answer": HEADWORD[lang].format(heads[0]["word"])}
        plurals = {fold(h["plural"]) for h in heads if h.get("plural")}
        heads = [h for i, h in enumerate(heads) if i == 0 or fold(h["word"]) not in plurals]
        verbs = [v for v in dict.fromkeys(s.get("clause", {}).get("verb") for s in plan.get("sentences", [])) if v] if plan.get("intent") == "grammar" else []
        leftovers = [e for r in report if r["i"] == -1 for e in r["errors"]]
        return {"success": True, "prompt": prompt, "mode": mode, "language": lang, "model": model, "answer": reply.get("answer", ""),
                "headwords": heads, "verbs": verbs[:3], "lines": lines, "notes": [n for n in reply.get("notes", []) if self._note_ok(n)] + ([DROPPED[lang].format(dropped)] if dropped and len(lines) > 2 else []), "missing": reply.get("missing_words", []),
                "note_issues": [e for e in leftovers if e["rule"] != "gender-claim"], "input_check": original}

    def _note_ok(self, note):
        """Drop a note that states a gender the evidence does not support."""
        low = note.lower()
        says = {g for g, rx in (("f", r"feminine|مؤنث|مونث|ښځينه|ښځینه"), ("m", r"masculine|مذکر|نارينه|نارینه")) if re.search(rx, low)}
        if not says:
            return True
        nouns = [w for w in words(note) if self.k.gloss(w)["kind"] == "noun"]
        nouns += [CORE[w] for w in re.findall(r"[a-z]+", low) if w in CORE and self.k.gloss(CORE[w])["kind"] == "noun" and not nouns]
        genders = {self.k.gender(w) for w in nouns}
        feminines = {fold(f) for f in self.k.feminine.values()}
        for w in words(note):  # "use X for a woman" needs a feminine the dictionary lists
            if "f" in says and self.k.gloss(w)["kind"] == "adjective" and fold(w) not in feminines and fold(w) not in self.k.feminine:
                return False
        return None not in genders and genders <= says

    # ---- presentation helpers, also used by the API --------------------------------------
    def annotate(self, text):
        roman, exact = self.k.transliterate(text)
        return {"ormuri": text, "roman": roman, "roman_exact": exact,
                "words": [{"w": w, "ipa": self.k.ipa(w)[0], **self.k.gloss(w)} for w in words(text)]}

    def entry(self, e, full=False):
        noun = e["class"] == "noun"
        low = e["pos"].lower()
        out = {"id": e["id"], "word": e["hw"], "ipa": e["ipa"], "pos": e["pos"], "class": e["class"], "en": e["en"], "ur": e["ur"],
               "short": short(e["en"]), "count": self.k.count.get(fold(e["hw"]), 0), "gender": self.k.gender(e["hw"]) if noun else None}
        if noun and "pl" not in low and "vn" not in low and " " not in e["hw"]:
            listed = self.k.plurals.get(fold(e["hw"]))
            guess = listed or grammar.plural(e["hw"])
            out["plural"] = guess
            out["plural_source"] = "dictionary" if listed else "texts" if self.k.count.get(fold(guess)) else "rule"
        if e["class"] == "adjective" and self.k.feminine.get(fold(e["hw"])):
            out["feminine"] = self.k.feminine[fold(e["hw"])]
        if full:
            out["examples"] = e["ex"]
            out["usage"] = self.k.usage(e["hw"].split("،")[0]) if len(keys(e["hw"])) == 1 else []
        return out

    def verb_table(self, name):
        if name == "be":
            v = grammar.VERBS_BE
        elif name in grammar.VERBS:
            v = grammar.VERBS[name]
        else:
            return None
        rows = []
        for label, cells in grammar.table(v):
            rows.append({"label": label, "cells": [
                {"person": p, "text": t, "attested": bool(t) and all(self.k.count.get(k) or k in self.k.headwords for k in keys(t.replace("…", " ")))}
                for p, t in ((p, cells.get(p)) for p in grammar.PERSONS)]})
        return {"id": name, "infinitive": v["inf"], "ipa": self.k.transliterate(v["inf"])[0], "en": v["en"], "ur": v["ur"],
                "transitive": v["tr"], "note": v["note"], "rows": rows}


DROPPED = {"en": "{} more did not pass the grammar check and were left out. Ask again for others.", "ur": "مزید {} جملے قواعد کی جانچ میں پورے نہیں اترے، اس لیے نہیں دکھائے گئے۔ مزید کے لیے دوبارہ پوچھیں۔",
           "ps": "نورې {} جملې د ګرامر له کتنې تېرې نه شوې، ځکه ونه ښودل شوې. د نورو لپاره بیا وپوښتئ."}
LIST_TEXT = {"en": ["{} entries from the dictionary:", "The dictionary has {} entries that fit, out of the {} you asked for:", "I found no dictionary entries that fit. Try a wider topic or another letter."],
             "ur": ["لغت سے {} الفاظ:", "آپ نے {1} مانگے تھے؛ لغت میں {0} مناسب الفاظ ملے:", "لغت میں کوئی مناسب لفظ نہیں ملا۔ کوئی وسیع موضوع یا دوسرا حرف آزمائیں۔"],
             "ps": ["له قاموسه {} کلمې:", "تاسو {1} غوښتې وې؛ په قاموس کې {0} مناسبې کلمې وموندل شوې:", "په قاموس کې مناسبه کلمه ونه موندل شوه. پراخه موضوع یا بل توری وازمویئ."]}
HEADWORD = {"en": "The Ormuri word is «{}».", "ur": "ارموڑی لفظ «{}» ہے۔", "ps": "ارمړي کلمه «{}» ده."}
NO_ENTRY = {"en": "This dictionary has no entry for: {}. Rather than guess, we leave it open. Speakers may simply use the Urdu, Pashto or English word.",
            "ur": "اس لغت میں یہ لفظ موجود نہیں: {}۔ ہم اندازے سے لفظ نہیں بناتے۔ ممکن ہے بولنے والے اردو، پشتو یا انگریزی لفظ ہی استعمال کرتے ہوں۔",
            "ps": "په دې قاموس کې دا کلمه نشته: {}. موږ له ځانه کلمه نه جوړوو. ښايي ويونکي یې اردو، پښتو یا انګلیسي کلمه کاروي."}


def reply_language(prompt, planned, ui):
    """The script decides where it can; Ormuri itself is answered in the language of the interface."""
    if not re.search(r"[\u0600-\u06ff]", prompt):
        return planned if planned in LANGS and planned != "en" else "en"
    if re.search(r"[ہںٹڈڑگھ]", prompt):
        return "ur"
    if re.search(r"[ښږ]", prompt):
        return "ps"
    return planned if planned in ("ur", "ps") else ui if ui in LANGS else "en"


def field_en(text):
    """True if a translation meant for Urdu or Pashto readers is in Latin script."""
    return bool(re.search(r"[A-Za-z]{3}", text)) and not re.search(r"[\u0600-\u06ff]", text)


def _no_roman(text):
    return re.sub(r"(?<=[\u0600-\u06ff'’\"»])\s*\([^()\u0600-\u06ff]{1,30}\)", "", text)


_FORMS = {"eat": "ate eaten", "drink": "drank drunk", "go": "went gone", "come": "came", "see": "saw seen", "give": "gave given", "do": "did done does",
          "say": "said", "sit": "sat", "sleep": "slept asleep", "read": "read", "write": "wrote written", "take": "took taken", "bring": "brought", "know": "knew known",
          "buy": "bought", "sell": "sold", "run": "ran", "have": "has had", "find": "found", "hear": "heard", "speak": "spoke spoken", "stand": "stood", "fall": "fell fallen",
          "be": "is are am was were been", "think": "thought", "understand": "understood", "can": "could", "make": "made", "wear": "wore", "tell": "told", "get": "got"}
_PLAIN = set("a an the i you he she it we they is are am was were be been being do does did will shall has have had to in at on from with of there".split())
_OWNER = {"my": "1sg", "your": "2sg 2pl", "his": "3sg", "her": "3sg", "its": "3sg", "our": "1pl", "their": "3pl"}
_TO = {"me": "1sg", "him": "3sg", "her": "3sg", "us": "1pl", "them": "3pl"}


def unexpressed(english, clause):
    """Words of the English sentence that the planned clause would silently drop."""
    clause = clause or {}
    strings, owners = [], set()

    def walk(x):
        for key, v in x.items():
            if isinstance(v, dict):
                walk(v)
            elif key == "possessor":
                owners.add(v)
            elif isinstance(v, str) and key not in ("subject_person", "subject_gender", "recipient", "relation", "tense"):
                strings.append(v)

    walk(clause)
    verb = clause.get("verb", "")
    known = set(en_tokens(" ".join(strings)))
    for v in {verb, *(en_tokens(grammar.VERBS[verb]["en"]) if verb in grammar.VERBS else [])}:
        stem = v[:-1] if v.endswith("e") else v
        known |= {v, v + "s", v + "es", v + "d", stem + "ed", stem + "ing", stem + stem[-1:] + "ed", stem + stem[-1:] + "ing", *_FORMS.get(v, "").split()}
    left = []
    text = english.lower().replace("won't", "will not").replace("can't", "can not").replace("n't", " not").replace("’", "'")
    negative = clause.get("negative") or clause.get("tense") == "prohibitive"
    for w in re.findall(r"[a-z]+", re.sub(r"'(m|s|re|ll|ve|d)\b", "", text)):
        if w in _OWNER and owners & set(_OWNER[w].split()):
            continue
        if w in _TO and clause.get("recipient") == _TO[w]:
            continue
        if w == "not" and negative:
            continue
        if w not in _PLAIN and not set(en_tokens(w)) & known:
            left.append(w)
    if negative and " not" not in " " + text:
        left.append("(not)")
    return left


_TINY = set(keys("ا او آ کی که ته نر زر م ت ن ل ر وه دی دې بُو سُو هۀ يې په سۀ"))
