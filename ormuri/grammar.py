"""
Rule-based grammar of Kaniguram Ormuri: verb paradigms, pronouns, plurals and a clause builder.

Sources: Rozi Khan Burki's Primer 2 (pp. 24-49, 86-89), the Infinitive Verbs book and the
dictionary manuscript. Irregular forms below were each checked against the corpus; a cell the
sources do not settle is None, and the builder refuses to use it instead of guessing.
"""
from .text import fold

PERSONS = ("1sg", "2sg", "3sg", "1pl", "2pl", "3pl")
PRONOUNS = {"1sg": "از", "2sg": "تُو", "3sg": "او", "1pl": "ماخ", "2pl": "تیوس", "3pl": "ائ"}
PRONOUN_IPA = {"1sg": "ʌz", "2sg": "tʊ", "3sg": "oˈ", "1pl": "māx", "2pl": "tyōs", "3pl": "ʌy"}
OBLIQUE = {"1sg": "کُومُن", "2sg": "کُوتُو", "3sg": "کُورۀ", "1pl": "کُوماخ", "2pl": "کُوتیوس", "3pl": "کُورئ"}
POSSESSIVE = {"1sg": "ترمُن", "2sg": "ترتُو", "3sg": "ته رۀ", "1pl": "ترماخ", "2pl": "ترتیوس", "3pl": "ته رئ"}
AGENT = {"1sg": "م", "2sg": "ت", "3sg": "وه", "1pl": "ن", "2pl": "ن", "3pl": "ن"}
DATIVE = {"1sg": "اِر", "1pl": "اِر", "2sg": "دل", "2pl": "دل", "3sg": "ال", "3pl": "ال"}
COPULA = {
    "present": ("هوم", "هې", "هۀ", "يېن", "هئ", "یِن"),
    "subjunctive": ("بېم", "بی", "بَۀ", "بيېن", "بئ", "بېن"),
    "past_m": ("بیوکم", "بیوکې", "بیوک", "بُک يېن", "بُکئ", "بُکِن"),
    "past_f": ("بُکم", "بُکې", "بُک", "بُک يېن", "بُکئ", "بُکِن"),
}


def _pal(stem):
    """س becomes ݭ and ز becomes ݫ before a y-ending (غؤس → غؤݭی, بیز → بیݫی)."""
    return stem[:-1] + {"س": "ݭ", "ز": "ݫ"}.get(stem[-1], stem[-1])


def present_i(stem, soft=False):
    """غُرزم، غُرز، غُرزی … (Primer 2 p.86)"""
    s = _pal(stem) if soft else stem
    return (stem + "م", stem, s + "ی", s + "يېن", stem + "ئ", s + "ِن")


def present_a(stem):
    """رسم، رس، رسا … 3sg in -ا with 3pl in -ېن"""
    return (stem + "م", stem, stem + "ا", stem + "يېن", stem + "ئ", stem + "ېن")


def present_t(stem):
    """غُرزېم، غُرزېوی، غُرزَوی … transitive class (Primer 2 p.89)"""
    return (stem + "ېم", stem + "ېوی", stem + "َوی", stem + "يېن", stem + "َوئ", stem + "َوِن")


def V(inf, en, ur, tr, present, m, f, pl=None, imp=None, note=""):
    return {"inf": inf, "en": en, "ur": ur, "tr": tr, "present": tuple(present), "m": m, "f": f,
            "pl": pl or (f + "ِن" if f else None), "imp": imp or (None, None), "note": note, "class": "listed"}


