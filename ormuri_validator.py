"""
ormuri_validator.py
Deterministic corpus/lexicon validator and targeted syntax/morphology checker
for Kaniguram Ormuri (Bargista / اُرموړی) generated responses.
"""

import os
import re
import json
from typing import Dict, List, Set, Any, Tuple

DIACRITICS_RX = re.compile(r"[\u064B-\u065F\u0670\u0610-\u061A]")
PUNCT_RX = re.compile(r"[۔،؛؟!?.,:\"'()«»\[\]{}—–\-]+")
ARB_WORD_RX = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]+")
CLAUSE_SPLIT_RX = re.compile(r"[۔،!؟?\n]+")

CLITIC_SUFFIXES: Tuple[str, ...] = ("م", "ت", "ن", "ه", "ې", "ی", "ل", "ر", "وه")

VERB_POS_TOKENS: Set[str] = {"v", "vi", "vt", "aux", "prs", "imp", "aorist", "verb", "part"}


def norm(tok: str) -> str:
    """Normalize a single token by stripping diacritics/punctuation and unifying variants."""
    if not tok:
        return ""
    s = DIACRITICS_RX.sub("", tok)
    s = PUNCT_RX.sub("", s)
    return s.replace("ي", "ی").replace("ك", "ک").replace("ہ", "ه").strip()


def norm_text(text: str) -> str:
    """Normalize full text while preserving spaces and clause boundaries."""
    if not text:
        return ""
    s = DIACRITICS_RX.sub("", text)
    return s.replace("ي", "ی").replace("ك", "ک").replace("ہ", "ه")


def _is_verb_pos(pos: str) -> bool:
    p = (pos or "").lower().strip()
    if not p:
        return False
    if "verb" in p:
        return True
    tokens = set(re.findall(r"[a-z]+", p))
    return bool(tokens & VERB_POS_TOKENS)


_FUNC_WORDS_NORM: Set[str] = {
    norm(w) for w in (
        "ا", "او", "آ", "که", "ته", "نر", "زر", "کی",
        "بُو", "سُو", "يې", "ال", "وه", "وې", "دی", "هۀ",
    )
}

_COPULA_AUX_NORM: Set[str] = {
    norm(w) for w in (
        "هۀ", "هوم", "هې", "یېن", "یِن", "ین", "ان", "هئ",
        "بک", "بیوک", "بکن", "سۀ", "سېن", "سم", "سن", "بۀ", "بېن", "نک",
        "زا", "څوا", "څا", "ګل", "ګلا", "ګلېن", "نوی", "پوی",
        "خوری", "تری", "کوی", "کېم", "کېوی", "کیېن", "کوئ", "کون",
        "ڒوی", "ڒوم", "څوم", "څېن", "زوم", "زېن",
    )
}

_BANNED_PATTERNS: Tuple[Tuple[str, str], ...] = tuple(
    (
        label,
        r"(?<!\S)" + r"\s+".join(re.escape(norm(part)) for part in pat.split()) + r"(?!\S)",
    )
    for label, pat in (
        ("زوا", "زوا"),
        ("دوکِن", "دوکِن"),
        ("څېک مېن", "څېک مېن"),
        ("لاندې (use ځېمه/ځېم)", "لاندې"),
        ("از کی (use کُومُن کی / اِر دی)", "از کی"),
        ("تُو کی (use کُوتُو کی / دل)", "تُو کی"),
        ("هېن (1PL copula is يېن)", "هېن"),
        ("کېن (1PL do is کيېن)", "کېن"),
        ("غوېم (1SG say is غؤسم)", "غوېم"),
        ("یم (Pashto; use هوم)", "یم"),
        ("کلی (Pashto; use شور/ځاک)", "کلی"),
    )
)
_FAKE_TSAN_RX = re.compile(r"(?<!\S)" + norm("بُو") + r"\s+\S+" + norm("څن") + r"\s+" + norm("هۀ") + r"(?!\S)")
_TE_NAR_NARA_RX = re.compile(r"(?<!\S)" + norm("ته") + r"\s+" + norm("نر") + r"\s+" + norm("نره") + r"(?!\S)")
_YE_INDEF_RX = re.compile(
    r"(?<!\S)(?:" + "|".join(norm(w) for w in ("نره", "نر", "زر", "ګیرَډ", "کی", "لاسته"))
    + r")\s+" + norm("يې") + r"\s+\S"
)


