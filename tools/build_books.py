"""
List the original books for the library: data/books.json and frontend/covers/*.webp.

The books are shown page by page from the files themselves, because the text inside these PDFs is
damaged (letters split and out of order). Run again after adding a file:
    pip install pypdfium2 pillow
    python tools/build_books.py
"""
import json
import os

import pypdfium2
from PIL import Image, ImageChops

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B, D = "Ormuri Novel and Books/", "Ormuri-Dictionary/"
# section: (file, title in English, Urdu, Pashto, printed number of its first page or None)
BOOKS = [
    {"id": "prechaak-novel", "title": "پرېچاک", "subtitle": ["Prechaak, a novel in Ormuri", "پرېچاک، ارمڑی ناول", "پرېچاک، ارمړی ناول"], "author": "Rozi Khan Burki (روزی خان برکي)",
     "parts": [(B + "Prechak Ormuri Novel/Novelty2.pdf", "", "", "", 1)]},
    {"id": "first-book", "title": "ماخ اخوئ زبان ته ګور غاړه زر ژيېن؟", "subtitle": ["The first Ormuri book (1999)", "ارمڑی کی پہلی کتاب (1999)", "د ارمړي لومړی کتاب (1999)"], "author": "Rozi Khan Burki (روزی خان برکي)",
     "parts": [(B + "Ormuri First Ever Book (1999) by Rozi Khan Burki.pdf", "", "", "", 1)]},
    {"id": "poetry-collection", "title": "Ormuri Poetry Collection", "subtitle": ["Poems in Ormuri", "ارمڑی شاعری کا مجموعہ", "د ارمړي شعرونو ټولګه"], "author": "Rozi Khan Burki (روزی خان برکي)",
     "parts": [(B + "Ormuri Poetry Collection by Rozi Khan Burki.pdf", "", "", "", 1)]},
    {"id": "proverbs-book", "title": "وَرمَړو متلي", "subtitle": ["Ormuri proverbs, explained in Ormuri", "ارمڑی ضرب الامثال", "ارمړي متلونه"], "author": "Farhana Burki (فرحانه برکي)",
     "parts": [(B + "Ormuri Proverbs by Farah Burki.pdf", "", "", "", 1)]},
    {"id": "dictionary-book", "title": "ارمڑی ڈکشنری", "subtitle": ["Ormuri Dictionary: Ormuri to Urdu and English", "ارمڑی سے اردو اور انگریزی", "له ارمړي اردو او انګلیسي ته"], "author": "Rozi Khan Burki (روزی خان برکي)",
     "parts": [
         (D + "0=BookCover.jpg", "Cover", "سرورق", "پوښ", None),
         (D + "1- Art-1 (back page blank).jpg", "Inside cover", "اندرونی سرورق", "دننه پوښ", None),
         (D + "2 copyright (One Page)2.pdf", "Copyright", "حقوقِ اشاعت", "د چاپ حقونه", None),
         (D + "3 Ormuri Dictionary (One Page).pdf", "Title page", "عنوان", "سرلیک", None),
         (D + "4 Table of contents.pdf", "Contents", "فہرست", "لړلیک", None),
         (D + "5  Bismillah (One Page).pdf", "Bismillah", "بسم اللہ", "بسم الله", None),
         (D + "6  Ormuri-IPA Transcription (One Page).pdf", "Letters and sounds", "حروف اور آوازیں", "توري او غږونه", None),
         (D + "7 Dedication2.pdf", "Dedication", "انتساب", "ډالۍ", None),
         (D + "8-9 (1) Urdu Introduct 7-34 (2) Abbreviation 35-38.pdf", "Introduction and abbreviations", "تعارف اور مخففات", "سریزه او لنډیزونه", 8),
         (D + "10 DictionaryWithPict-Exclusive Care (Reasonable).pdf", "Dictionary", "لغت", "قاموس", 43),
         (D + "11-12 Ormuri Infinitives and About the Language 11th April  2022.pdf", "Verbs and about the language", "مصادر اور زبان کے بارے میں", "مصدرونه او د ژبې په اړه", 378),
         (D + "Art-2 (Last Page).jpg", "Back page", "آخری صفحہ", "وروستۍ پاڼه", None)]},
    {"id": "ormuri-language", "ltr": True, "title": "Ormuri Language (Takkar)", "subtitle": ["An article in English on the language and its study", "زبان اور اس کی تحقیق پر انگریزی مضمون", "د ژبې او د هغې د څېړنې په اړه انګلیسي مقاله"], "author": "Rozi Khan Burki (روزی خان برکي)",
     "parts": [(B + "Ormuri Language (Takkar).pdf", "", "", "", 1)]},
]


def main():
    os.makedirs(os.path.join(BASE, "frontend", "covers"), exist_ok=True)
    out = []
    for b in BOOKS:
        parts = []
        for i, (file, en, ur, ps, first) in enumerate(b["parts"]):
            path = os.path.join(BASE, file)
            pdf = pypdfium2.PdfDocument(path) if file.endswith(".pdf") else None
            parts.append({"file": file, "title": [en, ur, ps], "first": first, "pages": len(pdf) if pdf else 1, "type": "pdf" if pdf else "image"})
            if i == 0:
                img = pdf[0].render(scale=1.5).to_pil().convert("RGB") if pdf else Image.open(path).convert("RGB")
                if img.width > img.height:  # a cover spread: the Urdu front is its left half
                    img = img.crop((0, 0, int(img.width * 0.46), img.height))
                edge = ImageChops.difference(img, Image.new("RGB", img.size, "white")).point(lambda v: 255 if v > 24 else 0).getbbox()
                if edge and b["id"] in ("prechaak-novel", "first-book", "proverbs-book"):  # covers scanned onto a white page
                    img = img.crop(edge)
                img.thumbnail((360, 480))
                img.save(os.path.join(BASE, "frontend", "covers", b["id"] + ".webp"), quality=78)
        out.append({**b, "parts": parts, "pages": sum(p["pages"] for p in parts)})
        print(b["id"], out[-1]["pages"], "pages")
    with open(os.path.join(BASE, "data", "books.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
