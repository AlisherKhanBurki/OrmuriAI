"""Dictionary, corpus evidence and look-ups. Loaded once at start-up."""
import json
import os
import re
from collections import Counter, defaultdict

from . import grammar
from .text import CLAUSE_END, fold, keys, words

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
ENCLITICS = ("وه", "یه", "ره", "مه", "م", "ت", "ن", "ل", "ر", "ه")

_LETTERS = {
    "ا": "ā", "آ": "ā", "ب": "b", "پ": "p", "ت": "t", "ټ": "ṭ", "ث": "s", "ج": "ǰ", "چ": "č", "ح": "h", "خ": "x", "څ": "t͡s",
    "ځ": "d͡z", "د": "d", "ډ": "ḍ", "ذ": "z", "ر": "r", "ړ": "ṛ", "ڒ": "ř", "ز": "z", "ژ": "ž", "ݫ": "ʑ", "س": "s", "ش": "š",
    "ݭ": "ɕ", "ص": "s", "ض": "z", "ط": "t", "ظ": "z", "ع": "", "غ": "ɣ", "ف": "f", "ق": "q", "ک": "k", "ګ": "ɡ", "ل": "l",
    "م": "m", "ن": "n", "ه": "ə", "ۀ": "əʰ", "و": "o", "ی": "ī", "ې": "e", "ۍ": "əy", "ئ": "əy",
}
_VOWELS = {"\u064e": "ʌ", "\u064f": "ʊ", "\u0650": "i"}
_CLASS = (("noun", r"n\b|vn|v n"), ("verb", r"v|imp|prs|aux"), ("adjective", r"adj"), ("adverb", r"adv"),
          ("pronoun", r"prn|pron"), ("particle", r"part|post|prep|cnj|conj|clit|encl|agent|inter|contr"), ("phrase", r"idiom|prov"))
_STOP = set("a an the of to is are was were be been and or in on at with for from by as that this it its his her their one's something "
            "someone some any not no used act state very make making do does did have has had can will would i you he she we they my your me "
            "him them our what how when where who why which say said word sentence ormuri translate".split())


def word_class(pos):
    p = (pos or "").lower()
    for name, rx in _CLASS:
        if re.match(rx, p):
            return name
    return "other"


def en_tokens(text):
    out = []
    for w in re.findall(r"[a-z]+", (text or "").lower()):
        if len(w) > 1:
            out.append(w)
            for end, rep in (("ies", "y"), ("sses", "ss"), ("ches", "ch"), ("shes", "sh"), ("s", "")):
                if w.endswith(end) and len(w) - len(end) >= 3 and not w.endswith("ss"):
                    out.append(w[: -len(end)] + rep)
                    break
    return out