N6 = (None,) * 6
VERBS = {
    "become": V("ݭیوک", "become", "ہو جانا", False, ("سېم", "سُن", "سَۀ", "ݭيېن", "سئ", "سېن"), "ݭیوک", "سُک", imp=("سُن", "سئ")),
    "come": V("زوک", "come", "آنا", False, ("زوم", "زئ", "زا", "زېن", "زایٛ", "زېن"), "زوک", "زاک", imp=("زئ", "زایٛ")),
    "go": V("څېک", "go", "جانا", False, ("څوم", "چیو", "څَوا", "څېن", "څوئ", "څېن"), "څېک", "څاک", "څوکِن", ("چیو", "څوئ"),
            "The past usually carries the direction clitic ال: از ال څېکم."),
    "do": V("دوک", "do, make", "کرنا", True, ("کېم", "کېوی", "کوی", "کيېن", "کوئ", "کَوِن"), "دوک", "داک", imp=("کېون", "کوئ")),
    "give": V("ڒیوک", "give", "دینا", True, ("ڒوم", "ڒېری", "ڒوی", "ڒېن", "ڒوئ", "ڒوِن"), "ڒیوک", "ڒُوک", imp=("ڒَۀ", "ڒوئ")),
    "eat": V("خولَّک", "eat", "کھانا", True, ("خورم", "خور", "خوری", "خورېن", "خورئ", "خورېن"), "خولَّک", "خوالک", imp=("خرون", "خورئ")),
    "drink": V("تتَّک", "drink", "پینا", True, ("ترِم", "تر", "تری", "تريېن", "ترئ", "ترِن"), "تتَّک", "توتک", imp=("ترون", "ترئ")),
    "bring": V("وُلَّک", "bring", "لانا", True, ("ورم", "وَر", "وری", "وريېن", "ورئ", "ورِن"), "وُلَّک", "ولک", imp=("وَر", "ورئ")),
    "take": V("وریوک", "take, pick up", "لینا، اٹھانا", True, ("وُرم", "وُر", "وُری", "وُريېن", "وُرئ", "وُرِن"), "وریوک", "ورُوک", imp=("وُر", "وُرئ")),
    "say": V("غوېک", "say, tell", "کہنا", True, ("غؤسم", "غؤس", "غؤݭی", "غؤݭيېن", "غؤسئ", "غؤݭِن"), "غوېکِن", "غوېکِن", "غوېکِن", ("غؤس", "غؤسئ"),
             "In stories 'said' is almost always the plural غوېکِن."),
    "see": V("ديېک", "see", "دیکھنا", True, ("ځُونېم", "ځُونی", "ځُونۀ", "ځُونيېن", "ځُونئ", "ځُونېن"), "ديېک", "دېک", "ديېکِن", ("ځُون", None)),
    "look": V("جیرېک", "look at", "دیکھنا، جانچنا", True, ("جیرېم", "جیرېوی", "جیرَوی", "جیريېن", "جیرَوئ", "جیرَوِن"), "جیرېک", "جیرَوَک", imp=("جیرېون", "جیرَوَئ")),
    "hear": V("امَريېک", "hear, listen", "سننا", True, ("امَرم", "امَر", "امَرا", "امَريېن", "امَرئ", "امَرېن"), "امَريېک", "امَرک", imp=("امَر", "امَرئ")),
    "speak": V("ژغيېک", "speak, talk", "بولنا", False, present_a("ژغ"), "ژغيېک", "ژغک", imp=("ژغ", "ژغئ")),
    "sit": V("نستک", "sit down", "بیٹھنا", False, ("نوم", "نئ", "نا", "نېن", "نایٛ", "نېن"), "نستک", "ناسک", imp=("نئ", "نایٛ")),
    "stand": V("تيېک", "stand", "کھڑا ہونا", False, ("هنشتم", "هنشت", "هنشتا", "هنشتيېن", "هنشتئ", "هنشتېن"), "تيېک", "تک", imp=("تي", "تئ")),
    "sleep": V("نوستک", "sleep", "سونا", False, ("ګَلم", "ګَل", "ګَلا", "ګَليېن", "ګَلئ", "ګَلېن"), "نوستک", "نواسک", imp=("نوون", None)),
    "go_out": V("نغوک", "go out, come out", "نکلنا", False, present_i("نِس", True), "نغوک", "نغک", imp=("نِس", "نِسئ")),
    "enter": V("وغیوک", "enter", "اندر جانا", False, N6, "وغیوک", "وغُّک", imp=("ويېس", None)),
    "stay": V("هنݫیوک", "stay behind, remain", "رہ جانا", False, present_i("هنزن"), "هنݫیوک", "هنزُک", imp=("هنزن", "هنزنئ")),
    "die": V("مُلَّک", "die", "مرنا", False, present_i("مر"), "مُلَّک", "ملک", imp=("مر", "مرئ")),
    "kill": V("وݫیوک", "kill", "مار ڈالنا", True, N6, "وݫیوک", "وزُک", imp=("وَزن", None)),
    "beat": V("ځوک", "beat, hit", "مارنا", True, ("دېم", "دی", "دَۀ", "ديېن", "دَئ", "دېن"), "ځوک", "ځک", imp=("دون", "دَئ")),
    "find": V("ووک", "find, get", "پانا", True, ("ووم", "ووی", "ووی", "وويېن", "ووئ", "ووِن"), "ووک", "واک"),
    "fall": V("غؤشتک", "fall", "گرنا", False, ("غوزم", "غوز", "غوزا", "غوزيېن", "غوزئ", "غوزېن"), "غؤشتک", "غواشک"),
    "leave": V("وتَّک", "leave, let go", "چھوڑنا", True, ("ژېم", "ژی", "ژۀ", "ژيېن", "ژئ", "ژېن"), "وتَّک", "ووتک", imp=("ژون", "ژئ")),
    "keep": V("نیوک", "put, keep", "رکھنا", True, ("نیوم", "نیو", "نیوی", "نیويېن", "نیوئ", "نیوِن"), "نیوک", "ناک", imp=("نیون", None)),
    "hold": V("نوک", "hold, catch", "پکڑنا", True, ("نسم", "نس", "نسا", "نسيېن", "نسئ", "نسېن"), "نوک", "نک", imp=("نس", "نسئ")),
    "open": V("میوک", "open", "کھولنا", True, N6, "میوک", None, imp=("میوز", None)),
    "cook": V("پخک", "cook", "پکانا", True, ("بیزم", "بیز", "بیݫی", "بیݫيېن", "بیزئ", "بیݫِن"), "پخک", "پیوخک", imp=("بیز", "بیزئ")),
    "burn": V("برشتک", "burn", "جلنا", False, present_i("برس", True), "برشتک", "بروشک", imp=("برس", "برسئ")),
    "cry": V("ڒُستک", "cry, weep", "رونا", False, present_a("ڒوَّ")[:3] + (None, None, None), "ڒُستک", None, imp=("ڒيو", None)),
    "laugh": V("خنيېک", "laugh", "ہنسنا", False, present_a("خن"), "خنيېک", "خنک"),
    "fear": V("ډريېک", "be afraid", "ڈرنا", False, present_a("ډر"), "ډريېک", "ډرک", imp=("ډر", "ډرئ")),
    "arrive": V("رسيېک", "arrive, reach", "پہنچنا", False, present_a("رس"), "رسيېک", "رسک", imp=("رس", "رسئ")),
    "know": V("پَزنيېک", "know, recognise", "پہچاننا", True, present_i("پَزن"), "پَزنيېک", "پَزنک"),
    "understand": V("پویٛ اؤسک", "understand", "سمجھنا", False, tuple("پویٛ " + x for x in present_a("اوَس")), None, None,
                    note="پویٛ 'knowing' + اوَس-; for the past use پویٛ ݭیوک."),
    "roam": V("شريېک", "walk about, roam", "گھومنا", False, present_a("شر"), "شريېک", "شرک", imp=("شر", "شرئ")),
    "can": V("اېنچيېک", "can, be able", "کر سکنا", True, ("اېنچِم", "اېنچی", "اېنچی", "اېنچيېن", "اېنڅئ", "اېنچِن"), "اېنچيېک", "اېنڅک",
             note="Follows the infinitive: از بُو څېک اېنچِم 'I can go'."),
    "have": V("درنَّک", "have", "رکھنا (ہونا)", True, ("دَرِم", "دېری", "دَری", "دريېن", "دَرَئ", "دَرِن"), "درنک", "درونک",
              note="The present takes يې, not بُو: از يې نام دَرِم 'I have a name'."),
    "want": V("زېک", "want, ask for", "چاہنا، مانگنا", True, ("زېم", None, "زَيی", None, None, "زېن"), "زېک", None),
    "write": V("پِشتک", "write", "لکھنا", True, N6, "پِشتک", None),
    "read": V("یشتک", "read", "پڑھنا", True, N6, "یشتک", None),
    "buy": V("ڒيېک", "buy", "خریدنا", True, N6, "ڒيېک", None),
}
# "do" compounds: noun + دوک; the verb agrees with the noun
for key, noun, gender, en, ur in (
    ("work", "کر", "m", "work", "کام کرنا"), ("ask", "پِشتِنه", "f", "ask", "پوچھنا"),
    ("think", "سوچ", "m", "think", "سوچنا"), ("call", "ژغ", "f", "call out", "آواز دینا"),
    ("consult", "مشورۀ", "f", "consult", "مشورہ کرنا"),
):
    do = VERBS["do"]
    past = do[gender]
    VERBS[key] = V(f"{noun} دوک", en, ur, True, [f"{noun} {x}" for x in do["present"]], f"{noun} {past}", f"{noun} {past}",
                   f"{noun} {past}", tuple(f"{noun} {x}" for x in do["imp"]), f"Noun {noun} + 'do'.")
    VERBS[key]["compound"] = True


