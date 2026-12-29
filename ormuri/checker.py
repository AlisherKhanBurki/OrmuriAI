"""
Rule checks for Ormuri sentences.

An *error* is something the sources contradict or do not contain; a *note* is worth a second
look. The checker is calibrated on real Ormuri: tests/test_engine.py runs it over the attested
sentences and fails if it starts to complain about them.
"""
import re

from . import grammar
from .text import CLAUSE_END, fold, keys, words

F = fold
_SUBJECT = {F("از"): "1sg", F("تُو"): "2sg", F("ماخ"): "1pl", F("تیوس"): "2pl"}
_TAM = {F("بُو"), F("سُو")}
_CLITICS = {F(w) for w in "م ت ن وه وې ال ل له اِر ر ره دل دی دې بُو سُو يې مه یه خه ګۀ ده لې ان".split()}
# Words the sources never use, which a model tends to borrow from Pashto or Urdu
_FOREIGN = {F(k): v for k, v in {
    "لاندې": "ځېمه (under)", "ولې": "کيې (why)", "راغی": "زوک (came)", "کلی": "شور (town, village)",
    "ښه": "سِر (good)", "ښځه": "ځرکۀ (woman)", "کول": "کېک (to do)", "تلل": "څېک (to go)", "یم": "هوم (I am)", "دي": "",
    "ہے": "هۀ (is)", "ہیں": "یِن (are)", "میں": "نر (in)", "اور": "او (and)", "نہیں": "نَک (not)", "تھا": "بیوک (was)", "سُبا": "صبا (tomorrow)",
    "ډوډی": "نوړی (bread)", "اوبه": "وک (water)", "کور": "نر (house)", "ورور": "مرزا (brother)", "زوا": "زا (comes)", "غوېم": "غؤسم (I say)",
    "هېن": "يېن (we are)",
}.items() if v and F(k) not in ("هیں",)}
_POSTPOS = {F("کی"), F("لاسته"), F("ګیرډ"), F("زر"), F("نر")}
# ماخ کی، تیوس کی، تُو کی are all found in the texts next to کُوماخ کی …; only از never is
_OBLIQUE = {F("از"): "کُومُن"}
_ANY_PRONOUN = set(_SUBJECT) | {F(w) for w in "او آ ائ افۀ افا افئ".split()}