class Knowledge:
    def __init__(self, data=DATA):
        def load(name):
            with open(os.path.join(data, name), encoding="utf-8") as f:
                return json.load(f)

        self.entries = load("dictionary.json")
        ev = load("evidence.json")
        self.count, self.gender_votes = ev["words"], ev["gender"]
        self.corpus = load("corpus.json")
        self.by_word, self._sounds = defaultdict(list), defaultdict(Counter)
        self.headwords, self.plurals, self.feminine = set(), {}, {}
        self.names = set()
        self.examples = []
        self.search_index = []
        self._index()
        self._settle_ipa()
        self._index_forms()
        self._index_corpus()

    # ---- indexing ---------------------------------------------------------------
    def _index(self):
        prev = None
        for i, e in enumerate(self.entries):
            e["id"] = i
            e["class"] = word_class(e["pos"])
            for variant in re.split(r"[،,/]", e["hw"]):
                k = " ".join(keys(variant))
                if not k:
                    continue
                self.by_word[k].append(e)
                self.headwords.update(k.split())
            hw, ipa = words(e["hw"]), e["ipa"].split()
            if len(hw) == len(ipa):
                for w, p in zip(hw, ipa):
                    self._ipa(w, p, 5 if len(hw) == 1 else 2)
            low = e["pos"].lower()
            if prev and e["class"] == prev["class"] and fold(e["hw"])[:2] == fold(prev["hw"])[:2]:
                if e["class"] == "noun" and re.search(r"\bpl\b", low) and "sg" not in low and not re.search(r"\bpl\b", prev["pos"].lower()):
                    self.plurals.setdefault(fold(prev["hw"]), e["hw"])
                if e["class"] == "adjective" and "fm" in low and "fm" not in prev["pos"].lower():
                    self.feminine.setdefault(fold(prev["hw"]), e["hw"])
            prev = e
            if re.match(r"(the )?name of", e["en"], re.I):
                self.names.update(keys(e["hw"]))
            for x in e["ex"]:
                ow, pw = words(x["or"]), x["ipa"].split()
                if len(ow) == len(pw):
                    for w, p in zip(ow, pw):
                        self._ipa(w, p)
                if x["en"] and x["or"]:
                    self.examples.append({**x, "hw": e["hw"], "keys": set(keys(x["or"])),
                                          "tokens": set(en_tokens(x["en"])) - _STOP, "ur_keys": set(keys(x["ur"]))})
            head = re.split(r"[;:.]", e["en"], maxsplit=1)[0]
            terms = [t.strip().lower() for t in re.split(r"[,;:/.]", e["en"]) if t.strip()]
            self.search_index.append((e, set(en_tokens(head)), set(en_tokens(e["en"])), terms, set(keys(e["ur"])),
                                      [t.strip() for t in re.split(r"[،,/]", fold(e["ur"]))]))

    def _ipa(self, w, p, weight=1):
        p = re.sub(r"[\[\]!?.,;“”\"]", "", p)
        if p:
            self._sounds[w][p] += weight

    def _settle_ipa(self):
        """The word and its transcription are not always aligned in the source, so the best supported one wins."""
        self.ipa_exact = {w: c.most_common(1)[0][0].strip("()") for w, c in self._sounds.items()}
        folded = defaultdict(Counter)
        for w, c in self._sounds.items():
            folded[fold(w)].update(c)
        self.ipa_fold = {k: c.most_common(1)[0][0].strip("()") for k, c in folded.items()}

    def _index_forms(self):
        """Every form the paradigm tables produce → a readable analysis."""
        self.forms = defaultdict(list)
        names = {"1sg": "I", "2sg": "you", "3sg": "he/she/it", "1pl": "we", "2pl": "you (pl.)", "3pl": "they"}
        for name, v in {**grammar.VERBS, "be": None}.items():
            if v is None:
                for t, row in grammar.COPULA.items():
                    for p, f in zip(grammar.PERSONS, row):
                        self._form(f, {"verb": "be", "en": "be", "tense": t.split("_")[0], "person": p}, names)
                continue
            if v.get("compound") or name == "understand":
                continue
            for p, f in zip(grammar.PERSONS, v["present"]):
                self._form(f, {"verb": name, "en": v["en"], "tense": "present", "person": p}, names)
            for g in ("m", "f", "pl"):
                if v["tr"]:
                    self._form(v[g], {"verb": name, "en": v["en"], "tense": "past", "agrees": g}, names)
            if not v["tr"] and v["m"]:
                for g in ("m", "f"):
                    for p in grammar.PERSONS:
                        self._form(grammar.past(v, p, g), {"verb": name, "en": v["en"], "tense": "past", "person": p, "gender": g}, names)
            for p, f in zip(("2sg", "2pl"), v["imp"]):
                self._form(f, {"verb": name, "en": v["en"], "tense": "command", "person": p}, names)

    def _form(self, form, info, names):
        if not form:
            return
        k = " ".join(keys(form))
        who = names.get(info.get("person"), "")
        agrees = {"m": "masculine object", "f": "feminine object", "pl": "plural object"}.get(info.get("agrees"), "")
        info = {**info, "label": f"{info['en']} · {info['tense']}" + (f" · {who or agrees}" if who or agrees else "")}
        if info not in self.forms[k]:
            self.forms[k].append(info)

    def _index_corpus(self):
        self.lines, self.line_index = [], defaultdict(list)
        for work in ("stories", "prechaak", "proverbs", "idioms", "luke"):
            w = self.corpus[work]
            for item in w["items"]:
                for clause in re.split(r"[۔؟!\n]+", item["text"]):
                    clause = re.sub(r"\s+", " ", clause).strip(" ‘’“”\"'،")
                    ks = keys(clause)
                    if 4 <= len(ks) <= 16:
                        n = len(self.lines)
                        self.lines.append({"or": clause, "source": f"{w['title']} · {item['title']}"})
                        for k in set(ks):
                            if len(self.line_index[k]) < 60:
                                self.line_index[k].append(n)

    # ---- facts --------------------------------------------------------------------
    def attested(self, word):
        """'dictionary' | 'texts' | 'form' | 'clitic' | 'name' | None"""
        k = fold(word)
        if not k or k in self.headwords:
            return "dictionary"
        if k in self.forms:
            return "form"
        if self.count.get(k, 0) >= 2:
            return "texts"
        for c in ENCLITICS:
            stem = k[: -len(c)]
            if k.endswith(c) and len(stem) >= 2 and (stem in self.headwords or stem in self.forms or self.count.get(stem, 0) >= 2):
                return "clitic"
        return "texts" if self.count.get(k) else None

    def gender(self, noun):
        """'m' | 'f' | None. None means the sources do not settle it."""
        k = fold(noun)
        for e in self.by_word.get(k, []):
            low = e["pos"].lower()
            if e["class"] == "noun" and "fm" in low:
                return "f"
            if e["class"] == "noun" and "masc" in low:
                return "m"
        m, f = self.gender_votes.get(k, (0, 0))
        if m + f >= 3 and max(m, f) / (m + f) >= 0.8:
            return "m" if m > f else "f"
        if k in _FEMALE:
            return "f"
        if k in _MALE:
            return "m"
        if len(k) > 2 and k.endswith("ه") and m <= f:
            return "f"
        return None

    def plural(self, noun):
        return self.plurals.get(fold(noun)) or grammar.plural(noun)

    def ipa(self, word):
        """(pronunciation, exact?) – from the dictionary when it has the word, otherwise by letter."""
        w = word.replace("\u200f", "")
        if fold(w) in FUNCTION_IPA:
            return FUNCTION_IPA[fold(w)], True
        if w in self.ipa_exact:
            return self.ipa_exact[w], True
        k = fold(w)
        if k in self.ipa_fold:
            return self.ipa_fold[k], True
        for c, sound in (("وه", "wə"), ("مه", "mə"), ("م", "əm"), ("ت", "ət"), ("ن", "ən"), ("ل", "əl"), ("ر", "ir"), ("ه", "ə")):
            if k.endswith(c) and len(k) - len(c) >= 2 and k[: -len(c)] in self.ipa_fold:
                return self.ipa_fold[k[: -len(c)]] + "ˈ" + sound, True
        return self._spell(w), False

    @staticmethod
    def _spell(w):
        w = w.translate(str.maketrans({"ي": "ی", "ك": "ک", "ہ": "ه", "ے": "ې", "ؤ": "ٶ", "ں": "ن"}))
        out, vowel = [], True
        for i, ch in enumerate(w):
            nxt = w[i + 1: i + 2]
            if ch in _VOWELS:
                out.append(_VOWELS[ch])
                vowel = True
            elif ch == "\u0651" and out:
                out.append(out[-1])
            elif ch == "ٶ":
                out.append("ʌw")
                vowel = True
            elif ch in _LETTERS:
                s = _LETTERS[ch]
                if ch == "ا" and i == 0 and nxt in _VOWELS:
                    s = ""
                is_v = s[:1] in "āəeoīi" if s else True
                if ch in "وی" and (i == 0 or nxt in "اېوۀئی" and nxt):
                    s, is_v = ("w" if ch == "و" else "y"), False
                if not is_v and not vowel and out:
                    out.append("ə")
                out.append(s)
                vowel = is_v
        return "".join(out)

    def transliterate(self, text):
        out, exact = [], True
        for part in re.findall(r"[^\s۔،؛؟!,.:«»()\-–—/]+|[۔،؛؟!,.:()\-–—/]", text):
            if words(part):
                s, ok = self.ipa(part)
                if out and fold(part) in ("م", "ت", "ن", "ل", "ر") and out[-1][-1:] not in ".,;?!":
                    out[-1] += "ˈ" + s
                else:
                    out.append(s)
                exact &= ok
            elif out:
                out[-1] += {"۔": ".", "،": ",", "؛": ";", "؟": "?"}.get(part, part if part in "!,.:?" else " " + part)
        return " ".join(out), exact

    def gloss(self, word):
        """Best short explanation of one word, for the word-by-word view."""
        k = fold(word)
        if k in FUNCTION_WORDS:
            return {"en": FUNCTION_WORDS[k], "ur": FUNCTION_UR.get(k, ""), "kind": "grammar"}
        if k in self.forms:
            f = self.forms[k][0]
            return {"en": f["label"], "kind": "verb"}
        for cand, tail in [(k, "")] + [(k[: -len(c)], c) for c in ENCLITICS if k.endswith(c) and len(k) - len(c) >= 2]:
            hits = self.by_word.get(cand)
            if hits:
                exact = [e for e in hits if e["hw"] == word] or hits
                e = next((x for x in exact if x["en"]), exact[0])
                note = f" + {CLITIC_NOTES[tail]}" if tail in CLITIC_NOTES else ""
                return {"en": short(e["en"]) + note, "ur": e["ur"][:60], "kind": e["class"], "id": e["id"]}
            if tail and cand in self.forms:
                return {"en": self.forms[cand][0]["label"] + f" + {CLITIC_NOTES.get(tail, tail)}", "kind": "verb"}
        return {"en": "", "kind": "text" if self.count.get(k) else "unknown"}

    # ---- retrieval -----------------------------------------------------------------
    def search(self, query, limit=20, cls=None):
        """Dictionary search in Ormuri, English, Urdu or romanisation."""
        q = (query or "").strip().lower()
        k, ekeys, scored = fold(q), [t for t in en_tokens(q)], []
        arabic = bool(words(q))
        for e, head, allt, terms, ur, urterms in self.search_index:
            if cls and e["class"] != cls:
                continue
            s = 0
            if arabic:
                h = fold(e["hw"])
                if h == k:
                    s = 100
                elif k in urterms:
                    s = 80
                elif h.startswith(k):
                    s = 50 - min(len(h) - len(k), 20)
                elif k in ur:
                    s = 35
                elif len(k) > 2 and k in h:
                    s = 20
            elif q:
                if q in terms or "to " + q in terms:
                    s = 90 - min(terms.index(q) if q in terms else terms.index("to " + q), 8) * 4
                elif q in head:
                    s = 55 - min(len(head), 15)
                elif ekeys and any(t in head for t in ekeys[:1]) and len(ekeys) <= 2:
                    s = 40 - min(len(head), 15)
                elif q in allt:
                    s = 15
                plain = re.sub(r"[^a-zəʌʊ]", "", e["ipa"].lower())
                if plain == q:
                    s = max(s, 70)
            if s:
                s += min(self.count.get(fold(e["hw"]), 0), 40) / 5
                if " " in e["hw"]:
                    s -= 4
                if re.match(r"(the )?name of", e["en"], re.I):
                    s -= 40
                scored.append((s, -e["id"], e))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        return [e for s, _, e in scored if s > 0][:limit]

    def find_examples(self, english, ormuri_keys, limit=10):
        want, okeys = set(en_tokens(english)) - _STOP, set(ormuri_keys)
        scored = []
        for x in self.examples:
            s = 3 * len(want & x["tokens"]) + 2 * len(okeys & x["keys"])
            if s and len(x["keys"]) <= 18:
                scored.append((s - len(x["keys"]) / 12, x))
        scored.sort(key=lambda t: -t[0])
        return [x for _, x in scored[:limit]]

    def usage(self, word, limit=5):
        """Real sentences from the texts that contain the word."""
        ids = self.line_index.get(fold(word), [])
        rows = sorted((self.lines[i] for i in ids), key=lambda r: abs(len(r["or"]) - 45))
        return rows[:limit]


