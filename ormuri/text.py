"""Text normalisation shared by every part of the engine."""
import re

_MARKS = re.compile(r"[\u064B-\u065F\u0670\u0610-\u061A\u06D6-\u06ED\u0640\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
WORD = re.compile(r"[\u0620-\u065F\u0670-\u06D3\u06D5-\u06EF\u06FA-\u06FF\u0750-\u077F\u08A0-\u08FF]+")
CLAUSE_END = re.compile(r"[۔.،,؛;!؟?\n:\"“”()\[\]]+")
_FOLD = str.maketrans({
    "ي": "ی", "ى": "ی", "ك": "ک", "ہ": "ه", "ھ": "ه", "ە": "ه", "ۂ": "ۀ", "ں": "ن", "ے": "ې", "ݪ": "ل", "گ": "ګ", "ؤ": "و", "أ": "ا",
})


def fold(text):
    """Collapse the spelling variation in the sources (vowel marks, Arabic/Urdu letter shapes)."""
    text = (text or "").replace("\u0647\u0654", "ۀ").replace("\u06cc\u0654", "ئ").replace("\u064a\u0654", "ئ").replace("\u0648\u0654", "ؤ")
    return _MARKS.sub("", text).translate(_FOLD)


def words(text):
    """Ormuri words exactly as written."""
    return WORD.findall(text or "")


def keys(text):
    """Folded words, for look-up and comparison."""
    return [k for k in (fold(w) for w in words(text)) if k]