class OrmuriValidator:
    """Deterministic lexicon/corpus attestation validator & Kaniguram syntax checker."""

    def __init__(self, lexicon_data: List[Dict[str, Any]], corpus_paths: List[str]):
        self.lex_by_norm: Dict[str, List[Dict[str, Any]]] = {}
        self.attested: Set[str] = set()
        seen_per_key: Dict[str, Set[Tuple[str, str, str]]] = {}

        def _add_index(key_norm: str, entry: Dict[str, Any]) -> None:
            if not key_norm:
                return
            uid = (
                entry.get("headword", "").strip(),
                entry.get("pos", "").strip(),
                entry.get("ipa", "").strip(),
            )
            bucket_seen = seen_per_key.setdefault(key_norm, set())
            if uid not in bucket_seen:
                bucket_seen.add(uid)
                self.lex_by_norm.setdefault(key_norm, []).append(entry)

        # First pass: index full normalized headwords and harvest lexicon tokens
        for entry in lexicon_data:
            hw = entry.get("headword", entry.get("word", "")).strip()
            meaning = entry.get("meaning", "")
            if hw:
                _add_index(norm(hw), entry)
            for m in ARB_WORD_RX.finditer(f"{hw} {meaning}"):
                tn = norm(m.group(0))
                if tn:
                    self.attested.add(tn)

        # Second pass: index individual parts of multi-word headwords after exact headwords
        for entry in lexicon_data:
            hw = entry.get("headword", entry.get("word", "")).strip()
            parts = hw.split()
            if len(parts) > 1:
                for part in parts:
                    pn = norm(part)
                    if pn:
                        _add_index(pn, entry)

        # Harvest attested corpus tokens from existing reference files
        for path in corpus_paths:
            if path and os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    text = f.read()
                for m in ARB_WORD_RX.finditer(text):
                    tn = norm(m.group(0))
                    if tn:
                        self.attested.add(tn)

    def is_attested(self, tok: str) -> bool:
        """Return True if token or single-clitic-stripped stem appears in attested corpus/lexicon."""
        nt = norm(tok)
        if not nt or not ARB_WORD_RX.fullmatch(nt):
            return True
        if nt in self.attested:
            return True
        if len(nt) >= 3:
            for suf in CLITIC_SUFFIXES:
                if nt.endswith(suf) and (len(nt) - len(suf)) >= 2:
                    if nt[:-len(suf)] in self.attested:
                        return True
        return False

    def english_gloss(self, entry: Dict[str, Any]) -> str:
        """Extract concise English gloss (up to 70 chars) before '[' from a lexicon entry."""
        meaning = entry.get("meaning", "")
        head = meaning.split("[", 1)[0]
        m = re.search(r"[A-Za-z].*", head)
        if not m:
            gloss = re.sub(r"\s+", " ", head).strip()
            return gloss[:70]
        gloss = re.sub(r"\s+", " ", m.group(0)).strip()
        return gloss[:70]

    def _lookup_entries(self, tok: str) -> List[Dict[str, Any]]:
        nt = norm(tok)
        if not nt:
            return []
        hits = self.lex_by_norm.get(nt)
        if hits:
            return hits
        if len(nt) >= 3:
            for suf in CLITIC_SUFFIXES:
                if nt.endswith(suf) and (len(nt) - len(suf)) >= 2:
                    stem_hits = self.lex_by_norm.get(nt[:-len(suf)])
                    if stem_hits:
                        return stem_hits
        return []

    def closest(self, tok: str, k: int = 6) -> List[str]:
        """Find closest lexicon headwords sharing the first 3 or 2 chars, including phonetic cousins."""
        nt = norm(tok)
        if len(nt) < 2:
            return []
        cousins = str.maketrans({"ݫ": "ز", "ݭ": "ش", "څ": "ځ", "ځ": "څ", "ګ": "ک"})
        nt_cousin = nt.translate(cousins)

        matches: List[Tuple[int, int, int, int, str, str]] = []
        seen: Set[Tuple[str, str]] = set()
        checks: List[Tuple[int, str]] = []
        if len(nt) >= 3:
            checks.append((0, nt[:3]))
            if nt_cousin[:3] != nt[:3]:
                checks.append((1, nt_cousin[:3]))
        checks.append((2, nt[:2]))
        if nt_cousin[:2] != nt[:2]:
            checks.append((3, nt_cousin[:2]))

        for pref_rank, prefix in checks:
            for hw_norm, entries in self.lex_by_norm.items():
                if hw_norm.startswith(prefix):
                    for e in entries:
                        hw = e.get("headword", "").strip()
                        pos = e.get("pos", "").strip()
                        uid = (hw, pos)
                        if uid not in seen:
                            seen.add(uid)
                            gloss = self.english_gloss(e)
                            is_compound = 1 if " " in hw else 0
                            is_non_verb = 0 if _is_verb_pos(pos) else 1
                            len_bucket = 0 if pref_rank < 2 else 1
                            matches.append((len_bucket, is_non_verb, is_compound, pref_rank, len(hw_norm), hw_norm, f"{hw} ({pos}): {gloss}"))

        matches.sort(key=lambda x: (x[0], x[1], x[2], x[3], x[4], x[5]))
        return [item[6] for item in matches[:k]]

    def gloss_table(self, ormuri_text: str) -> str:
        """Build a deduplicated token-by-token lexicon lookup table for reviewer verification."""
        lines: List[str] = []
        seen_norm: Set[str] = set()
        for m in ARB_WORD_RX.finditer(norm_text(ormuri_text)):
            raw_tok = m.group(0)
            nt = norm(raw_tok)
            if len(nt) <= 1 or nt in _FUNC_WORDS_NORM or nt in seen_norm:
                continue
            seen_norm.add(nt)
            entries = self._lookup_entries(raw_tok)
            if entries:
                for e in entries[:2]:
                    hw = e.get("headword", "").strip()
                    pos = e.get("pos", "").strip()
                    gloss = self.english_gloss(e)
                    lines.append(f"- {raw_tok} → {hw} ({pos}): {gloss}")
            elif self.is_attested(raw_tok):
                lines.append(f"- {raw_tok} → (no lexicon headword; attested in corpus)")
            else:
                lines.append(f"- {raw_tok} → (UNATTESTED)")
        return "\n".join(lines)

    def check(self, ormuri_text: str, translation_text: str = "") -> Dict[str, Any]:
        """Run deterministic attestation checks, Kaniguram syntax/POS flags, and optional semantic stretch checks."""
        unattested: List[Dict[str, Any]] = []
        seen_unatt: Set[str] = set()

        for m in ARB_WORD_RX.finditer(ormuri_text or ""):
            tok = m.group(0)
            nt = norm(tok)
            if not nt or nt in seen_unatt:
                continue
            if not self.is_attested(tok):
                seen_unatt.add(nt)
                unattested.append({
                    "token": tok,
                    "candidates": self.closest(tok),
                })

        flags: List[str] = []
        seen_flags: Set[str] = set()

        def _add_flag(msg: str) -> None:
            if msg not in seen_flags:
                seen_flags.add(msg)
                flags.append(msg)

        nt_full = norm_text(ormuri_text or "")

        # 1. Banned Pashto/Urdu/invented forms
        for label, rx_str in _BANNED_PATTERNS:
            if re.search(rx_str, nt_full):
                _add_flag(f"Banned non-Kaniguram or invented form: '{label}'")
        if _FAKE_TSAN_RX.search(nt_full):
            _add_flag("Fake periphrastic verb construction 'بُو <VN-څن> هۀ'")

        # 2. Redundant ته before نر نره
        if _TE_NAR_NARA_RX.search(nt_full):
            _add_flag("Use bare 'نر نره' for 'inside the house', not 'ته نر نره'")

        # 3. Focus particle يې misused after locative/postposition as indefinite "a"
        if _YE_INDEF_RX.search(nt_full):
            _add_flag("Possible misuse of focus particle 'يې' as indefinite 'a' — indefinite is 'سۀ'")

        # 4. Non-verb (N/Adj/Adv/etc.) at end of a بُو clause
        bu_norm = norm("بُو")
        for clause in CLAUSE_SPLIT_RX.split(ormuri_text or ""):
            c_tokens = ARB_WORD_RX.findall(clause)
            if not c_tokens:
                continue
            c_norms = [norm(t) for t in c_tokens]
            if bu_norm not in c_norms:
                continue
            last_tok = c_tokens[-1]
            ln = c_norms[-1]
            if ln in _COPULA_AUX_NORM:
                continue
            entries = self.lex_by_norm.get(ln)
            if entries and not any(_is_verb_pos(e.get("pos", "")) for e in entries):
                poses = ", ".join(sorted({(e.get("pos") or "?").strip() for e in entries}))
                _add_flag(f"Clause-final '{last_tok}' is a non-verb (POS: {poses}), not a finite verb")

        # 5. Deterministic semantic stretch & directional checks when translation_text is supplied
        if translation_text:
            trans_l = translation_text.lower()
            orm_tokens = set(ARB_WORD_RX.findall(norm_text(ormuri_text or "")))
            if norm("ګُرکَئ") in orm_tokens and re.search(r"\b(cat|kitten)\b", trans_l) and not re.search(r"\b(goat|kid)\b", trans_l):
                _add_flag("Semantic mismatch: 'ګُرکَئ' means goat kid only, not cat/kitten (use 'پُس' / 'زری پُس')")
            if norm("مَټ") in orm_tokens and re.search(r"\bbowl\b", trans_l) and not re.search(r"\bpitcher\b", trans_l):
                _add_flag("Semantic mismatch: 'مَټ' means water pitcher, not bowl (cup='پیالۀ', large bowl='تهال')")
            if norm("نانو") in orm_tokens and re.search(r"\bvillage\b", trans_l) and not re.search(r"\b(nano|kaniguram|kanigram)\b", trans_l):
                _add_flag("Semantic mismatch: 'نانو' is a proper village name, not generic 'village' (use 'شور'/'ځاک')")
            if re.search(r"(?<!\S)" + norm("نر") + r"\s+" + norm("نره") + r"(?!\S)", nt_full):
                if re.search(r"\b(coming|going|went|came)\s+home\b", trans_l) and not re.search(r"\binside\s+(the\s+)?house\b", trans_l):
                    _add_flag("Locative vs directional mismatch: 'نر نره' means 'inside the house'; directional 'to home' is 'نر کی'")

        return {"unattested": unattested, "flags": flags}