def regular(inf, en="", ur="", fem=None, a_class=False):
    """Conjugate a Category-B infinitive in -ېک / -يېک by the Primer's two model paradigms."""
    k = fold(inf)
    if k.endswith("یېک") or k.endswith("ئېک"):
        stem = inf[: -3]
        present, tr = (present_a if a_class else present_i)(stem), False
        f = fem or stem + "َک"
        imp = (stem, stem + "ئ")
    elif k.endswith("ېک"):
        stem = inf[: -2]
        present, tr = present_t(stem), True
        f = fem or stem + "َوَک"
        imp = (stem + "ېون", stem + "َوئ")
    else:
        return None
    if len(fold(stem)) < 2:
        return None
    v = V(inf, en, ur, tr, present, inf, f, imp=imp)
    v["class"] = "regular"
    return v


def past(verb, person, gender="m"):
    """Past of an intransitive verb: the stem shows gender/number, the ending shows person."""
    m, f, pl = verb["m"], verb["f"], verb["pl"]
    stem = f if gender == "f" else m
    if person == "3pl":
        return pl
    if person == "1pl":
        return f and f + " يېن"
    if person == "2pl":
        return f and f + "ئ"
    return stem and stem + {"1sg": "م", "2sg": "ې", "3sg": ""}[person]


