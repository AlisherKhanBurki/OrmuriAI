"""
Build the Ormuri-only corpus and the evidence index the grammar engine relies on.

  data/corpus.json    the primary works, for the in-app reader (without the Gospel of Luke,
                      which only counts as evidence)
  data/evidence.json  how often each word occurs in *Ormuri* text (no Urdu/English gloss
                      text), and which gender the past-tense verb shows for each noun

Usage: python tools/build_corpus.py       (run tools/build_dictionary.py first)
"""
import glob
import json
import os
import re
import sys
from collections import Counter, defaultdict

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
from ormuri.text import CLAUSE_END, fold, keys  # noqa: E402

ORMURI_WORKS = ("prechaak", "luke", "stories", "proverbs", "idioms", "poetry", "udhr")
# past forms that show object/subject gender unambiguously
MASC = {fold(w) for w in "دوک ڒیوک خولک تتک ووک نوک بیوک ݭیوک زوک نغوک وریوک ناوک میوک ځوک غوشتک نستک وݫیوک".split()}
FEM = {fold(w) for w in "داک ڒوک خوالک توتک واک بک سک زاک نغک وروک ځک غواشک ناسک ماشک پیوخک وزک".split()}


def load_archive():
    """The archive used to live in frontend/corpus_data.js; afterwards data/corpus.json is the source."""
    out = os.path.join(BASE, "data", "corpus.json")
    if os.path.exists(out):
        return json.load(open(out, encoding="utf-8"))
    raw = open(os.path.join(BASE, "frontend", "corpus_data.js"), encoding="utf-8").read()
    return json.loads(raw[raw.index("{"):raw.rindex("}") + 1])


def load_luke():
    import docx

    path = [p for p in glob.glob(os.path.join(BASE, "Ormuri Data", "WORD", "*.docx")) if "1- 24" in p][0]
    chapters, title, lines = [], None, []
    for p in docx.Document(path).paragraphs:
        t = p.text.strip()
        m = re.match(r"^لُ?وقا\s*(\d+)$", t)
        if m:
            if title and lines:
                chapters.append((title, "\n".join(lines)))
            title, lines = f"Chapter {m.group(1)}", []
        elif t and t != "ORMURI":
            title = title or "Chapter 1"
            lines.append(t)
    chapters.append((title, "\n".join(lines)))
    return {
        "id": "luke", "title": "Gospel of Luke (لُوقا)", "author": "Ormuri translation",
        "badge": f"{len(chapters)} chapters", "genre": "Translated scripture",
        "desc": "The Gospel of Luke in Ormuri, chapter by chapter.",
        "items": [{"id": f"luke-{i}", "title": t, "text": x} for i, (t, x) in enumerate(chapters, 1)],
    }


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    dictionary = json.load(open(os.path.join(BASE, "data", "dictionary.json"), encoding="utf-8"))
    archive = load_archive()
    archive.pop("luke", None)  # not shown in the app; it only counts as word evidence
    json.dump(archive, open(os.path.join(BASE, "data", "corpus.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    archive["luke"] = load_luke()

    texts = [i.get("text", "") for w in ORMURI_WORKS for i in archive[w]["items"]]
    texts += [x["or"] for e in dictionary for x in e["ex"]]
    counts = Counter(k for t in texts for k in keys(t))

    gender = defaultdict(lambda: [0, 0])
    for t in texts:
        for clause in CLAUSE_END.split(t):
            w = keys(clause)
            for i, word in enumerate(w[:-1]):
                seen = {x for x in w[i + 1:i + 2]}
                # "<article> NOUN (one word) VERB" is also reliable
                if i and w[i - 1] in ("ا", "او", "آ", "سۀ"):
                    seen |= set(w[i + 2:i + 3])
                if seen & MASC and not seen & FEM:
                    gender[word][0] += 1
                elif seen & FEM and not seen & MASC:
                    gender[word][1] += 1
    nouns = {fold(e["hw"]) for e in dictionary if re.match(r"(?i)n\b|prn", e["pos"])}
    evidence = {
        "words": dict(sorted(counts.items(), key=lambda x: (-x[1], x[0]))),
        "gender": {k: v for k, v in sorted(gender.items()) if k in nouns},
    }
    json.dump(evidence, open(os.path.join(BASE, "data", "evidence.json"), "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    print(f"{sum(counts.values())} running words, {len(counts)} distinct; gender evidence for {len(evidence['gender'])} nouns")
    print("Luke:", archive["luke"]["badge"], [i["title"] for i in archive["luke"]["items"]][:30])


if __name__ == "__main__":
    main()