if __name__ == "__main__":
    base_dir = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(base_dir, "lexicon.json"), "r", encoding="utf-8") as f:
        lex_data = json.load(f)

    validator = OrmuriValidator(
        lex_data,
        [
            os.path.join(base_dir, "ormuri_knowledge_base.md"),
            os.path.join(base_dir, "ormuri_core_kb.md"),
        ],
    )
    print(f"[VALIDATOR-SELFTEST] Indexed {len(validator.attested)} attested tokens, {len(validator.lex_by_norm)} normalized headwords.")

    # 1. Known bad case: ته نر نره + يې as indefinite
    r1 = validator.check("پُس ال ته نر نره يې ګِلک نوک۔")
    assert any("نر نره" in fl for fl in r1["flags"]), f"Expected Flag 2 on r1, got {r1}"
    assert any("سۀ" in fl for fl in r1["flags"]), f"Expected Flag 3 on r1, got {r1}"

    # 2. Known bad case: ته نر نره + noun خاپوړيې at end of بُو clause
    r2 = validator.check("کِرړئ بُو ته نر نره خاپوړيې۔")
    assert any("نر نره" in fl for fl in r2["flags"]), f"Expected Flag 2 on r2, got {r2}"
    assert any("خاپوړيې" in fl and "non-verb" in fl for fl in r2["flags"]), f"Expected Flag 4 on r2, got {r2}"

    # 3. Known bad case: از کی وُلَّک
    r3 = validator.check("از کی وُلَّک")
    assert any("از کی" in fl for fl in r3["flags"]), f"Expected banned flag on r3, got {r3}"

    # 4. Attested word with punctuation: تری۔
    r4 = validator.check("تری۔")
    assert r4["unattested"] == [] and r4["flags"] == [], f"Unexpected issues on r4: {r4}"

    # 5. All 15 attested sentences must produce zero unattested & zero flags
    attested_samples = [
        "تیوس بئ، ماخ بُو څېن",
        "ګِرديے شیو، ګِرديے ریوز بُو ګَل",
        "انګرېز بُو څوا نک",
        "زئ اِر افه ر بُو زا",
        "خاجان ال غوېکِن",
        "ا کره وه پُورۀ دوک",
        "ته سپچی ا غپؤ",
        "ته پُس ته ذات يې هۀ",
        "نر نره بُو برُشوی",
        "ا سپاهئنی ترمُن ځېمه یِن",
        "مِزدِک نرم",
        "سۀ ګُځ پيشتِنه کی ر زوک بيوکم",
        "سمیر يې سِر سړئ هۀ",
        "ا پُس يې اُن ݭېخه هۀ",
        "پا يي وطن نر په خاپوړيې شرک يېن",
    ]
    for sample in attested_samples:
        res = validator.check(sample)
        assert res["unattested"] == [] and res["flags"] == [], f"False positive on attested '{sample}': {res}"

    # 6. Phonetic-cousin closest() + deterministic semantic stretch checks
    kill_cands = validator.closest("وݫیون")
    assert any("وَزن" in c or "وزنه" in c for c in kill_cands), f"Expected kill imperative candidates, got {kill_cands}"
    sem1 = validator.check("ګُرکَئ پُس بُو شیپی تری", "The kitten is drinking milk")
    assert any("ګُرکَئ" in fl for fl in sem1["flags"]), f"Expected ګُرکَئ semantic flag, got {sem1}"
    sem2 = validator.check("ترمُن مرزا بُو نر نره زا", "My brother is coming home")
    assert any("نر نره" in fl for fl in sem2["flags"]), f"Expected نر نره directional flag, got {sem2}"

    print("[VALIDATOR-SELFTEST] ALL ASSERTIONS PASSED (6 negative/semantic checks + phonetic cousin + 15 attested zero-false-positive checks).")