class Checker:
    def __init__(self, knowledge):
        self.k = knowledge
        self.present, self.past_tr = {}, {}
        for name, v in grammar.VERBS.items():
            if v.get("compound") or name in ("understand", "can"):
                continue
            for p, f in zip(grammar.PERSONS, v["present"]):
                if f:
                    self.present.setdefault(F(f), set()).add(p)
            if v["tr"] and name not in ("say", "see", "want", "hear"):
                for g in ("m", "f", "pl"):
                    if v[g]:
                        self.past_tr.setdefault(F(v[g]), set()).add((name, g))
        for row in (grammar.COPULA["present"],):
            for p, f in zip(grammar.PERSONS, row):
                self.present.setdefault(F(f), set()).add(p)
        self.imperatives = {F(f) for v in grammar.VERBS.values() for f in v["imp"] if f and " " not in f}
        self.infinitives = {F(v["inf"]) for v in grammar.VERBS.values() if " " not in v["inf"]}

    def check(self, text, names=(), strict=False):
        """strict: for lines a model wrote, where a loose reading should be rephrased rather than taught."""
        errors, notes = [], []
        allowed = {F(w) for n in names for w in words(n)}

        def err(rule, word, message, fix=""):
            item = {"rule": rule, "word": word, "message": message, "fix": fix}
            if item not in errors:
                errors.append(item)

        for w in words(text):
            k = F(w)
            if k in allowed or k in self.k.names or k.isdigit():
                continue
            if k in _FOREIGN and not self.k.count.get(k, 0) > 5:
                err("borrowed", w, f"'{w}' is not Ormuri.", _FOREIGN[k])
                continue
            seen = self.k.attested(w)
            if not seen:
                near = self.near(k)
                err("unknown-word", w, f"'{w}' is not in the dictionary or the texts.", ", ".join(near))
            elif seen == "texts" and self.k.count.get(k, 0) == 1:
                notes.append({"rule": "rare", "word": w, "message": f"'{w}' occurs only once in the texts."})

        for clause in CLAUSE_END.split(text or ""):
            w = keys(clause)
            for part in self._split(w):
                self._clause(part, err)
        soft = err if strict else lambda rule, word, message, fix="": notes.append({"rule": rule, "word": word, "message": message, "fix": fix})
        self._doubtful(keys(text or ""), soft)
        return {"errors": errors, "notes": notes, "ok": not errors}

    def _doubtful(self, w, soft):
        """Patterns that the texts use only in subordinate clauses, or never."""
        nar = F("نر")
        for i in range(len(w) - 2):
            if w[i] == nar == w[i + 2] and w[i + 1] != nar and w[i + 1] not in _CLITICS and w[i + 3: i + 4] != [nar]:
                soft("place", "نر", "'In' (نر) follows its noun once; it is not put on both sides.", self._show(w[i + 1]) + " نر")
        if len(w) > 2 and w[0] in _SUBJECT and w[-1] not in self.present and w[-1] not in self.infinitives and self._bare_noun(w[-1]) \
                and any(x in self.present or x in self.infinitives for x in w[1:-1]):
            soft("verb-last", w[-1], "The verb comes last; its object stands before it.", "")
        have = {F(x or "") for x in grammar.VERBS["have"]["present"]}
        plain = {x for x in self.present if x not in self._copula() and x not in have and x not in self.imperatives and x not in self.infinitives}
        if w and w[-1] in plain and not set(w) & (_TAM | {F("که"), F("مک"), F("چيو"), F("تا")}):
            soft("present-marker", w[-1], "A statement about the present needs بُو after the first phrase (سُو for the future).", "بُو … " + self._show(w[-1]))

    def ongoing_past(self, text):
        """بُو + infinitive with a pronoun subject, which means 'was …ing'."""
        w = keys(text)
        return len(w) > 2 and w[0] in _SUBJECT and F("بُو") in w and w[-1] in self.infinitives and w[-1] not in self.present

    @staticmethod
    def _split(w):
        """Break at که / او + new subject so that agreement is judged inside one clause."""
        out, cur = [], []
        for i, x in enumerate(w):
            joins = x == F("که") or (x == F("او") and i + 1 < len(w) and cur and (w[i + 1] in _SUBJECT or cur[-1] in _VERBISH(cur)))
            if joins and cur:
                out.append(cur)
                cur = []
            else:
                cur.append(x)
        return out + ([cur] if cur else [])

    def _clause(self, w, err):
        if len(w) < 2:
            return
        for a, b in zip(w, w[1:]):
            if a in _OBLIQUE and b in _POSTPOS and not (b == F("نر")) and not (b == F("زر")):
                err("oblique", a, f"Before '{b}' the pronoun takes its oblique form.", _OBLIQUE[a] + " " + b)
        if F("ته") in w:
            for a, b, c in zip(w, w[1:], w[2:]):
                if (a, b, c) == (F("ته"), F("نر"), F("نره")):
                    err("place", "ته نر نره", "'In the house' takes no ته.", "نر نر")
        for a, b in zip(w, w[1:]):
            if F("مک") in (a, b) and (a in _TAM or b in _TAM):
                err("prohibition", "مک", "'Don't' (مک) goes with a command form, without بُو or سُو.", "")
            if a in _TAM and b in _TAM and a != b:
                err("tense", "بُو سُو", "A verb takes either بُو or سُو, not both.", "")
        tam = [i for i, x in enumerate(w) if x in _TAM]
        if w[0] in _TAM and w[1] in _ANY_PRONOUN:
            err("clitic-position", w[0], "بُو / سُو follow the subject; they do not open the clause.", self._show(w[1]) + " " + w[0])
        # person agreement: pronoun subject first, one present verb last
        subj = next((x for x in w[:1] if x in _SUBJECT), None)
        end = [x for x in w if x not in _CLITICS]
        last = end[-1] if end else ""
        if subj and (w[1] in _POSTPOS or w[1] == F("ته") or any(x in _ANY_PRONOUN for x in w[1:])):
            subj = None
        if subj and last in self.present and last not in self.infinitives and (tam or last in self._copula()):
            ok = self.present[last]
            person = _SUBJECT[subj]
            if person not in ok and last not in self.imperatives:
                right = self._same_verb(last, person)
                err("agreement", last, f"The verb ending does not match the subject '{self._show(subj)}'.", right)
        # past transitive verb agrees with its object
        for i, x in enumerate(w):
            if x in self.past_tr and i > 0 and not tam:
                obj = next((y for y in reversed(w[:i]) if y not in _CLITICS and y != F("نک")), None)
                gset = {g for _, g in self.past_tr[x]}
                if not obj or not self._bare_noun(obj) or gset >= {"m", "f"}:
                    continue
                g, votes = self.k.gender(obj), sum(self.k.gender_votes.get(obj, (0, 0)))
                named = {n for n, _ in self.past_tr[x]}
                if g in ("m", "f") and g not in gset and "pl" not in gset and votes >= 3 and named <= {"eat", "drink", "do", "give", "find", "take"}:
                    name = next(iter(named))
                    err("object-agreement", x, f"The past verb agrees with its object; '{self._show(obj)}' is {'feminine' if g == 'f' else 'masculine'}.",
                        grammar.VERBS[name][g] or "")

    def _bare_noun(self, k):
        hits = self.k.by_word.get(k, [])
        return bool(hits) and all(e["class"] == "noun" for e in hits)

    @staticmethod
    def _copula():
        return {F(x) for x in grammar.COPULA["present"]}

    def _show(self, k):
        hits = self.k.by_word.get(k)
        return hits[0]["hw"] if hits else k

    @staticmethod
    def _same_verb(form, person):
        i = grammar.PERSONS.index(person)
        for row in [v["present"] for v in grammar.VERBS.values()] + [grammar.COPULA["present"]]:
            if form in [F(x or "") for x in row] and row[i]:
                return row[i]
        return ""

    def near(self, k, n=4):
        """Closest real words by edit distance (skeleton first)."""
        best = []
        for h in self.k.headwords:
            if abs(len(h) - len(k)) <= 1 and h[:1] == k[:1]:
                d = _distance(h, k)
                if d <= (1 if len(k) < 5 else 2):
                    best.append((d, -self.k.count.get(h, 0), h))
        return [self._show(h) for _, _, h in sorted(best)[:n]]


def _VERBISH(_cur):
    return {F(x) for x in "هۀ یِن بیوک بُک بُکِن دوک داک داکِن زوک زاک څېک څاک هوم يېن هې خوالک توتک ݭیوک سُک".split()}


def _distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]