def table(verb):
    """All forms of a verb for display: list of (label, {person: text})."""
    be = VERBS_BE
    if verb is be:
        return [("Present", dict(zip(PERSONS, COPULA["present"]))),
                ("Future", {p: "سُو " + x for p, x in zip(PERSONS, COPULA["subjunctive"])}),
                ("Past (m.)", dict(zip(PERSONS, COPULA["past_m"]))), ("Past (f.)", dict(zip(PERSONS, COPULA["past_f"])))]
    tam = "يې " if verb is VERBS["have"] else "بُو "
    pres = dict(zip(PERSONS, verb["present"]))
    out = []
    if any(pres.values()):
        out.append(("Present", {p: x and tam + x for p, x in pres.items()}))
        if verb is not VERBS["have"]:
            out.append(("Future", {p: x and "سُو " + x for p, x in pres.items()}))
    if verb["tr"]:
        for label, g in (("Past · masculine object", "m"), ("Past · feminine object", "f"), ("Past · plural object", "pl")):
            if verb.get("compound") and g != "m":
                continue
            if verb[g]:
                out.append((label if not verb.get("compound") else "Past", {p: f"{AGENT[p]} … {verb[g]}" for p in PERSONS}))
    elif verb["m"]:
        out.append(("Past · masculine", {p: past(verb, p, "m") for p in PERSONS}))
        out.append(("Past · feminine", {p: past(verb, p, "f") for p in PERSONS}))
    if any(verb["imp"]):
        out.append(("Command", {"2sg": verb["imp"][0], "2pl": verb["imp"][1]}))
    return out


VERBS_BE = {"inf": "بیوک", "en": "be", "ur": "ہونا", "tr": False, "note": "The present needs no بُو.", "class": "listed"}

