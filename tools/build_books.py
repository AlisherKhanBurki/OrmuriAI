"""
List the original books for the library: data/books.json and frontend/covers/*.webp.

The books are shown page by page from the files themselves, because the text inside these PDFs is
damaged (letters split and out of order). Three scans are first turned into clean copies, see prepare().
Run again after adding a file:
    pip install pypdfium2 pillow
    python tools/build_books.py
"""
import glob
import io
import json
import os

import pypdfium2
from PIL import Image, ImageChops, ImageFilter, ImageOps

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B, D, N, P = "Ormuri Novel and Books/", "Ormuri-Dictionary/", "Ormuri Books/", "Ormuri Books/Prepared/"
RKB = "Rozi Khan Burki (روزی خان برکي)"
# section: (file, title in English, Urdu, Pashto, printed number of its first page or None). With 0 or less, the pages before
# page 1 are front matter, so that the numbers in the reader are the ones printed on the pages.
# shelf: ormuri, learn, history or research. lang: languages the book is written in. year: of this edition.
# start: the page where the part on Ormuri begins. open: the page shown first, if the scan begins with library stamps. cover: page used for the cover (counted from 0), or a part of it (left, right).
BOOKS = [
    {"id": "prechaak-novel", "shelf": "ormuri", "lang": ["oru"], "title": "پرېچاک", "subtitle": ["Prechaak, a novel in Ormuri", "پرېچاک، ارمڑی ناول", "پرېچاک، ارمړی ناول"], "author": RKB,
     "parts": [(B + "Prechak Ormuri Novel/Novelty2.pdf", "", "", "", 1)]},
    {"id": "first-book", "shelf": "ormuri", "lang": ["oru"], "year": 1999, "title": "ماخ اخوئ زبان ته ګور غاړه زر ژيېن؟", "subtitle": ["The first Ormuri book", "ارمڑی کی پہلی کتاب", "د ارمړي لومړی کتاب"], "author": RKB,
     "parts": [(B + "Ormuri First Ever Book (1999) by Rozi Khan Burki.pdf", "", "", "", 1)]},
    {"id": "poetry-collection", "shelf": "ormuri", "lang": ["oru"], "title": "Ormuri Poetry Collection", "subtitle": ["Poems in Ormuri", "ارمڑی شاعری کا مجموعہ", "د ارمړي شعرونو ټولګه"], "author": RKB,
     "parts": [(B + "Ormuri Poetry Collection by Rozi Khan Burki.pdf", "", "", "", 1)]},
    {"id": "folk-stories", "shelf": "ormuri", "lang": ["oru"], "title": "Ormuri Folk Stories", "subtitle": ["Stories of the people of Kaniguram", "کانیگرم کے لوگوں کی کہانیاں", "د کاڼیګرم د خلکو کیسې"], "author": RKB, "cover": (0, "trim"),
     "parts": [(N + "Ormuri Folk Stories.pdf", "", "", "", 1)]},
    {"id": "proverbs-book", "shelf": "ormuri", "lang": ["oru"], "title": "وَرمَړو متلي", "subtitle": ["Ormuri proverbs, explained in Ormuri", "ارمڑی ضرب الامثال", "ارمړي متلونه"], "author": "Farhana Burki (فرحانه برکي)",
     "parts": [(B + "Ormuri Proverbs by Farah Burki.pdf", "", "", "", 1)]},
    {"id": "dictionary-book", "shelf": "learn", "lang": ["oru", "ur", "en"], "title": "ارمڑی ڈکشنری", "subtitle": ["Ormuri Dictionary: Ormuri to Urdu and English", "ارمڑی سے اردو اور انگریزی", "له ارمړي اردو او انګلیسي ته"], "author": RKB,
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
    {"id": "idioms-book", "shelf": "ormuri", "lang": ["oru"], "year": 2019, "title": "وَرمَړو محاوري", "subtitle": ["Ormuri idioms, explained in Ormuri with examples", "ارمڑی محاورے، مثالوں کے ساتھ", "ارمړي محاورې، له مثالونو سره"], "author": "Farah Naz Burki (فرح ناز برکي)", "trim": True,
     "parts": [(N + "ORMURI IDIOMS AND PHRASES-3 - Copy.pdf", "", "", "", 0)]},
    {"id": "human-rights", "shelf": "ormuri", "lang": ["oru"], "title": "ته انساني حچی ا عالمي منشور", "subtitle": ["Universal Declaration of Human Rights in Ormuri", "انسانی حقوق کا عالمی منشور، ارمڑی ترجمہ", "د بشري حقونو نړیواله اعلامیه په ارمړي"], "author": RKB,
     "parts": [(N + "Charter Of Human Rights (Ormuri).pdf", "", "", "", 1)]},
    {"id": "primer-1", "shelf": "learn", "lang": ["oru"], "title": "ارمړی ا ب", "subtitle": ["First primer: the alphabet with pictures", "پہلا قاعدہ: تصویروں کے ساتھ حروفِ تہجی", "لومړۍ قاعده: الفبا له انځورونو سره"], "author": "Committee for the Preservation of Ormuri (کمېټی براے تحفظِ زبانِ ارمړی)",
     "parts": [(N + "ormuri primer 01.pdf", "", "", "", 1)]},
    {"id": "primer-2", "shelf": "learn", "lang": ["ur", "oru"], "year": 2019, "title": "ارمڑی پرائمر", "subtitle": ["Second primer: words, grammar and phrases", "دوسرا قاعدہ: الفاظ، قواعد اور فقرے", "دویمه قاعده: کلمې، ګرامر او جملې"], "author": RKB, "trim": True,
     "parts": [(N + "ormuri primer 02.pdf", "", "", "", 1)]},
    {"id": "qawaid-bargista", "shelf": "learn", "lang": ["ur", "oru"], "year": 2019, "title": "قواعدِ برگستا (اُورمڑی)", "subtitle": ["Ormuri grammar in Urdu, first written in 1886", "ارمڑی زبان کے قواعد، پہلی بار 1886 میں لکھے گئے", "د ارمړي ګرامر په اردو، لومړی ځل په 1886 کې لیکل شوی"], "author": "Ghulam Muhammad Khan Popalzai, Dr Illahi Jan Burki (غلام محمد خان پوپلزئی، ڈاکٹر الٰہی جان برکی)",
     "parts": [(N + "(قواعد برگستا (اورمړي.pdf", "", "", "", -12)]},
    {"id": "burki-bayan", "shelf": "history", "lang": ["ps"], "year": 1971, "title": "برکی بیان", "subtitle": ["The story of the Burki tribe and Kaniguram", "برکی قبیلے اور کانیگرم کی داستان", "د برکي قبیلې او کاڼیګرم داستان"], "author": "Maulvi Ahmad Hassan Burki (مولوی احمد حسن برکی)",
     "parts": [(P + "Burki Bayan.pdf", "", "", "", 1)]},
    {"id": "khair-ul-bayan", "shelf": "history", "lang": ["ps"], "year": 1975, "title": "خیر البیان", "subtitle": ["Khair-ul Bayan, the book of Pir Roshan of Kaniguram", "کانیگرم کے پیر روشان کی کتاب", "د پیر روښان کتاب"], "author": "Bayazid Roshan (بایزید روښان)",
     "parts": [(N + "Khair Ul Bayan by Pir Roshan.pdf", "", "", "", 1)]},
    {"id": "roshan-study", "shelf": "history", "lang": ["ps"], "year": 2006, "title": "په حالنامه کې د بایزید روښان عرفاني او فلسفي څېره", "subtitle": ["A study of Pir Roshan's thought in the Halnama", "حالنامہ کی روشنی میں پیر روشان کے افکار", "د حالنامې له مخې د پیر روښان د افکارو څېړنه"], "author": "Muhammad Akbar Kargar (محمد اکبر کرگر)", "cover": (0, "right"),
     "parts": [(N + "په حالنامه کې د بایزید روښان عرفاني او فلسفي څېره - ketabton.pdf", "", "", "", 1)]},
    {"id": "leech-1838", "shelf": "research", "lang": ["en"], "year": 1838, "ltr": True, "start": 51, "title": "A Vocabulary of the Baraky Language", "subtitle": ["The first printed list of Ormuri words", "ارمڑی الفاظ کی پہلی مطبوعہ فہرست", "د ارمړي د کلمو لومړی چاپ شوی لړلیک"], "author": "Lieut. R. Leech",
     "parts": [(N + "Epitome of the grammars of the Brahuiky, Balochky and Panjabi languages with vocabularies of the Baraky, Pashi, Laghmani, Cashgari, Teerhai and Deer dialects.pdf", "", "", "", 1)]},
    {"id": "grierson-1918", "shelf": "research", "lang": ["en"], "year": 1918, "ltr": True, "cover": (2, "trim"), "title": "The Ormuri or Bargista Language", "subtitle": ["Sounds, grammar and vocabulary of Ormuri", "ارمڑی کی آوازیں، قواعد اور الفاظ", "د ارمړي غږونه، ګرامر او کلمې"], "author": "Sir George A. Grierson",
     "parts": [(P + "Grierson 1918 The Ormuri or Bargista Language.pdf", "", "", "", -15)]},
    {"id": "lsi-1921", "shelf": "research", "lang": ["en"], "year": 1921, "ltr": True, "start": 144, "open": 8, "cover": (7, "trim"), "title": "Linguistic Survey of India, Vol. X: Eranian Family", "subtitle": ["Pashto, Ormuri and Balochi: the complete volume", "پشتو، ارمڑی اور بلوچی: مکمل جلد", "پښتو، ارمړي او بلوچي: بشپړ ټوک"], "author": "Sir George A. Grierson",
     "parts": [(N + "Linguistic-Survery-Of-India-The-Specimens-Of-Languages-Of-The-Eranian-Family-Vol10.pdf", "", "", "", -20)]},
    {"id": "lsi-ormuri", "shelf": "research", "lang": ["en"], "ltr": True, "cover": (1, "trim"), "title": "Linguistic Survey: Ormuri or Bargista", "subtitle": ["Only the Ormuri chapters of Vol. X, from a later reprint", "جلد 10 کے صرف ارمڑی ابواب، بعد کی اشاعت سے", "د لسم ټوک یوازې د ارمړي برخې، له وروسته چاپ څخه"], "author": "Sir George A. Grierson",
     "parts": [(P + "Linguistic Survey Ormuri chapters.pdf", "", "", "", 1)]},
    {"id": "morgenstierne-1926", "shelf": "research", "lang": ["en"], "year": 1926, "ltr": True, "start": 16, "cover": (0, "trim"), "title": "Report on a Linguistic Mission to Afghanistan", "subtitle": ["Languages of Afghanistan, with a section on Ormuri", "افغانستان کی زبانیں، ارمڑی کے حصے کے ساتھ", "د افغانستان ژبې، د ارمړي له برخې سره"], "author": "Georg Morgenstierne",
     "parts": [(N + "1925 Report on a Linguistic Mission to Afghanistan by Morgenstierne s.pdf", "", "", "", -1)]},
    {"id": "morgenstierne-1929", "shelf": "research", "lang": ["en"], "year": 1929, "ltr": True, "start": 314, "open": 3, "cover": (2, "trim"), "title": "Indo-Iranian Frontier Languages, Vol. I: Parachi and Ormuri", "subtitle": ["Grammar, texts and vocabulary of both languages", "دونوں زبانوں کے قواعد، متون اور الفاظ", "د دواړو ژبو ګرامر، متنونه او کلمې"], "author": "Georg Morgenstierne",
     "parts": [(N + "Indo-Iranian Frontier Languages; Vol. I; Parachi and Ormuri (1).pdf", "", "", "", -8)]},
    {"id": "survey-1992", "shelf": "research", "lang": ["en"], "year": 1992, "ltr": True, "start": 71, "cover": (2, "trim"), "title": "Sociolinguistic Survey of Northern Pakistan, Vol. 4: Pashto, Waneci, Ormuri", "subtitle": ["Who speaks Ormuri, where and how much", "ارمڑی کون، کہاں اور کتنی بولتا ہے", "ارمړي څوک، چېرته او څومره وايي"], "author": "Daniel G. Hallberg",
     "parts": [(N + "SOCIOLINGUISTIC SURVEY OF NORTHERN PAKISTAN VOLUME 4 PASHTO, WANECI, ORMURI.pdf", "", "", "", -17)]},
    {"id": "dying-languages", "shelf": "research", "lang": ["en"], "year": 2001, "ltr": True, "cover": (0, "trim"), "title": "Dying Languages with Special Focus on Ormuri", "subtitle": ["An article on endangered languages", "خطرے سے دوچار زبانوں پر مضمون", "د له منځه تلونکو ژبو په اړه مقاله"], "author": RKB,
     "parts": [(N + "dying-languages.pdf", "", "", "", 1)]},
    {"id": "ormuri-language", "shelf": "research", "lang": ["en"], "ltr": True, "title": "Ormuri Language (Takkar)", "subtitle": ["An article in English on the language and its study", "زبان اور اس کی تحقیق پر انگریزی مضمون", "د ژبې او د هغې د څېړنې په اړه انګلیسي مقاله"], "author": RKB,
     "parts": [(B + "Ormuri Language (Takkar).pdf", "", "", "", 1)]},
    {"id": "efimov-2011", "shelf": "research", "lang": ["en"], "year": 2011, "ltr": True, "cover": (2, "trim"), "title": "The Ormuri Language in Past and Present", "subtitle": ["A full study of Ormuri and its history", "ارمڑی اور اس کی تاریخ کا مکمل مطالعہ", "د ارمړي او د هغې د تاریخ بشپړه څېړنه"], "author": "V. A. Efimov",
     "parts": [(N + "Ormuri Language in Past and Present (Efimov).pdf", "", "", "", -15)]},
    {"id": "trofimov-2018", "shelf": "research", "lang": ["en"], "year": 2018, "ltr": True, "cover": (0, "trim"), "title": "On the Place of Parachi and Ormuri among the Iranian Languages", "subtitle": ["Which languages Ormuri is related to", "ارمڑی کا تعلق کن زبانوں سے ہے", "ارمړي له کومو ژبو سره تړاو لري"], "author": "Artem Trofimov",
     "parts": [(N + "On the place of Parachi and Ormuri among the Iranian languages by Artem Trofimov.pdf", "", "", "", 277)]},
]


def one_page(img, quality=62):
    """A PDF with one picture as its page, 595 points wide."""
    out = io.BytesIO()
    img.save(out, "PDF", resolution=img.width / 595 * 72, quality=quality)
    return pypdfium2.PdfDocument(out.getvalue())


def prepare():
    """Clean copies of three scans, in "Ormuri Books/Prepared". The originals stay as they are; a copy is only made if it is missing."""
    os.makedirs(os.path.join(BASE, P), exist_ok=True)
    source = lambda name: os.path.join(BASE, N, name)
    # Grierson's work is the first of five in the scanned journal volume: keep its own pages, from cover to index
    out = os.path.join(BASE, P, "Grierson 1918 The Ormuri or Bargista Language.pdf")
    if not os.path.exists(out):
        new = pypdfium2.PdfDocument.new()
        new.import_pages(pypdfium2.PdfDocument(source("THE ORMURI or BARGISTA LANGUAGE By G.A.Grierson.pdf")), list(range(14, 131)))
        new.save(out)
    # scanned upside down, on green paper covers
    out = os.path.join(BASE, P, "Linguistic Survey Ormuri chapters.pdf")
    if not os.path.exists(out):
        old, new = pypdfium2.PdfDocument(source("Linguistic Survey of India by Grierson (Ormuri Portion).pdf")), pypdfium2.PdfDocument.new()
        new.import_pages(one_page(old[0].render(scale=2).to_pil().convert("L").rotate(180)))
        new.import_pages(old, list(range(2, len(old))))
        for i in range(1, len(new)):
            new[i].set_rotation(180)
        new.save(out)
    # 53 sideways scans of open pages: turn them, and cut each at the fold; the right page comes first
    out = os.path.join(BASE, P, "Burki Bayan.pdf")
    if not os.path.exists(out):
        new, files = pypdfium2.PdfDocument.new(), sorted(glob.glob(os.path.join(BASE, N, "Burki Bayan", "*.pdf")))
        for n, file in enumerate(files):
            page = pypdfium2.PdfDocument(file)[0]
            img = page.render(scale=1550 / page.get_width()).to_pil().convert("RGB")
            if n in (0, len(files) - 1):  # the covers
                halves = [img if n == 0 else img.rotate(90, expand=True)]
            else:
                img = img.rotate(270 if 48 <= n <= 51 else 90, expand=True)  # the last sheets were scanned the other way round
                strip = ImageOps.grayscale(img).resize((img.width, 1), Image.BOX).filter(ImageFilter.BoxBlur(6)).tobytes()
                fold = min(range(int(img.width * .46), int(img.width * .54)), key=strip.__getitem__)
                fold = int(img.width * {1: .509, 51: .42}[n]) if n in (1, 51) else fold  # found by eye: a dark printed frame, a wider sheet
                halves = [img.crop((fold - 6, 0, img.width, img.height)), img.crop((0, 0, fold + 6, img.height))][:1 if n == 51 else 2]
            for half in halves:
                middle = ImageOps.grayscale(half).crop((half.width // 5, half.height // 6, half.width * 4 // 5, half.height * 5 // 6))
                if len(halves) == 2 and sum(middle.histogram()[:110]) < middle.width * middle.height * .001:
                    print("  blank page left out, scan", n)
                    continue
                new.import_pages(one_page(half))
        new.save(out)


def cover(b, path, pdf):
    page, part = b.get("cover", (0, ""))
    img = pdf[page].render(scale=2 if part == "trim" else 1.5).to_pil().convert("RGB") if pdf else Image.open(path).convert("RGB")
    if part == "right":  # a cover with its flap
        img = img.crop((int(img.width * .33), 0, img.width, img.height))
    elif img.width > img.height:  # a cover spread: the Urdu front is its left half
        img = img.crop((0, 0, int(img.width * 0.46), img.height))
    edge = ImageChops.difference(img, Image.new("RGB", img.size, "white")).point(lambda v: 255 if v > 24 else 0).getbbox()
    if edge and (b.get("trim") or b["id"] in ("prechaak-novel", "first-book", "proverbs-book")):  # covers scanned onto a white page
        img = img.crop(edge)
    if part == "trim":  # a title page: less empty margin, so that the title can be read on the shelf
        ink = ImageOps.invert(ImageOps.grayscale(img)).point(lambda v: 255 * (v > 90)).filter(ImageFilter.BoxBlur(5)).point(lambda v: 255 * (v > 30))
        x0, y0, x1, y1 = ink.getbbox()
        w = max(x1 - x0, (y1 - y0) * .75) * 1.16
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        box = [int(v) for v in (cx - w / 2, cy - w / 1.5, cx + w / 2, cy + w / 1.5)]
        canvas = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), img.getpixel((img.width // 2, 12)))
        canvas.paste(img, (-box[0], -box[1]))
        img = canvas
    img.thumbnail((360, 480))
    img.save(os.path.join(BASE, "frontend", "covers", b["id"] + ".webp"), quality=78)


def main():
    os.makedirs(os.path.join(BASE, "frontend", "covers"), exist_ok=True)
    prepare()
    out = []
    for b in BOOKS:
        parts = []
        for i, (file, en, ur, ps, first) in enumerate(b["parts"]):
            path = os.path.join(BASE, file)
            pdf = pypdfium2.PdfDocument(path) if file.endswith(".pdf") else None
            parts.append({"file": file, "title": [en, ur, ps], "first": first, "pages": len(pdf) if pdf else 1, "type": "pdf" if pdf else "image"})
            if i == 0:
                cover(b, path, pdf)
        out.append({**{k: v for k, v in b.items() if k not in ("cover", "trim")}, "parts": parts, "pages": sum(p["pages"] for p in parts)})
        print(b["id"], out[-1]["pages"], "pages")
    with open(os.path.join(BASE, "data", "books.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
