"""
Rebuild the structured Ormuri dictionary from the Word manuscript.

The .docx keeps invisible direction marks (U+200E / U+200F) between the fields of an
entry, so headword, IPA, part of speech, Urdu, English and every example sentence can
be separated exactly. The older lexicon.json flattened all of that into one string.

Usage:  python tools/build_dictionary.py      (needs python-docx)
Output: data/dictionary.json
"""
import glob
import json
import os
import re
from collections import Counter

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "data", "dictionary.json")

MARKS = re.compile(r"[\u200e\u200f\u202a-\u202e\u2066-\u2069]+")
ARABIC = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
LATIN = re.compile(r"[A-Za-z]")
POS_START = re.compile(
    r"^(?:n|adj|adv|v|vi|vt|vn|vct|prn|pron|aux|cnj|conj|inf|imp|prs|pp|part\w*|ptn|post\w*|prep\w*|"
    r"inter\w*|intj|voc|copula|clitic|num|idiom|proverb|prb|enclit\w*|agent\w*|aorist|contract\w*|"
    r"dem\w*|np|incl|suffix|prefix|aa|dv|a)\b[^\u0600-\u06FF]{0,70}$",
    re.I,
)


def squash(s):
    return re.sub(r"\s+", " ", s).strip()


def script(s):
    if ARABIC.search(s):
        return "R"
    return "L" if LATIN.search(s) else "-"


def segments(paragraph):
    """Split a paragraph into (text, script) runs using its direction marks."""
    out = []
    for raw in MARKS.split(paragraph):
        # an Ormuri example sometimes shares a run with the text before it
        for piece in re.split(r"(\[[^\[\]]*\])", raw):
            t = squash(piece)
            if t and re.search(r"\w", t):
                out.append((t, "B" if t.startswith("[") else script(t), "\n" in piece))
    return out


def parse(paragraph):
    segs = segments(paragraph)
    entries, i, cur = [], 0, None
    n = len(segs)
    while i < n:
        text, kind, _ = segs[i]
        nxt = segs[i + 1] if i + 1 < n else None
        if kind == "R" and nxt and nxt[1] == "B":
            ipa = nxt[0].strip("[] ")
            after = segs[i + 2] if i + 2 < n else None
            is_head = cur is None or (after and after[1] == "L" and POS_START.match(after[0]) and len(text) < 45)
            j = i + 2
            if is_head:
                pos = ""
                if after and after[1] == "L" and (POS_START.match(after[0]) or cur is None and len(after[0]) < 25):
                    pos, j = after[0], i + 3
                cur = {"hw": text, "ipa": ipa, "pos": pos, "ur": "", "en": "", "ex": []}
                entries.append(cur)
                target = cur
            else:
                target = {"or": text, "ipa": ipa, "ur": "", "en": ""}
                cur["ex"].append(target)
            while j < n and segs[j][1] != "B" and not (j + 1 < n and segs[j + 1][1] == "B"):
                t, k, _ = segs[j]
                key = "ur" if k == "R" else "en"
                if k != "-":
                    target[key] = squash(target[key] + " " + t)
                j += 1
            i = j
        else:
            if cur is not None and kind in "RL":
                target = cur["ex"][-1] if cur["ex"] else cur
                key = "ur" if kind == "R" else "en"
                target[key] = squash(target[key] + " " + text)
            i += 1
    return entries


def main():
    import docx

    path = glob.glob(os.path.join(BASE, "Ormuri Data", "WORD", "Dictionary*.docx"))[0]
    entries, skipped = [], []
    for p in docx.Document(path).paragraphs:
        t = p.text
        if not t.strip():
            continue
        got = parse(t)
        if got:
            entries.extend(got)
        elif len(t.strip()) > 8:
            skipped.append(t.strip()[:120])
    seen, out = set(), []
    for e in entries:
        key = (e["hw"], e["ipa"], e["pos"], e["en"])
        if key not in seen:
            seen.add(key)
            out.append(e)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(e, ensure_ascii=False) for e in out) + "\n]\n")
    print(f"{len(out)} entries, {sum(len(e['ex']) for e in out)} examples, {len(skipped)} unparsed paragraphs")
    print("POS:", Counter(e["pos"] for e in out).most_common(70))
    return skipped


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for s in main()[:25]:
        print("SKIP", repr(s))