_IRREGULAR_PLURAL = {"ځرکۀ": "ځېلی", "زاله": "زېلی", "مرزا": "مرزوی", "دېوال": "دېولی", "پئسۀ": "پئݭي"}
_IRREGULAR_PLURAL = {fold(k): v for k, v in _IRREGULAR_PLURAL.items()}


def plural(noun):
    """Regular plural (Primer 2 pp. 24-35). Dictionary plurals take priority over this."""
    k = fold(noun)
    if k in _IRREGULAR_PLURAL:
        return _IRREGULAR_PLURAL[k]
    base = noun.rstrip("\u065B\u064E\u064F\u0650")
    if k.endswith("که"):
        return base[:-2] + "چی"
    if k.endswith("ک"):
        return base[:-1] + "چی"
    if k.endswith("سۀ") or k.endswith("سه"):
        return base[:-2] + "ݭي"
    if k.endswith("س"):
        return base[:-1] + "ݭی"
    if k[-1] in "ګغ":
        return base[:-1] + "جی"
    if k.endswith("ۀ"):
        return base[:-1] + "ي"
    if k.endswith("ای"):
        return base[:-2] + "ئ"
    if k[-1] in "اه":
        return base[:-1] + "ئ"
    if k[-1] in "یېئ":
        return base.replace("َئ", "ئ")
    return base + "ی"


class CannotBuild(ValueError):
    """The rules or sources do not settle this sentence."""


def _join(words):
    return " ".join(w for w in words if w)


def noun_phrase(np, plural_of=plural):
    """{'word','pl','poss','of','adj','det'} → text. det: 'a' | 'the' | 'this' | None"""
    head = plural_of(np["word"]) if np.get("pl") else np["word"]
    det = {"a": "سۀ", "the": "ا", "this": "او", "that": "افۀ"}.get(np.get("det") or "", "")
    if np.get("gender") == "f":
        det = {"او": "آ", "افۀ": "افا"}.get(det, det)
    owner = POSSESSIVE.get(np.get("poss") or "") or (f"ته {np['of']} ا" if np.get("of") else "")
    if owner:
        det = ""
    return _join([owner, det, np.get("adj"), head])


RELATION = {"in": "نر", "at": "نر", "to": "کی", "from": "لاسته", "on": "زر", "with": "ګیرډ"}