def short(en, n=60):
    s = re.split(r"[;:.]", re.sub(r"^\W+", "", en or ""), maxsplit=1)[0].strip()
    return s if len(s) <= n else s[:n].rsplit(" ", 1)[0] + "…"


_FEMALE = {fold(w) for w in "ځرکۀ دوکه ماوه خوار دُوه دُوَّه زاله ترۀ ناک وزۀ خرۀ پُس مئ زلماوه".split()}
_MALE = {fold(w) for w in "سَړَئ کُولک کُولَک پيے پيې مرزا کُلان زال تا مالی سپک خر پینګ بُز".split()}
CLITIC_NOTES = {"م": "my / I", "ت": "your / you", "وه": "his, her / he, she", "ن": "our, your, their / we, you, they",
                "ل": "to him, her, them", "ر": "to me, us", "ه": "his, her / he, she", "مه": "I … it", "ره": "to me"}
FUNCTION_WORDS = {fold(k): v for k, v in {
    "بُو": "present / habitual marker", "سُو": "future marker", "نَک": "not", "مک": "don't", "ا": "the", "سۀ": "a, one",
    "ته": "of", "که": "that, if", "يې": "focus marker (is, as for)", "ال": "to him/her/them, thither", "ل": "to him/her/them, thither",
    "له": "to him/her/them", "اِر": "to me/us, hither", "ر": "to me/us, hither", "ره": "to me/us", "دل": "to you", "م": "my / I (agent)",
    "ت": "your / you (agent)", "وه": "his, her / he, she (agent)", "وې": "his, her / he, she (agent)", "ن": "our, your, their / we, you, they (agent)",
    "دی": "from it, them (known)", "دې": "from it, them (unknown)", "کی": "to, for", "نر": "in; house", "نره": "inside", "زر": "on, upon",
    "لاسته": "from", "ګیرډ": "with", "پاره": "for", "په": "on, by, with", "او": "and; he, this", "آ": "she, this (f.); yes", "ائ": "they, these",
    "از": "I", "تُو": "you", "ماخ": "we", "تیوس": "you (pl.)", "افۀ": "he, that", "افا": "she, that (f.)", "افئ": "they, those",
    "ترمُن": "my, mine", "ترتُو": "your", "ترماخ": "our", "ترتیوس": "your (pl.)", "کُومُن": "me (to me)", "کُوتُو": "you (to you)",
    "کُورۀ": "him, her (to)", "کُوماخ": "us (to)", "کُوتیوس": "you pl. (to)", "کُورئ": "them (to)", "څۀ": "what", "کوک": "who", "کان": "when",
    "ګُده": "where", "کؤڅ": "where", "کيې": "why", "څخل": "how", "څال": "how", "څُون": "how many", "ګۀ": "also, too", "خه": "but, well",
    "بيې": "then, again", "زُت": "very, many", "وینر": "in it", "ویزر": "on it", "پېری": "now", "صبا": "tomorrow", "پران": "yesterday", "سن": "today",
    "ا يي": "this very", "رۀ": "him (oblique)", "رئ": "them (oblique)", "پا": "her, it (oblique)", "فۀ": "that (oblique)", "پۀ": "this (oblique)",
}.items()}
FUNCTION_UR = {fold(k): v for k, v in {
    "بُو": "حال / عادت کی علامت", "سُو": "مستقبل کی علامت", "نَک": "نہیں", "مک": "مت", "ا": "معرفہ کی علامت (the)", "سۀ": "ایک", "ته": "کا، کی، کے", "که": "کہ، اگر",
    "يې": "تاکید / ربط کی علامت", "ال": "اس کو، ان کو؛ اُدھر", "ل": "اس کو، ان کو؛ اُدھر", "له": "اس کو، ان کو", "اِر": "مجھے، ہمیں؛ اِدھر", "ر": "مجھے، ہمیں؛ اِدھر", "دل": "تجھے، تمہیں",
    "م": "میں نے / میرا", "ت": "تو نے / تیرا", "وه": "اس نے / اس کا", "وې": "اس نے / اس کا", "ن": "ہم نے، تم نے، انہوں نے / ہمارا، تمہارا، ان کا", "کی": "کو، کی طرف", "نر": "میں؛ گھر", "زر": "پر",
    "لاسته": "سے", "ګیرډ": "کے ساتھ", "پاره": "کے لیے", "او": "اور؛ وہ، یہ", "آ": "وہ (مؤنث)؛ ہاں", "ائ": "وہ (جمع)", "از": "میں", "تُو": "تم، تو", "ماخ": "ہم", "تیوس": "آپ سب", "ترمُن": "میرا", "ترتُو": "تمہارا",
    "ترماخ": "ہمارا", "ترتیوس": "آپ سب کا", "کُومُن": "مجھ (کو)", "کُوتُو": "تم (کو)", "کُورۀ": "اس (کو)", "کُوماخ": "ہم (کو)", "څۀ": "کیا", "کوک": "کون", "کان": "کب", "ګُده": "کہاں", "کيې": "کیوں", "څخل": "کیسا",
    "څال": "کیسا", "ګۀ": "بھی", "خه": "لیکن، خیر", "بيې": "پھر", "زُت": "بہت", "پېری": "ابھی", "صبا": "کل (آنے والا)", "پران": "کل (گزرا ہوا)", "سن": "آج",
}.items()}
FUNCTION_IPA = {fold(k): v for k, v in {
    "م": "əm", "ت": "ət", "ن": "ən", "ل": "əl", "ر": "ir", "ال": "əl", "اِر": "ir", "دل": "dəl", "وه": "wə", "وې": "wē", "له": "lə", "ره": "rə",
    "يې": "ye", "بُو": "bu", "سُو": "su", "نَک": "nʌk", "مک": "mʌk", "از": "ʌz", "تُو": "tʊ", "او": "oˈ", "آ": "ā", "ماخ": "māx", "تیوس": "tyōs",
    "ائ": "ʌy", "ته": "tə", "که": "kə", "کی": "ki", "نر": "nʌr", "زر": "zər", "لاسته": "lāstə", "ګیرډ": "ɡirʌḍ", "سۀ": "səʰ", "هۀ": "hʌ",
}.items()}
# ا and آ fold together only in spelling-poor sources; keep the article short
FUNCTION_IPA[fold("ا")] = "a"