def build(frame, plural_of=plural):
    """
    Build one clause. Every ordering rule here is attested:
      subject – clitics (agent, dative, بُو/سُو) – time – place – object – نَک – verb.

    frame: subject {'person': '1sg', 'gender': 'm'} or a noun phrase; verb (key of VERBS or 'be');
           tense present|future|past|past_continuous|past_perfect|imperative|prohibitive;
           object (noun phrase), predicate (text, with 'be'), predicate_kind 'noun'|'adj',
           recipient (person), place {'word','rel'}, time (word), negative, question.
    """
    subj, tense = frame.get("subject") or {}, frame["tense"]
    is_np = bool(subj.get("word"))
    person = ("3pl" if subj.get("pl") else "3sg") if is_np else subj.get("person")
    if person not in PERSONS:
        raise CannotBuild("subject person missing")
    gender = subj.get("gender")
    neg = "نَک" if frame.get("negative") else ""
    stext = noun_phrase(subj, plural_of) if is_np else PRONOUNS[person]
    if not is_np and person == "3sg" and gender == "f":
        stext = "آ"
    pl = frame.get("place") or {}
    place = ""
    if pl.get("word"):
        if pl.get("rel") not in RELATION:
            raise CannotBuild("place relation")
        place = _join([noun_phrase(pl, plural_of), RELATION[pl["rel"]]])
    time, who = frame.get("time") or "", frame.get("question") or ""
    i = PERSONS.index(person)

    if frame["verb"] == "be":
        if tense == "present":
            cop, tam = COPULA["present"][i], ""
        elif tense == "future":
            cop, tam = COPULA["subjunctive"][i], "سُو"
        elif tense == "past":
            if person in ("1sg", "2sg", "3sg") and not gender:
                raise CannotBuild("past 'be' needs the subject's gender")
            cop, tam = COPULA["past_f" if gender == "f" else "past_m"][i], ""
        else:
            raise CannotBuild("tense of 'be'")
        pred = frame.get("predicate") or ""
        focus = "يې" if pred and frame.get("predicate_kind") == "noun" else ""
        return _join([stext, focus, tam, time, place, who, pred, neg, cop]) + ("؟" if who else "")

    verb = VERBS.get(frame["verb"])
    if not verb:
        raise CannotBuild("unknown verb")
    obj = frame.get("object") or None
    otext = noun_phrase(obj, plural_of) if obj and obj.get("word") else ""
    rec = frame.get("recipient")
    dat, rtext = (DATIVE[rec], OBLIQUE[rec] + " کی") if rec in PERSONS else ("", "")

    def clause(host_free, clitics, tail):
        """Put clitics after the first constituent."""
        parts = [p for p in host_free if p]
        if not parts:
            parts, tail = [tail[0]], tail[1:]
        return _join([parts[0], *clitics, *parts[1:], *tail])

    if tense in ("imperative", "prohibitive"):
        if person not in ("2sg", "2pl") or not verb["imp"][0 if person == "2sg" else 1]:
            raise CannotBuild("no attested command form")
        form = verb["imp"][0 if person == "2sg" else 1]
        no = "مک" if tense == "prohibitive" else ""
        if verb.get("compound") and no:
            noun, form = form.rsplit(" ", 1)
            otext = _join([otext, noun])
        first = [p for p in (time, otext, rtext, place) if p]
        return _join([first[0], dat, *first[1:], no, form] if first else [no, form, dat]) + "!"

    if tense in ("present", "future"):
        form = verb["present"][i]
        if not form:
            raise CannotBuild("this present form is not attested")
        if verb is VERBS["have"]:
            if tense != "present":
                raise CannotBuild("future of 'have'")
            return _join([stext, "يې", time, place, otext, neg, form])
        tam = "بُو" if tense == "present" else "سُو"
        if verb.get("compound") or frame["verb"] == "understand":
            noun, form = form.rsplit(" ", 1)
            otext = _join([otext, noun])
        return clause([stext], [dat, tam], [time, rtext, place, who, otext, neg, form]) + ("؟" if who else "")

    if tense == "past_continuous":
        inf = verb["inf"]
        return clause([stext], ["بُو"], [time, place, otext, neg, inf])

    if tense not in ("past", "past_perfect"):
        raise CannotBuild("tense")
    if verb["tr"]:
        if verb.get("compound"):
            g = "m"
            noun, form = verb["m"].rsplit(" ", 1)
            otext = _join([otext, noun])
            agree = "بُک" if form == "داک" else "بیوک"
        elif frame["verb"] == "say":
            form, agree = "غوېکِن", ""
        else:
            if not otext:
                raise CannotBuild("a past transitive verb needs its object, because it agrees with it")
            g = "pl" if obj.get("pl") else obj.get("gender")
            if g not in ("m", "f", "pl"):
                raise CannotBuild(f"gender of the object {obj['word']} is not settled")
            form, agree = verb[g], {"m": "بیوک", "f": "بُک", "pl": "بُکِن"}[g]
        if not form:
            raise CannotBuild("this past form is not attested")
        perf = agree if tense == "past_perfect" else ""
        # a full noun names the agent by itself; a pronoun agent is the clitic
        agent = "" if is_np else AGENT[person]
        lead = [stext] if is_np else []
        body = [p for p in (time, rtext, place, who, otext, neg) if p]
        return clause(lead + body[:1] if not lead else lead, [agent, dat], (body[1:] if not lead else body) + [form, perf]) + ("؟" if who else "")
    if person in ("1sg", "2sg", "3sg") and not gender:
        raise CannotBuild("an intransitive past needs the subject's gender")
    if tense == "past_perfect":
        stem = verb["f"] if gender == "f" or person.endswith("pl") else verb["m"]
        form = stem and _join([stem, COPULA["past_f" if gender == "f" else "past_m"][i]])
    else:
        form = past(verb, person, gender or "m")
    if not form:
        raise CannotBuild("this past form is not attested")
    toward = {"go": "ال", "come": dat or ""}.get(frame["verb"], "")
    return clause([stext], [toward], [time, place, who, otext, neg, form]) + ("؟" if who else "")
