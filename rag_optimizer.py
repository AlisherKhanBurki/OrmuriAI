"""
rag_optimizer.py
High-Performance Dynamic Lexicon Retrieval (RAG) & Context Optimizer for Ormuri AI.

Instead of dumping 130KB+ of raw OCR text or ungrounded synthetic templates, this module:
1. Extracts Rozi Khan Burki's core Primer 2 grammar (Gender, Pronouns & Possession 'دَرِم',
   Intransitive/Transitive Verb Conjugations) + Module 1 + Category-A Verb Book (~18KB total).
2. Indexes Category-B verbs & remaining Primer 2 pages for on-demand lookup.
3. Indexes all 717 native bilingual example entries in lexicon.json + Primer 2 Swadesh sentences
   to populate 'Module 5: ATTESTED NATIVE KANIGURAM EXAMPLE SENTENCES' for every prompt.
4. Maintains an exact diacritic-first verified Core Seed Vocabulary (no homograph collisions).
5. Retrieves top 60-80 targeted lexicon entries and top 8-10 attested native sentences in <5ms,
   keeping prompt context compact (~32-38KB) and grammatically faithful to Kaniguram Ormuri.
"""

import os
import re
import json
from typing import List, Dict, Any, Tuple, Set

ARB_CHAR_CLASS = r"\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF"
ARB_WORD_RX = re.compile(rf"[{ARB_CHAR_CLASS}]+")
DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u06D4\u060C\u061B\u061F\u200c\u200d]")
ARABIC_PUNCT_RE = re.compile(r"[\u060C\u061B\u061F\u06D4۔،؛؟]+")


def normalize_arabic(text: str) -> str:
    """Strip vowel diacritics and unify Arabic/Persian/Urdu letter variants."""
    if not text:
        return ""
    text = DIACRITICS_RE.sub("", text)
    return text.replace("ي", "ی").replace("ك", "ک").replace("ہ", "ه").strip()


IRREGULAR_LEMMAS: Dict[str, str] = {
    "am": "be", "is": "be", "are": "be", "was": "be", "were": "be", "been": "be", "being": "be",
    "coming": "come", "came": "come", "comes": "come",
    "going": "go", "went": "go", "gone": "go", "goes": "go",
    "eating": "eat", "ate": "eat", "eaten": "eat", "eats": "eat",
    "drinking": "drink", "drank": "drink", "drunk": "drink", "drinks": "drink",
    "seeing": "see", "saw": "see", "seen": "see", "sees": "see",
    "giving": "give", "gave": "give", "given": "give", "gives": "give",
    "saying": "say", "said": "say", "says": "say",
    "speaking": "speak", "spoke": "speak", "spoken": "speak", "speaks": "speak",
    "taking": "take", "took": "take", "taken": "take",
    "bringing": "bring", "brought": "bring",
    "making": "make", "made": "make",
    "doing": "do", "did": "do", "done": "do",
    "sitting": "sit", "sat": "sit",
    "sleeping": "sleep", "slept": "sleep",
    "running": "run", "ran": "run",
    "milking": "milk", "milked": "milk",
    "grazing": "graze", "grazed": "graze",
    "barking": "bark", "barked": "bark",
    "tending": "tend", "tends": "tend",
    "greeting": "greet", "greeted": "greet", "greetings": "greet",
    "children": "child", "men": "man", "women": "woman",
    "brothers": "brother", "sisters": "sister", "sons": "son", "daughters": "daughter",
    "houses": "house", "homes": "home", "waters": "water", "goats": "goat",
    "cows": "cow", "elders": "elder", "friends": "friend", "mountains": "mountain",
    "villages": "village", "cities": "city", "towns": "town", "breads": "bread",
    "dogs": "dog", "bitches": "bitch", "puppies": "puppy", "lambs": "lamb", "rams": "ram", "ewes": "ewe",
    "words": "word", "languages": "language",
}

_KEEP_FINAL_E_ROOTS: Set[str] = {
    "come", "give", "make", "take", "graze", "live", "write", "have", "love", "care",
    "smile", "shine", "bake", "chase", "move", "use", "name", "share", "taste", "leave",
    "awake", "wake", "ride", "bite", "hide", "close", "serve", "dance", "arrive", "bathe",
}

_NO_STRIP_ING: Set[str] = {
    "bring", "spring", "sibling", "morning", "evening", "thing", "nothing",
    "something", "anything", "everything", "string", "swing", "king", "ring",
    "wing", "sing", "ceiling", "building", "wedding", "dwelling",
}


def canonical_en_lemma(token: str) -> str:
    """Reduce an inflected English word to a single clean canonical base form."""
    t = token.lower().strip()
    if t in IRREGULAR_LEMMAS:
        return IRREGULAR_LEMMAS[t]
    if len(t) > 4 and t.endswith("ies"):
        return t[:-3] + "y"
    if len(t) > 4 and t.endswith("ing") and t not in _NO_STRIP_ING:
        stem = t[:-3]
        if (stem + "e") in _KEEP_FINAL_E_ROOTS:
            return stem + "e"
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            return stem[:-1]
        return stem
    if len(t) > 4 and t.endswith("ed"):
        stem = t[:-2]
        if (stem + "e") in _KEEP_FINAL_E_ROOTS:
            return stem + "e"
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            return stem[:-1]
        return stem
    if len(t) > 4 and t.endswith("es") and (t.endswith(("shes", "ches", "xes", "zes", "sses"))):
        return t[:-2]
    if len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        return t[:-1]
    return t


def lemmatize_en(token: str) -> List[str]:
    """Return surface form and canonical lemma for indexing gloss tokens."""
    t = token.lower().strip()
    lemma = canonical_en_lemma(t)
    return [t] if lemma == t else [t, lemma]


# Universal stop words across English, Urdu, Pashto, and planner meta-prose
ENGLISH_STOP_WORDS: Set[str] = {
    'i', 'me', 'my', 'myself', 'we', 'our', 'ours', 'ourselves', 'you', 'your', 'yours',
    'yourself', 'he', 'him', 'his', 'she', 'her', 'hers', 'it', 'its', 'they', 'them', 'their',
    'what', 'which', 'who', 'whom', 'this', 'that', 'these', 'those', 'am', 'is', 'are',
    'was', 'were', 'be', 'been', 'being', 'have', 'has', 'had', 'do', 'does', 'did',
    'a', 'an', 'the', 'and', 'but', 'if', 'or', 'because', 'as', 'until', 'while',
    'of', 'at', 'by', 'for', 'with', 'about', 'against', 'between', 'into', 'through',
    'during', 'before', 'after', 'to', 'from', 'up', 'down', 'in',
    'out', 'on', 'off', 'over', 'again', 'further', 'then', 'once', 'here',
    'there', 'when', 'where', 'why', 'how', 'all', 'any', 'both', 'each', 'few', 'more',
    'most', 'other', 'some', 'such', 'no', 'nor', 'not', 'only', 'own', 'same', 'so',
    'than', 'too', 'very', 's', 't', 'can', 'will', 'just', 'don', 'should', 'now',
    'tell', 'say', 'give', 'write', 'teach', 'meaning', 'translate', 'translation',
    'word', 'words', 'sentence', 'sentences', 'ormuri', 'bargista', 'language', 'languages',
    'use', 'used', 'using', 'please', 'explain', 'show', 'english', 'urdu', 'pashto',
    'mean', 'means', 'called', 'call', 'definition', 'direct', 'intent', 'target',
    'concept', 'conceptual', 'explanation', 'keywords', 'conversational', 'natural',
    'daily', 'life', 'example', 'examples', 'context', 'pastoral', 'kaniguram', 'answer', 'question',
    'want', 'need', 'like', 'make', 'get', 'one', 'two', 'three', 'must', 'several',
    'optional', 'helpful', 'fulfilling', 'convey', 'express', 'short', 'line', 'lines',
    'equivalent', 'term', 'terms', 'query', 'dictionary', 'vocabulary', 'retrieved', 'lookup',
    'statement', 'phrase', 'phrases', 'query_type', 'direct_intent', 'target_sentences',
    'conversation', 'grammar', 'creative',
}

URDU_STOP_WORDS: Set[str] = {
    'کا', 'کی', 'کے', 'کو', 'سے', 'میں', 'پر', 'ہے', 'ہیں', 'تھا', 'تھی', 'تھے',
    'کیا', 'کون', 'کب', 'کہاں', 'کیوں', 'کیسے', 'بتائیں', 'سکھائیں', 'لکھیں', 'دیں',
    'اور', 'یا', 'اگر', 'لیکن', 'تو', 'بھی', 'یہ', 'وہ', 'اس', 'ان', 'اپنا', 'اپنے',
    'بارے', 'والا', 'والی', 'والے', 'کرنا', 'ہونا', 'کہنا', 'بولنا',
    'اُرموړی', 'ارموڑی', 'بارگستہ', 'زبان', 'الفاظ', 'جملہ', 'جملے', 'ترجمہ', 'معنی',
    'انگریزی', 'اردو', 'پشتو', 'کہتے', 'مطلب', 'ایک', 'کوئی', 'کیے',
}

PASHTO_STOP_WORDS: Set[str] = {
    'د', 'په', 'او', 'کې', 'سره', 'له', 'نه', 'تر', 'څخه', 'باندې', 'لپاره',
    'څنګه', 'ولې', 'څه', 'څوک', 'چېرته', 'کله', 'ووایه', 'وښایه', 'ولیکه', 'راکړه',
    'دا', 'دغه', 'هغه', 'دوی', 'مونږ', 'تاسو', 'زه', 'ته', 'ژبه', 'اورموړي', 'بارګسته',
    'توري', 'ټکي', 'جمله', 'جملې', 'معنا', 'ژباړه', 'انګریزي', 'اردو', 'پښتو', 'وایي', 'وايی',
}

ALL_STOP_WORDS: Set[str] = ENGLISH_STOP_WORDS | URDU_STOP_WORDS | PASHTO_STOP_WORDS

POS_PREFIX_TOKENS: Set[str] = {
    'sg', 'pl', 'fm', 'masc', 'v', 'vt', 'vi', 'adj', 'adv', 'n', 'vn',
    'other', 'ist', 'prs', 'voc', 'ind', '3rd', '2nd', '1st', 'pp', 'imp', 'prn'
}

DERIVATIVE_PENALTY_WORDS: Set[str] = {
    'dung', 'urine', 'skin', 'hair', 'hairs', 'urge', 'horn', 'horns', 'feet', 'foot',
    'leather', 'fart', 'farts', 'disease', 'sour', 'curdled', 'fermentation',
    'bucket', 'wastage', 'sparrow', 'veranda', 'luggage', 'in-laws', 'stepmother',
    'sound', 'noise', 'rattling', 'chewing', 'wolf',
}

# Verified semantic expansion clusters (100% checked against lexicon.json & Primer 2)
_PROPER_PLACE_MARKERS = (
    "the name of a village",
    "name of a village",
    "the name of a place",
    "name of a place",
    "the name of a valley",
    "south of kaniguram",
    "west of kanigram",
    "east of kanigram",
    "north of kanigram",
)
_GEO_QUERY_TERMS: Set[str] = {
    "kaniguram", "kanigram", "nano", "tannuk", "valley",
    "south", "north", "east", "west", "geography", "map",
}

SEMANTIC_CLUSTERS: Dict[str, List[str]] = {
    # Animals & Livestock
    'cow': ['ګوَئ', 'ګیویٛ', 'باريې', 'غؤس', 'غوايين', 'شیپی', 'دُسيېک', 'غواݭی', 'ګاکه'],
    'bull': ['ګوَئ', 'ګیویٛ', 'غرِتيېک'],
    'ox': ['ګوَئ', 'ګیویٛ'],
    'calf': ['غؤس', 'غؤݭی', 'بارُکئ', 'باريې'],
    'گائے': ['ګوَئ', 'ګیویٛ', 'باريې', 'غؤس', 'غوايين', 'شیپی', 'دُسيېک', 'غواݭی'],
    'بیل': ['ګوَئ', 'ګیویٛ', 'غرِتيېک'],
    'goat': ['وزۀ', 'وݫي', 'ګُرکَئ', 'ګُرکيے', 'ګُورُو', 'څرووک', 'سېرلَئ', 'سېرله', 'ماچنکئ', 'شوان', 'غواݭی'],
    'بکری': ['وزۀ', 'وݫي', 'ګُرکَئ', 'ګُرکيے', 'ګُورُو', 'څرووک', 'سېرلَئ', 'شوان', 'غواݭی'],
    'بکرا': ['څرووک', 'ګُورُو', 'سېرلَئ', 'وزۀ'],
    'sheep': ['ورَئ', 'ورئ', 'هَړ', 'هَړه', 'هَړئ', 'وروټکئ', 'وريې', 'مئ', 'شوان', 'قرارمن', 'پېڅن', 'پَوی'],
    'lamb': ['وروټکئ', 'وریٔ', 'وريې', 'اړغوںد', 'قرارمن'],
    'بھیڑ': ['ورَئ', 'ورئ', 'هَړ', 'هَړه', 'مئ', 'شوان', 'پَوی'],
    'دمبہ': ['څرووک', 'ورَئ', 'مئ'],
    'dog': ['سپک', 'سپئے', 'سپئے', 'سپچی', 'کُکرَئ، کُتریکَئ', 'غپؤ', 'غپېک', 'غپک'],
    'bitch': ['سپئے', 'سپئے', 'غپک'],
    'puppy': ['کُکرَئ، کُتریکَئ'],
    'bark': ['غپؤ', 'غپېک', 'غپک'],
    'کتا': ['سپک', 'سپئے', 'سپچی', 'غپؤ'],
    'cat': ['پُس', 'پُݭئ', 'ګِلک'],
    'بلی': ['پُس', 'پُݭئ', 'ګِلک'],
    'donkey': ['خر', 'خرۀ'],
    'گدھا': ['خر', 'خرۀ'],
    'snake': ['مانګور'],
    'سانپ': ['مانګور'],
    'spider': ['بُزوا'],
    'insect': ['کِرړئ', 'وړک', 'چیخئ', 'ګِنګِټ'],
    'cockroach': ['کِرړئ', 'وړک', 'چیخئ', 'ګِنګِټ'],
    'bug': ['کِرړئ', 'وړک', 'ګِنګِټ'],
    'worm': ['وړک', 'کِرړئ'],
    'کیڑا': ['کِرړئ', 'وړک', 'چیخئ'],

    # Dairy, Food & Farming
    'milk': ['شیپی', 'دُسيېک', 'دُسؤ', 'پیکچی', 'کُچ', 'ملګوبَئ', 'توتک'],
    'دودھ': ['شیپی', 'دُسيېک', 'دُسؤ', 'پیکچی', 'کُچ', 'توتک'],
    'شیدې': ['شیپی', 'دُسيېک', 'دُسؤ', 'توتک'],
    'grass': ['غواݭی', 'خور', 'پېڅن', 'پَوی'],
    'fodder': ['خور', 'غواݭی'],
    'گھاس': ['غواݭی', 'خور'],
    'چارہ': ['خور', 'غواݭی'],
    'graze': ['پَوی', 'پېک', 'پېڅن', 'څِرېک', 'غواݭی'],
    'shepherd': ['شوان', 'شوېنی', 'شوَنّی', 'پَوی'],
    'meat': ['ګاکه', 'غوايين', 'پخلی'],
    'گوشت': ['ګاکه', 'غوايين'],
    'water': ['وک', 'وچی', 'څاک', 'مَټ', 'توتک', 'تتک', 'ترون', 'تاک', 'صفا'],
    'پانی': ['وک', 'وچی', 'څاک', 'مَټ', 'توتک', 'تتک', 'ترون', 'تاک', 'صفا'],
    'اوبه': ['وک', 'وچی', 'څاک', 'مَټ', 'توتک', 'تتک', 'ترون', 'تاک', 'صفا'],
    'drink': ['توتک', 'تتک', 'ترون', 'وک', 'شیپی'],
    'پینا': ['توتک', 'تتک', 'ترون', 'وک'],
    'bread': ['نوړی', 'پاڅ', 'تخَن', 'پاستئ', 'خرون', 'خؤرېک', 'پُختن'],
    'food': ['خوراک', 'نوړی', 'پاڅ', 'تخَن', 'پاستئ', 'خرون', 'پُختن'],
    'روٹی': ['نوړی', 'پاڅ', 'تخَن', 'پاستئ'],
    'eat': ['خرون', 'خؤرېک', 'پُختن', 'نوړی', 'خوراک'],
    'کھانا': ['خرون', 'خؤرېک', 'خوراک', 'نوړی', 'پُختن'],

    # Places, Nature & Settlement
    'house': ['نر', 'شور', 'ځاک'],
    'home': ['نر', 'شور', 'ځاک', 'ترمُن'],
    'village': ['شور', 'ځاک'],
    'city': ['شور', 'تاک'],
    'town': ['شور', 'ځاک'],
    'گھر': ['نر', 'شور', 'ځاک'],
    'گاؤں': ['شور', 'ځاک'],
    'mountain': ['ګری', 'تِکه'],
    'پہاڑ': ['ګری', 'تِکه'],
    'field': ['خئ', 'کرت'],
    'کھیت': ['خئ'],
    'cold': ['څاک', 'وک', 'باد'],
    'ٹھنڈا': ['څاک', 'وک'],
    'under': ['ځېمه', 'ځېم', 'ټُوټ'],
    'below': ['ځېمه', 'ځېم', 'ټُوټ'],
    'beneath': ['ځېمه', 'ځېم'],
    'نیچے': ['ځېمه', 'ځېم', 'ټُوټ'],
    'black': ['غراس', 'تَرَکئ'],
    'کالا': ['غراس', 'تَرَکئ'],

    # People, Greetings & Social
    'greet': ['څخل، څال', 'جِںجړيې', 'په خېر سره', 'په خیر سَرئ', 'پخېرسرَئ', 'هرکیلَئ', 'جم جوړ', 'تاپاک', 'هې نا'],
    'hello': ['څخل، څال', 'جِںجړيې', 'په خېر سره', 'په خیر سَرئ', 'پخېرسرَئ', 'هرکیلَئ', 'جم جوړ', 'تاپاک', 'هې نا'],
    'welcome': ['په خېر سره', 'په خیر سَرئ', 'پخېرسرَئ', 'هرکیلَئ', 'ستِړ مک بيې'],
    'health': ['جِںجړيې', 'سِر', 'څخل، څال'],
    'elder': ['زال', 'بابا', 'سَړَئ', 'په خېر سره'],
    'بزرگ': ['زال', 'بابا', 'سَړَئ'],
    'سلام': ['څخل، څال', 'په خېر سره', 'پخېرسرَئ', 'هرکیلَئ', 'جم جوړ', 'تاپاک'],
    'curse': ['زارمی', 'خُريې', 'تی نالت', 'غںځ', 'سُخېک'],
    'swear': ['زارمی', 'غؤر', 'خُريې', 'تی نالت'],
    'abuse': ['غںځ', 'سُخېک', 'زارمی', 'تی نالت'],
    'گالی': ['غںځ', 'سُخېک', 'زارمی'],
    'family': ['پيے', 'ماوه', 'مرزا', 'خوار', 'کُلان', 'دُوَّه', 'ځرکۀ', 'سَړَئ'],
    'mother': ['ماوه'],
    'ماں': ['ماوه'],
    'father': ['پيے', 'بابا'],
    'باپ': ['پيے', 'بابا'],
    'brother': ['مرزا', 'تُربُور', 'ته تا کُلان'],
    'بھائی': ['مرزا', 'تُربُور'],
    'sister': ['خوار'],
    'بہن': ['خوار'],
    'son': ['کُلان', 'زانګؤړ', 'کُولَک'],
    'بیٹا': ['کُلان', 'زانګؤړ', 'کُولَک'],
    'daughter': ['دُوَّه', 'دُوکه'],
    'بیٹی': ['دُوَّه', 'دُوکه'],
    'man': ['سَړَئ', 'بندۀ'],
    'آدمی': ['سَړَئ', 'بندۀ'],
    'woman': ['ځرکۀ', 'پېغله، پَغله'],
    'عورت': ['ځرکۀ', 'پېغله، پَغله'],
    'boy': ['کُولَک', 'ګوېټَئ'],
    'girl': ['دُوکه', 'پېغله، پَغله'],
    'friend': ['اشنا', 'پېݫںدویٛ', 'پېݫںدګالي', 'خوېش اشنا'],
    'دوست': ['اشنا', 'پېݫںدویٛ', 'خوېش اشنا'],

    # Actions & Verbs
    'have': ['دَری', 'دېری', 'درونک', 'از', 'نام'],
    'be': ['بیوک', 'ݭیوک', 'هۀ', 'هوم', 'هې'],
    'kill': ['وَزن', 'وزنه', 'وݫیوک', 'وزُک'],
    'مارنا': ['وَزن', 'وزنه', 'وݫیوک', 'دون', 'ځن'],
    'go': ['چیو', 'څوم', 'څَوا', 'څېک'],
    'جانا': ['چیو', 'څوم', 'څَوا', 'څېک'],
    'come': ['زوم', 'زا', 'زوک', 'زاک', 'زَوَک'],
    'آنا': ['زوم', 'زا', 'زوک', 'زاک', 'زَوَک'],
    'bring': ['وَر', 'وُره', 'ولک', 'وُلی'],
    'لانا': ['وَر', 'وُره', 'ولک', 'وُلی'],
    'do': ['کَۀ', 'کېون', 'دوک', 'داک', 'ݭیوک', 'اېنچيېک'],
    'see': ['جیرېون', 'جیر', 'ځُون', 'ديېک'],
    'دیکھنا': ['جیرېون', 'جیر', 'ديېک'],
    'say': ['غؤس', 'غوېڅن', 'ژغيېک'],
    'speak': ['ژغيېک', 'غؤس', 'غوېڅن', 'ورمَړو', 'زبان'],
    'کہنا': ['غؤس', 'غوېڅن', 'ژغيېک'],
    'give': ['ڒۀ ره', 'ڒوم', 'ڒېری', 'ڒیوک', 'ڒُوک'],
    'دینا': ['ڒۀ ره', 'ڒوم', 'ڒېری', 'ڒیوک', 'ڒُوک'],
    'sit': ['نئ', 'نایٛ', 'نا', 'نوم', 'نستک'],
    'بیٹھنا': ['نئ', 'نایٛ', 'نا', 'نوم', 'نستک'],
    'sleep': ['ګَلا', 'ګَل', 'ګَلېن', 'نوون', 'نوستک', 'نواسک', 'ګتک'],
    'سونا': ['ګَلا', 'ګَل', 'نوون', 'نوستک', 'نواسک'],
    'good': ['سِر', 'جَم'],
    'اچھا': ['سِر', 'جَم'],
}

CORE_FUNCTION_WORD_MATRIX = """## Module 0: VERIFIED KANIGURAM ORMURI GRAMMAR, CONJUGATION & SYNTAX MATRIX
### 1. Pronouns: Direct, Oblique/Dative, Possessive & "To Have" (Primer 2 p.45-48)
- **Direct Subject Pronouns**: `از` [ʌz] (I), `تُو` [tʊ] (you sg), `او` [o] (he/this masc), `آ` [ā] (she/this fem), `ماخ` [māx] (we), `تیوس` [tyōs] (you pl), `ائ / اَئ` [ay/ʌy] (they/these)
- **Dative / Oblique Pronouns (CRITICAL — NEVER write nominative `از کی` or `تُو کی`!)**:
  * `کُومُن کی` / `مُن کی` (to me), `کُومُن لاسته` (from me), `مُن ګیرډ` (with me)
  * `کُوتُو کی` (to you sg) | `کُورۀ کی` / `فۀ کی` (to him) | `پا کی` / `فا کی` (to her)
  * `کُوماخ کی` (to us) | `کُوتیوس کی` (to you pl) | `کُورئ کی` (to them)
  * **Idiomatic Dative/Directional Enclitics**: `اِر / ره` [ir/rə] (to me/us, hither — e.g. `سادۀ وک اِر دی وَر` "bring me plain water", `ا فۀ ر ڒَۀ` "give me that"), `دل` (to you — e.g. `ځواب دل سُو ڒوم`), `ال / له` (to him/her/them, thither)
- **Possessive Pronouns**: `ترمُن` [tərmʊn] (my/mine), `ترتُو` [tərtʊ] (your sg), `ته رۀ / ته پۀ` (his), `ته پا` (her), `ترماخ` [termāx] (our), `ترتیوس` [tərtyōs] (your pl), `ته رئ` (their) — also 2P clitics on possessed nouns (`ا نامم` my name, `ا زلی م` my heart)
- **Possession ("to have", Primer 2 p.46)**: `از يې ... دَرِم` (I have), `تُو يې ... دېری` (you have), `او/آ يې ... دَری` (he/she has), `ماخ يې ... دريېن` (we have), `تیوس يې ... دَرَئ` (you pl have), `ائ يې ... دَرِن` (they have); Past M `درنک`, F `درونک`

### 2. Copula & Become/Passive Auxiliary Paradigms (Primer 2 + Prechaak)
- **Present Copula ("be")**: 1SG `هوم` / `-م` (NEVER Pashto `یم`!), 2SG `هې`, 3SG `هۀ` (NEVER Pashto `دی`!), 1PL **`يېن`** (NEVER `هېن`!), 2PL `هئ`, 3PL **`يِن / اِن`** (NEVER `هين`!)
- **Past Copula ("was/were")**: M.Sg `بیوک` (1SG `بیوکم`, 2SG `بیوکې`), F.Sg `بُک`, 1PL **`بُک يېن`**, 3PL `بُکِن`
- **Subjunctive / Habitual "be"**: 1SG `بېم`, 3SG `بَۀ`, 1PL/3PL `بېن`, Imp Sg `بی`, Imp Pl `بئ`
- **Become / Passive (`ݭیوک` / `سَۀ`)**: Pres 1SG `سُم/سم`, 2SG `سُن`, 3SG `سَۀ`, 3PL `سېن`, Imp `سون` | Past M.Sg `ݭیوک` (1SG `ݭیوکم`, 2SG `ݭیوکې`), F.Sg `سُک`, 1PL `سُک يېن`, 3PL `سُکِن`

### 3. Exact TAM Rules (Verb Book p.1 & Primer 2 p.64, 86-89)
- **Present / Habitual / Progressive**: **`بُو` + FINITE PRESENT STEM** (suffixes `-م` 1SG, `-يېن` 1PL, `Ø` 2SG, `-ئ` 2PL, `-ی` 3SG, `-ِن` 3PL; e.g., `تیوس بئ، ماخ بُو څېن` "You stay, we are going", `ګِرديے شیو، ګِرديے ریوز بُو ګَل` "you sleep all night, all day", `انګرېز بُو څوا نک` "the English will not go", `زئ اِر افه ر بُو زا` "come! and he comes").
- **Past Continuous ("was V-ing") ONLY**: **`بُو` + INFINITIVE (`-ک`)** (e.g., `سمیر بُو څېک` "Sameer **was** going"). **CRITICAL: NEVER use `بُو + infinitive` for present tense, and NEVER write `بُو <VN -tsən> هۀ`!**
- **Future**: **`سُو` + FINITE PRESENT STEM** (`از سُو څوم`, `ماخ سُو مشوره کيېن`). **Future Possible**: `سُو` + INFINITIVE (`سمیر سُو څېک` "might be going").
- **Passive / Impersonal Present**: `بُو` + INFINITIVE + `سَۀ` (`بُو غوېک سَۀ` "is said"). **Ability**: `بُو` + INFINITIVE + `اېنچی / اېنچِم` (`څېک نک اېنچی` "cannot go").
- **Negation vs Prohibitive**: Declarative "not" = **`نَک`** (`نک هۀ`, `بُو نک سَۀ`, `نک دوک`). Prohibitive "Don't!" = **`مک`** + **Imperative/Subjunctive** (`مک کوئ`, `مک غوس`, `مک دون`, `مکا`, `ستِړمک بيې`).

### 4. Corpus-Verified Core Verb Conjugations (Zero Guessed Stems!)
- **COME (`زوک`)**: Pres 1SG `زوم`, 3SG `زا` or directional `اِر ... څوا` (NEVER `زوا`!), 1PL/3PL `زېن` | Imp `زئ` | Past M `زوک` (1SG `زوکم`, 2SG `زوکې`), F `زاک`, Pl `زاکِن`/`زوکِن`
- **GO (`څېک`)**: Pres 1SG `څوم`, 3SG `څوا`/`څا`, 1PL/3PL `څېن` | Imp `چیو` (NEVER `څئ`!) | Past M `څېک` (1SG `څېکم`, 2SG `څېکې`), F `څاک`, 1PL `څوک يېن`/`څېک يېن` (NEVER `څېک مېن`!), 3PL `څوک`/`څوک بُکِن`
- **DO/MAKE (`کېک`/`دوک`)**: Pres 1SG `کېم`, 2SG `کېوی`, 3SG `کوی`, 1PL `کيېن` (NEVER `کېن`!), 2PL `کوئ`, 3PL `کَوِن` | Imp Sg `کَۀ`/`کېون`, Pl `کوئ` | Past (ergative, object agreement): M.Sg `دوک`, F.Sg `داک`, Pl `داکِن` (NEVER `دوکِن`!)
- **GIVE (`ڒیوک`)**: Pres 1SG `ڒوم`, 3SG `ڒوی`, 1PL/3PL `ڒېن` | Imp `ڒَۀ` / `ڒۀ ره` (give me) / `ڒېری` | Past (ergative): M.Sg `ڒیوک`, F.Sg `ڒُوک`, Pl `ڒُوکِن`
- **EAT (`خوَلک`)**: Pres 3SG `خوری`, 1PL/3PL `خورېن`, 2PL `خورئ` | Imp `خرون` | Past (ergative): M.Sg `خوَلک`/`خولک`, F.Sg `خوالک` (bread `نوړی` is fem -> `خوالک`), Pl `خوالکِن`
- **DRINK (`تتک`/`توتک`)**: Pres 1SG `ترِم`, 3SG `تری`, 3PL `ترِن` | Imp `ترون` | Past (ergative — `وک` water, `شیپی` milk, `چایٛ` tea are FEMININE!): M.Sg `تتک`, F.Sg `توتک` (`توتکم`, `توتکت`), Pl `توتکِن`
- **BRING (`وُلَّک`/`وَر`)**: Pres 3SG `وُلی` | Imp **`وَر` / `وُره`** (`اِر دی وَر` "bring it to me!" — NEVER past infinitive `وُلَّک` as a command!) | Past (ergative): `وُلَّک`/`ولک`, Pl `ولکِن`
- **SAY/TELL (`غوېک`)**: Pres 1SG `غؤسم` (NEVER `غوېم`!), 2SG `غؤس`/`غوَس`, 3SG `غؤݭی`, 3PL `غؤݭِن` | Imp `غؤس` | Past `غوېک` / `غوېکِن`
- **SEE/LOOK (`ديېک`/`جیرېک`)**: Pres 1SG `دیم`/`جیرېم`, 3SG `جیرېوی` | Imp `جیر`/`جیرېون`/`ځُون` | Past `ديېک` (Pl `ديېکِن`)
- **HEAR (`امَريېک`)**: Pres 1SG `امرم`, 2SG `امَر`, 1PL `امريېن`, 2PL `امَرَئ`, 3PL `امَرېن` | Imp Sg `امَر`, Pl `امَرَئ` | Past `امَريېک`
- **SIT (`نستک`)**: Pres 1SG `نوم`, 3SG `نا` | Imp Sg `نئ`, Pl `نایٛ` | Past M `نستک`, F **`ناسک`**, Pl `ناسکِن` | Seated `هېنيېک`
- **SLEEP (`نوستک`)**: Pres 2SG `ګَل`, 3SG **`ګَلا` / `نُوِی`**, 2PL `ګَلئ`, 3PL `ګَلېن` | Imp `نوون` | Past M `نوستک`, F **`نواسک`** | Asleep `ګتک` (F `ګوتک`)
- **GRAZE (`پېک`)**: Pres 3SG **`پَوی`** | Past/Inf `پېک` | VN `پېڅن`
- **HOLD/TAKE**: Imp `نس` (hold/take), `وُر` (pick up) | Past `نوک` (caught/held), `ګاسک` (took away, Pl `ګاسکِن`)
- **HIT/BEAT**: Pres 1SG `دېم`, 2SG `دی`, 3SG `دَۀ`, 1PL `ديېن`, 2PL `دَئ`, 3PL `دېن` | Imp `دون` / `ځن` | Past `ځوک` (F `ځک`)
- **KILL (`وݫیوک`)**: Imp **`وَزن` / `وزنه`** (NEVER invent `وݫیون`!) | Past M `وݫیوک`, F `وزُک`

### 5. Split Ergativity, Word Order, Noun Plurals & Meaning Fidelity
- **Ergative Past Transitive Clitics**: 1SG `-م` (`په خؤیم دوک`), 2SG `-ت` (`په خؤیٔت دوک`), 3SG **`وه / وې`** (`ا کره وه پُورۀ دوک`, `او وې سِر کر دوک`) or **`ال / ل`** after a named/definite subject (`خاجان ال غوېکِن`), **1PL/2PL/3PL `ن / -ن`** (NEVER `ال` for plural agents `ائ`! e.g. `ته رئ پِشتِنئ ن بُو داکِن`). Verb agrees in Gender & Number with the **DIRECT OBJECT**.
- **2nd-Position `بُو`/`سُو`**: In multi-word clauses, place `بُو`/`سُو` early right after the subject/topic (`تیوس بئ، ماخ بُو څېن`, `انګرېز بُو څوا نک`, `نر نره بُو برُشوی`) — not stranded at clause end.
- **Genitive Noun Phrase Order**: ALWAYS pre-nominal **`ته [Possessor] ا [Possessed]`** (`ته سپچی ا غپؤ` "barking of dogs", `ته پُس ته ذات يې هۀ`) — NEVER English post-nominal `X ته Y`.
- **Bare Locatives & Purpose Clauses**: Use attested locatives directly (`نر نره بُو برُشوی` "inside the house", `مِزدِک نرم` "I am in the mosque", `ا سپاهئنی ترمُن ځېمه یِن` "the soldiers are under me" — NEVER Pashto `لاندې`!). Purpose `پاره` takes **`ته [Verbal Noun in -ؤ / -څن] پاره`** (`ته بچکؤ پاره`, `ته غونؤ پاره`, `ته خوراک پاره` — NEVER infinitive `-ک`!).
- **Particles, Nouns-vs-Verbs & Meaning Fidelity**:
  * **Indefinite "a/one" = `سۀ`** (attested: `سۀ ګُځ پيشتِنه کی ر زوک بيوکم`). **`يې` is a topic/focus/copular particle, NEVER "a"** (attested: `سمیر يې سِر سړئ هۀ`, `ا پُس يې اُن ݭېخه هۀ`).
  * **Nouns (POS N) and verbal nouns (POS VN, `-ؤ` / `-څن`) are NEVER finite verbs.** Use them as objects of a light verb (`... کوی`, `... داک`) or adverbially with `په` (attested: `پا يي وطن نر په خاپوړيې شرک يېن` "we roamed crawling in that land").
  * **"Inside the house" (static location) = bare `نر نره`** (attested: `نر نره بُو برُشوی`), NEVER `ته نر نره`. **"To home / homeward" (destination with `زوک`/`څېک`) = `نر کی`** (attested: `بيـې ل زوکم نر کی` "I came home").
  * **Meaning fidelity**: A word means only what its lexicon gloss says — never stretch it (`ګُرکَئ` = goat kid only, whereas kitten is `پُس` / `زری پُس`; `مَټ` = water pitcher, whereas cup is `پیالۀ` and large eating bowl is `تهال`).
- **Noun Plurals (Primer 2 p.24-35)**: Regular consonant `+ ی` (`نری`, `دېولی`, `ګپی`); `-ک/-که` -> `-چی` (`سپچی`, `وچی`, `ګِلچی`, `کُولچی`); `-س` -> `-ݭی` (`ګݭی`, `غرېݭی`, `غؤݭی`); `-ۀ` -> `-ي` (`مَرَکي`, except `ځرکۀ` -> `ځېلی`).
- **Interrogatives & Greetings**: `څۀ` (what), `کوک` (who), `کان` (when), `ګُده / کؤڅ` (where), `څال / څخل` (how), `کيې` (why). Attested greetings: `ستِړمک بيې، په خېر سره!`, `څال هې؟ ا طبیعتت څخل هۀ؟`, `په خوئ جِںجړيې څخل هې؟`, `جم جوړ هې؟`, reply `سِرم، شکر هۀ!`.
"""

CORE_SEED_HEADWORDS: List[str] = [
    # Pronouns & Core Grammar
    'از', 'تُو', 'او', 'آ', 'ماخ', 'تیوس', 'ائ',
    'هوم', 'هې', 'هۀ', 'بُو', 'سُو', 'ال', 'وې', 'يې', 'نَک', 'مَک، مکا',
    'ته', 'نر', 'زر', 'ګیرَډ', 'پاره', 'لاسته', 'ځېمه', 'که', 'ګُده', 'څال', 'کيې', 'کوک', 'کان',
    'ترمُن', 'ترتُو', 'ترماخ', 'ترتیوس', 'فۀ',
    # Essential Animals
    'ګوَئ', 'ګیویٛ', 'وزۀ', 'وݫي', 'څرووک', 'ورَئ', 'هَړ', 'هَړه', 'سپک', 'سپئے', 'پُس', 'پُݭئ',
    # Essential Food, Dairy & Daily Items
    'وک', 'وچی', 'شیپی', 'غواݭی', 'پاڅ', 'تخَن', 'پاستئ', 'نوړی', 'ګاکه', 'کُچ', 'خوراک', 'مَټ',
    # Essential Places & Nature
    'شور', 'ځاک', 'ګری', 'تاک', 'خئ',
    # Family & People
    'سَړَئ', 'ځرکۀ', 'پيے', 'ماوه', 'مرزا', 'خوار', 'کُلان', 'دُوَّه', 'کُولَک', 'دُوکه', 'اشنا',
    # High-Frequency Verbs (Finite Stems, Imperatives & Past/Ergative)
    'بیوک', 'ݭیوک', 'دَری', 'دېری', 'زوک', 'زاک', 'زا', 'زوم', 'څېک', 'څوم', 'څَوا', 'چیو',
    'وَر', 'ولک', 'دوک', 'داک', 'کَۀ', 'ديېک', 'توتک', 'تتک', 'ترون',
    'ڒیوک', 'ڒُوک', 'ڒۀ ره', 'خرون', 'غؤس', 'غوېڅن', 'ژغيېک', 'خؤرېک', 'امَر',
    'نئ', 'نستک', 'نوون', 'نوستک', 'نواسک', 'ګَلا', 'پَوی', 'دُسيېک', 'اېنچيېک', 'څِرېک', 'وَزن', 'وزنه', 'وݫیوک',
    # High-Frequency Adjectives, Greetings & Language
    'څاک', 'سِر', 'غراس', 'صفا', 'ټینګ', 'خواڒه', 'ورمَړو', 'زبان',
    'تاپاک', 'جم جوړ', 'هرکیلَئ', 'پخېرسرَئ', 'په خېر سره', 'څخل، څال', 'جِںجړيې',
]

# Strictly verbatim-attested exemplars from lexicon.json & Primer 2 (NO invented syntax)
ATTESTED_NATIVE_EXEMPLARS = """### Module 2: Verified Attested Native Output Exemplars

#### Exemplar A (Vocabulary Inquiry: "What is goat in Ormuri?")
```xml
<morphological_scratchpad>
1. Lexicon & Honesty: `وزۀ` (goat), `وݫي` (goats), `ګُرکَئ` (kid), `ماچنکئ` (kid), `هئ داکِن` (drove away). Zero Pashto/Urdu leaks.
2. Tense & Verb: Past transitive `هئ داکِن` (agreeing with plural object `وݫي`); prohibitive `مک غوس` (don't say) + imperative `غؤس`.
3. Case & Ergativity: 3SG ergative clitic `وه` on plural object `وݫي`; inward/object clitic `ال` on kid nouns.
4. Word Order & Locative: `خئ لاسته` (out of the field); 2P `وه دی` after object.
5. Plurals & Gender: Plural `وݫي` matches `داکِن`.
6. Line Alignment: 3 Ormuri lines = 3 Romanization lines = headwords + 2 verbatim translations.
</morphological_scratchpad>
```

### Polished Ormuri (Bargista / اُرموړی) Text
وزۀ / وݫي / ګُرکَئ
ا وݫي وه دی خئ لاسته هئ داکِن۔
کلانه! ګُرکَئ ال مک غوس ماچنکئ ال غوس۔

### Phonetic Romanization
Wzəʰ / wʑɪ̄ / ɡurkʌy
A wʑɪ̄ di xəy lāstə həy dākˈin.
Kulana! ɡurkʌyˈəl mʌk ɣos, mačənkəyˈəl ɣos.

### Translation & Notes
**Direct Answer:** In Kaniguram Ormuri, a goat is **وزۀ** [*wzəʰ*], plural goats are **وݫي** [*wʑɪ̄*], a young goat kid is **ګُرکَئ** [*ɡurkʌy*], and a male goat/sheep for slaughter is **څرووک** [*tsərwōk*].

**Sentence Translations:**
1. They drove the goats away from the field. *(Ergative plural agreement: object `وݫي` is plural -> verb `داکِن`)*
2. Boy! Do not call it *gurkay*, call it *machankay*! *(Prohibitive `مک` + imperative `غوس`)*

---

#### Exemplar B (Conversation Inquiry: "How do you greet someone in Ormuri?")
```xml
<morphological_scratchpad>
1. Lexicon & Honesty: Attested spoken greetings `ستِړمک بيې، په خېر سره!`, `څال هې؟`, `ا طبیعتت څخل هۀ؟`, `سِرم، شکر هۀ!`.
2. Tense & Verb: Prohibitive subjunctive `مک بيې`, present copula `هې` (2SG), `هۀ` (3SG), `-م` (1SG).
3. Case & Ergativity: 2SG possessive clitic `-ت` on `طبیعتت`. Intransitive copulas.
4. Word Order: Natural Kaniguram greeting sequence without echoing user's question.
5. Plurals & Gender: Singular addressee.
6. Line Alignment: 3 Ormuri lines = 3 Romanization lines = 3 English translations.
</morphological_scratchpad>
```

### Polished Ormuri (Bargista / اُرموړی) Text
ستِړمک بيې، په خېر سره!
څال هې؟ ا طبیعتت څخل هۀ؟
سِرم، شکر هۀ!

### Phonetic Romanization
Stiṛməkk byē, pə xær sərə!
T͡sāll hē? A təbīatət t͡sʌxʌl hʌ?
Sir-əm, šukr hʌ!

### Translation & Notes
**Translation:**
1. May you not be tired — welcome! *(Traditional Kaniguram greeting to an arriving guest)*
2. How are you? How are you feeling? *(Literal: How is your disposition?)*
3. I am fine, thank God!

---

#### Exemplar C (Translation Inquiry: "Bring me cold water" — Imperative + Dative + 2P `بُو`)
```xml
<morphological_scratchpad>
1. Lexicon & Honesty: `څاک` (cold), `وک` (water), `وَر` (bring! imp), `ا چایٛ` (tea), `ترون` (drink! imp), `بُو سَۀ` (becomes).
2. Tense & Verb: Imperative `وَر` (bring!) and `ترون` (drink!) — NEVER past infinitive `وُلَّک`; present habitual `بُو سَۀ` (gets/becomes).
3. Case & Ergativity: Inward dative enclitic `اِر دی` ("to me/hither", Primer 2 p.98 `سادۀ وک اِر دی ور`) — NEVER nominative `از کی`; `دل` ("for you").
4. Word Order: Object-first command `څاک وک اِر دی وَر`; 2P `دل بُو` before `سَۀ`.
5. Plurals & Gender: `وک` and `چایٛ` are grammatically feminine.
6. Line Alignment: 2 Ormuri lines = 2 Romanization lines = 2 translations.
</morphological_scratchpad>
```

### Polished Ormuri (Bargista / اُرموړی) Text
څاک وک اِر دی وَر۔
ا چایٛ ترون، څاک دل بُو سَۀ۔

### Phonetic Romanization
T͡sāk wək ir dī wʌr.
A čāy trōn, t͡sāk dəl bu sʌ.

### Translation & Notes
**Translation:**
1. Bring me cold water. *(Adapted directly from Primer 2 p.98: `وَر` is the imperative "bring!", and `اِر دی` is the inward dative clitic "to me/hither" instead of nominative `از کی`)*
2. Drink the tea, it will get cold on you. *(Verbatim from Lexicon entry `ترون`)*
"""


def _slice_between(text: str, start_marker: str, end_marker: str) -> str:
    i = text.find(start_marker)
    if i == -1:
        return ""
    j = text.find(end_marker, i) if end_marker else -1
    return text[i:j].strip() if j != -1 else text[i:].strip()


def _parse_swadesh_entries(swadesh_text: str) -> List[Dict[str, Any]]:
    """Parse Primer 2 p.90-108 Swadesh lines into attested Ormuri sentences with English glosses."""
    entries: List[Dict[str, Any]] = []
    # Match chunks ending with: <english_words> ; <ipa> <num> <orm_hw>
    rx = re.compile(
        r"([^\n;].*?)\s+([a-zA-Z][a-zA-Z0-9\s\(\)\.,'/-]{1,28}?)\s*;\s*[^\n]*?\n?\s*\d{1,3}\s+([^\n]+)"
    )
    # Collapse page header markers first
    cleaned = re.sub(r"###\s*Primer 2\s*—\s*Page\s*\d+\s*\n\s*\d+\s*\n", "\n", swadesh_text)
    cleaned = re.sub(r"\s+", " ", cleaned)
    # Better line-preserving parse: split on item boundaries `<num> <orm_hw>` at end of each row
    sw_no_hdr = re.sub(r"###\s*Primer 2\s*—\s*Page\s*\d+\s*\n\s*\d+\s*\n", "\n", swadesh_text)
    row_rx = re.compile(
        r"([\u0600-\u06FF\u0750-\u077F][^\n;]{8,220}?)\s+([a-zA-Z][a-zA-Z\s\(\)\./,'-]{1,28}?)\s*;\s*[^\d\n]{1,35}\s+\d{1,3}\s+([^\n\r]+)",
        re.MULTILINE,
    )
    for m in row_rx.finditer(sw_no_hdr):
        orm_sent = re.sub(r"\s+", " ", m.group(1)).strip()
        # Drop any leftover Latin/digit prefix from previous item wrap
        orm_sent = re.sub(r"^.*?\d+\s+[\u0600-\u06FF\u0750-\u077F]+\s+", "", orm_sent).strip()
        en_key = re.sub(r"\([^)]*\)", "", m.group(2)).strip().lower()
        orm_hw = re.sub(r"\s+", " ", m.group(3)).strip()
        if len(orm_sent) < 6 or not ARB_WORD_RX.search(orm_sent):
            continue
        en_tokens = {canonical_en_lemma(w) for w in re.findall(r"[a-zA-Z]{2,}", en_key)}
        arb_tokens = {normalize_arabic(w) for w in ARB_WORD_RX.findall(orm_sent + " " + orm_hw) if len(w) > 1}
        entries.append({
            "en_tokens": en_tokens,
            "arb_tokens": arb_tokens,
            "hw_norm": normalize_arabic(orm_hw),
            "text": f"- [Swadesh / {en_key} ({orm_hw})]: {orm_sent}",
        })
    return entries


def _extract_compact_kb(full_kb: str) -> Tuple[str, List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Assemble compact (~18KB) authentic grammar from Module 1, Verb Book p.1-3,
    Primer 2 Gender (p.36-39), Pronouns/Possession (p.45-50), and Verbs (p.86-89),
    plus ATTESTED_NATIVE_EXEMPLARS. Index remaining pages and Swadesh sentences separately.
    """
    module1 = _slice_between(full_kb, "## Module 1:", "### Module 2:")
    vb_core = _slice_between(full_kb, "## PART VIII:", "Category-B: Ormuri Verb Infinitive ending with aek")
    p2_gender = _slice_between(full_kb, "### Primer 2 — Page 36", "### Primer 2 — Page 40")
    p2_pronouns = _slice_between(full_kb, "### Primer 2 — Page 45", "### Primer 2 — Page 51")
    p2_verbs = _slice_between(full_kb, "### Primer 2 — Page 86", "### Primer 2 — Page 90")

    compact_parts = [
        p for p in [
            module1,
            vb_core,
            "## Grammar Highlights from Rozi Khan Burki's Ormuri Primer 2\n"
            + "\n\n".join(x for x in [
                _slice_between(full_kb, "### Primer 2 — Page 24", "### Primer 2 — Page 28"),
                p2_gender,
                p2_pronouns,
                _slice_between(full_kb, "### Primer 2 — Page 63", "### Primer 2 — Page 65"),
                p2_verbs,
            ] if x),
            ATTESTED_NATIVE_EXEMPLARS,
        ] if p
    ]
    compact_grammar = "\n\n---\n\n".join(compact_parts)

    # Parse Primer 2 p.90-108 Swadesh sentences into attested native examples
    swadesh_block = _slice_between(full_kb, "### Primer 2 — Page 90", "### Primer 2 — Page 109")
    swadesh_examples = _parse_swadesh_entries(swadesh_block) if swadesh_block else []

    # Index Category-B verbs + remaining Primer 2 pages (excluding already-included grammar & Swadesh)
    ref_chunks: List[Dict[str, Any]] = []
    cat_b_idx = full_kb.find("Category-B: Ormuri Verb Infinitive ending with aek")
    p9_idx = full_kb.find("## PART IX:")
    sections_to_index = []
    if cat_b_idx != -1 and p9_idx != -1:
        sections_to_index.append(full_kb[cat_b_idx:p9_idx])
    p2_colors_pre = _slice_between(full_kb, "### Primer 2 — Page 22", "### Primer 2 — Page 24")
    p2_plurals_tail = _slice_between(full_kb, "### Primer 2 — Page 28", "### Primer 2 — Page 36")
    p2_vocab = _slice_between(full_kb, "### Primer 2 — Page 51", "### Primer 2 — Page 63")
    p2_vocab_tail = _slice_between(full_kb, "### Primer 2 — Page 65", "### Primer 2 — Page 86")
    sections_to_index.extend([p2_colors_pre, p2_plurals_tail, p2_vocab, p2_vocab_tail])

    for block in sections_to_index:
        for line in block.splitlines():
            line_s = line.strip()
            if len(line_s) < 8 or line_s.startswith("### ") or line_s.isdigit():
                continue
            lat_words = set(re.findall(r"[a-zA-Z]{2,}", line_s.lower()))
            lemmas: Set[str] = set()
            for w in lat_words:
                lemmas.update(lemmatize_en(w))
            arb_words = {normalize_arabic(w) for w in ARB_WORD_RX.findall(line_s) if len(w) > 1}
            if lemmas or arb_words:
                ref_chunks.append({
                    "text": line_s,
                    "en": lemmas,
                    "arb": arb_words,
                })

    return compact_grammar, ref_chunks, swadesh_examples


class OrmuriRAGOptimizer:
    def __init__(self, kb_path: str, lexicon_path: str):
        self.kb_path = kb_path
        self.lexicon_path = lexicon_path
        self.core_grammar = ""
        self.reference_chunks: List[Dict[str, Any]] = []
        self.native_examples: List[Dict[str, Any]] = []
        self.lexicon_data: List[Dict[str, Any]] = []
        self.lexicon_index: List[Dict[str, Any]] = []
        self.headword_index: Dict[str, Dict[str, Any]] = {}
        self.seed_entries: List[Dict[str, Any]] = []

        self._initialize()

    def _initialize(self):
        swadesh_examples: List[Dict[str, Any]] = []

        # 1. Load & Pre-Index Lexicon Database
        if os.path.exists(self.lexicon_path):
            with open(self.lexicon_path, "r", encoding="utf-8") as f:
                self.lexicon_data = json.load(f)

            for item in self.lexicon_data:
                hw = item.get("headword", item.get("word", "")).strip()
                if not hw:
                    continue
                hw_norm = normalize_arabic(hw)
                if hw not in self.headword_index:
                    self.headword_index[hw] = item

                meaning = item.get("meaning", "").strip()
                gloss_head = meaning.split("[", 1)[0]
                gloss_tail = meaning.split("[", 1)[1] if "[" in meaning else ""

                ur_gloss = [
                    normalize_arabic(t)
                    for t in ARB_WORD_RX.findall(gloss_head)
                    if len(t) > 1
                ]
                raw_en = re.findall(r"[a-zA-Z]+", gloss_head.lower())
                en_gloss = [w for w in raw_en if w not in POS_PREFIX_TOKENS and len(w) > 1]
                en_core = [w for w in en_gloss if w not in {"to", "a", "an", "the", "of"}]
                en_first = set(lemmatize_en(en_core[0])) if en_core else set()
                en_gloss_lemmas: Set[str] = set()
                for w in en_gloss:
                    en_gloss_lemmas.update(lemmatize_en(w))

                en_top3 = set()
                for w in en_core[:3]:
                    en_top3.update(lemmatize_en(w))
                en_top8 = set()
                for w in en_gloss[:8]:
                    en_top8.update(lemmatize_en(w))

                ex_tokens: Set[str] = {canonical_en_lemma(w) for w in re.findall(r"[a-zA-Z]{2,}", gloss_tail)}
                ex_tokens.update(normalize_arabic(w) for w in ARB_WORD_RX.findall(gloss_tail) if len(w) > 1)

                self.lexicon_index.append({
                    "item": item,
                    "hw": hw,
                    "hw_norm": hw_norm,
                    "hw_parts": hw_norm.split(),
                    "ipa_lower": item.get("ipa", "").strip().lower(),
                    "pos_lower": item.get("pos", "").strip().lower(),
                    "ur_first": set(ur_gloss[:1]),
                    "ur_top3": set(ur_gloss[:3]),
                    "ur_top8": set(ur_gloss[:8]),
                    "ur_all": set(ur_gloss),
                    "en_list": en_gloss,
                    "en_first": en_first,
                    "en_top3": en_top3,
                    "en_top8": en_top8,
                    "en_all": en_gloss_lemmas,
                    "example_tokens": ex_tokens,
                    "has_example": ("[" in meaning and "]" in meaning),
                    "is_proper_place": any(m in meaning.lower() for m in _PROPER_PLACE_MARKERS),
                })

                # Index bilingual [...] native example entries for Module 5
                if "[" in meaning and "]" in meaning:
                    meaning_clean = re.sub(r"\s+", " ", meaning).strip()
                    ex_en = en_gloss_lemmas | {
                        canonical_en_lemma(w) for w in re.findall(r"[a-zA-Z]{2,}", gloss_tail)
                        if canonical_en_lemma(w) not in ALL_STOP_WORDS
                    }
                    ex_arb = set(ur_gloss) | {hw_norm} | {
                        normalize_arabic(w) for w in ARB_WORD_RX.findall(gloss_tail) if len(w) > 1
                    }
                    self.native_examples.append({
                        "en_tokens": ex_en,
                        "arb_tokens": ex_arb,
                        "hw_norm": hw_norm,
                        "text": f"- [{hw} ({item.get('pos', '')})]: {meaning_clean[:260]}",
                    })

            # Exact-first seed selection so homographs never collide
            seen_seed_ids = set()
            for target_hw in CORE_SEED_HEADWORDS:
                exact_matches = [
                    item for item in self.lexicon_data
                    if item.get("headword", "").strip() == target_hw
                ]
                if not exact_matches:
                    t_norm = normalize_arabic(target_hw)
                    exact_matches = [
                        item for item in self.lexicon_data
                        if normalize_arabic(item.get("headword", "")) == t_norm
                    ]
                if target_hw == "سُو":
                    exact_matches.sort(key=lambda x: 0 if "particle" in x.get("pos", "").lower() else 1)
                for match in exact_matches:
                    uid = (match.get("headword", ""), match.get("pos", ""), match.get("ipa", ""))
                    if uid not in seen_seed_ids:
                        seen_seed_ids.add(uid)
                        self.seed_entries.append(match)
                        if target_hw not in ("نر", "او", "آ", "چیو", "غؤس"):
                            break

        # 2. Extract Compact Verified Grammar & Index Verb/Primer Reference Chunks + Swadesh
        if os.path.exists(self.kb_path):
            with open(self.kb_path, "r", encoding="utf-8") as f:
                full_kb = f.read()

            split_idx = full_kb.find("## Module 6: The Complete Unabridged Ormuri Lexicon")
            pre_lexicon = full_kb[:split_idx].strip() if split_idx != -1 else full_kb.strip()
            self.core_grammar, self.reference_chunks, swadesh_examples = _extract_compact_kb(pre_lexicon)
            self.native_examples.extend(swadesh_examples)

        print(f"[RAG-OPTIMIZER] Loaded Compact Grammar: {len(self.core_grammar)} chars (~{len(self.core_grammar.split())} words) | Ref Chunks: {len(self.reference_chunks)}")
        print(f"[RAG-OPTIMIZER] Seed Lexicon: {len(self.seed_entries)} words | Native Examples: {len(self.native_examples)} | Full Index: {len(self.lexicon_data)} words")

    def extract_keywords(self, query: str) -> List[str]:
        """Extract clean, deduplicated, lemmatized keywords from text in English, Urdu, or Pashto."""
        clean = ARABIC_PUNCT_RE.sub(" ", query.lower())
        clean = re.sub(rf"[^\w\s{ARB_CHAR_CLASS}]", " ", clean)
        tokens = [t.strip() for t in clean.split() if len(t.strip()) > 1]
        seen: Set[str] = set()
        keywords: List[str] = []
        for t in tokens:
            if re.match(r"^[a-z]+$", t):
                lemma = canonical_en_lemma(t)
                if t in ALL_STOP_WORDS or lemma in ALL_STOP_WORDS or len(lemma) < 2:
                    continue
                if lemma not in seen:
                    seen.add(lemma)
                    keywords.append(lemma)
            else:
                t_norm = normalize_arabic(t) if ARB_WORD_RX.search(t) else t
                if not t_norm or len(t_norm) < 2 or t in ALL_STOP_WORDS or t_norm in ALL_STOP_WORDS:
                    continue
                if t_norm not in seen:
                    seen.add(t_norm)
                    keywords.append(t_norm)
        if not keywords:
            for t in tokens:
                if len(t) > 2 and t not in seen:
                    seen.add(t)
                    keywords.append(t)
        return keywords

    def extract_search_terms(self, user_prompt: str, grounding_text: str = "") -> Tuple[List[str], List[str]]:
        """
        Separate user prompt + Stage-1 KEYWORDS into primary terms (1.5x weight)
        and Stage-1 TARGET_SENTENCES into secondary terms (1.0x weight).
        """
        primary_sources = [user_prompt]
        secondary_sources = []

        if grounding_text and grounding_text.strip() != user_prompt.strip():
            kw_match = re.search(r"KEYWORDS:\s*(.+)", grounding_text, re.IGNORECASE)
            sent_match = re.search(
                r"TARGET_SENTENCES:\s*(.*?)(?=\nKEYWORDS:|\Z)",
                grounding_text,
                re.DOTALL | re.IGNORECASE,
            )
            if kw_match:
                primary_sources.append(kw_match.group(1))
            if sent_match:
                secondary_sources.append(sent_match.group(1))
            if not kw_match and not sent_match:
                secondary_sources.append(grounding_text)

        primary = self.extract_keywords(" ".join(primary_sources))
        primary_set = set(primary)
        secondary = [w for w in self.extract_keywords(" ".join(secondary_sources)) if w not in primary_set]
        return primary, secondary

    def _retrieve_reference_lines(self, all_keywords: List[str], max_lines: int = 8) -> List[str]:
        """Pull matching Category-B verb or Primer 2 lines dynamically when relevant."""
        if not self.reference_chunks or not all_keywords:
            return []
        kw_set = set(all_keywords)
        scored: List[Tuple[int, str]] = []
        for ch in self.reference_chunks:
            hits = len(kw_set & ch["en"]) + 2 * len(kw_set & ch["arb"])
            if hits > 0:
                scored.append((hits, ch["text"]))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [t for _, t in scored[:max_lines]]

    def retrieve_native_examples(
        self,
        primary_kws: List[str],
        secondary_kws: List[str],
        expanded_arb: Set[str],
        max_examples: int = 10,
    ) -> List[str]:
        """Retrieve the highest-relevance attested native bilingual sentences for this prompt."""
        if not self.native_examples:
            return []
        p_set = set(primary_kws)
        s_set = set(secondary_kws)
        scored: List[Tuple[int, str]] = []
        for ex in self.native_examples:
            score = 0
            score += 12 * len(p_set & ex["en_tokens"])
            score += 12 * len(p_set & ex["arb_tokens"])
            score += 6 * len(s_set & ex["en_tokens"])
            score += 6 * len(s_set & ex["arb_tokens"])
            if ex["hw_norm"] in expanded_arb:
                score += 15
            elif ex["arb_tokens"] & expanded_arb:
                score += 6
            if score > 0:
                scored.append((score, ex["text"]))
        scored.sort(key=lambda x: x[0], reverse=True)
        seen_texts: Set[str] = set()
        out: List[str] = []
        for _, txt in scored:
            if txt not in seen_texts:
                seen_texts.add(txt)
                out.append(txt)
                if len(out) >= max_examples:
                    break
        return out

    def retrieve_relevant_lexicon(
        self,
        query: str,
        max_results: int = 60,
        grounding_text: str = "",
    ) -> Tuple[List[str], List[Dict[str, Any]]]:
        """
        Fast weighted keyword retrieval against 6,657 pre-indexed entries in <5ms.
        Deduplicates terms, lemmatizes English glosses, and separates primary gloss
        from bracketed examples so root words always outrank derived compounds.
        """
        primary_kws, secondary_kws = self.extract_search_terms(query, grounding_text)
        all_kws = primary_kws + secondary_kws
        if not all_kws:
            return [], self.seed_entries[:max_results]

        expanded_arb: Set[str] = set()
        for kw in all_kws:
            if kw in SEMANTIC_CLUSTERS:
                for ck in SEMANTIC_CLUSTERS[kw]:
                    expanded_arb.add(normalize_arabic(ck))

        weighted_kws: List[Tuple[str, float]] = (
            [(kw, 1.5) for kw in primary_kws] + [(kw, 1.0) for kw in secondary_kws]
        )

        scored: List[Tuple[float, Dict[str, Any]]] = []
        for idx_entry in self.lexicon_index:
            hw_norm = idx_entry["hw_norm"]
            hw_parts = idx_entry["hw_parts"]
            ipa_lower = idx_entry["ipa_lower"]
            score = 0.0

            for kw, wgt in weighted_kws:
                if kw == hw_norm:
                    score += 1200 * wgt
                elif kw in hw_parts:
                    score += 320 * wgt
                elif len(kw) >= 3 and kw in hw_norm:
                    score += 70 * wgt

                if kw == ipa_lower:
                    score += 300 * wgt

                if kw in idx_entry["en_first"]:
                    score += 1100 * wgt
                elif kw in idx_entry["en_top3"]:
                    score += 650 * wgt
                elif kw in idx_entry["en_top8"]:
                    score += 240 * wgt
                elif kw in idx_entry["en_all"]:
                    score += 90 * wgt

                if kw in idx_entry["ur_first"]:
                    score += 1100 * wgt
                elif kw in idx_entry["ur_top3"]:
                    score += 650 * wgt
                elif kw in idx_entry["ur_top8"]:
                    score += 240 * wgt
                elif kw in idx_entry["ur_all"]:
                    score += 90 * wgt

                if kw in idx_entry["example_tokens"]:
                    score += 25 * wgt

                if kw in idx_entry["en_all"]:
                    en_list = idx_entry["en_list"]
                    if any(dw in en_list and dw not in all_kws for dw in DERIVATIVE_PENALTY_WORDS):
                        score -= 450

            if hw_norm in expanded_arb:
                score += 900
            elif any(p in expanded_arb for p in hw_parts):
                score += 320

            if idx_entry["is_proper_place"] and not (set(all_kws) & _GEO_QUERY_TERMS):
                score -= 600

            if score > 0:
                if len(hw_parts) == 1 and len(hw_norm) <= 7:
                    score += 80
                if idx_entry["has_example"]:
                    score += 50
                scored.append((score, idx_entry["item"]))

        scored.sort(key=lambda x: x[0], reverse=True)

        results: List[Dict[str, Any]] = []
        seen_entries: Set[Tuple[str, str, str]] = set()
        for _, item in scored:
            uid = (item.get("headword", ""), item.get("pos", ""), item.get("ipa", ""))
            if uid not in seen_entries:
                seen_entries.add(uid)
                results.append(item)
                if len(results) >= max_results:
                    break

        seed_added = 0
        for seed_item in self.seed_entries:
            uid = (seed_item.get("headword", ""), seed_item.get("pos", ""), seed_item.get("ipa", ""))
            if uid not in seen_entries:
                seen_entries.add(uid)
                results.append(seed_item)
                seed_added += 1
                if seed_added >= 25 or len(results) >= (max_results + 25):
                    break

        return all_kws, results

    def format_lexicon_markdown(self, items: List[Dict[str, Any]]) -> str:
        """Format retrieved items into dense, high-context markdown lines for Gemini."""
        lines = []
        for item in items:
            hw = item.get("headword", "")
            ipa = item.get("ipa", "")
            pos = item.get("pos", "")
            meaning = item.get("meaning", "").replace("\n", " ").strip()
            meaning = re.sub(r"\s+", " ", meaning)
            lines.append(f"- {hw} [{ipa}] ({pos}): {meaning}")
        return "\n".join(lines)

    def build_optimized_context(
        self,
        user_prompt: str,
        max_lexicon_entries: int = 60,
        grounding_text: str = "",
    ) -> Tuple[str, List[str], int]:
        """
        Assemble the optimized context (~32-38KB):
        Core Function Matrix + Compact Primer 2 Grammar + Attested Native Examples +
        Matched Reference Lines + Targeted Lexicon.
        Returns: (optimized_context, keywords, vocab_count)
        """
        primary_kws, secondary_kws = self.extract_search_terms(user_prompt, grounding_text)
        all_kws = primary_kws + secondary_kws
        expanded_arb: Set[str] = set()
        for kw in all_kws:
            if kw in SEMANTIC_CLUSTERS:
                for ck in SEMANTIC_CLUSTERS[kw]:
                    expanded_arb.add(normalize_arabic(ck))

        keywords, relevant_items = self.retrieve_relevant_lexicon(
            user_prompt,
            max_results=max_lexicon_entries,
            grounding_text=grounding_text,
        )
        lexicon_md = self.format_lexicon_markdown(relevant_items)
        native_ex_lines = self.retrieve_native_examples(primary_kws, secondary_kws, expanded_arb, max_examples=12)
        ref_lines = self._retrieve_reference_lines(keywords, max_lines=8)

        parts = [CORE_FUNCTION_WORD_MATRIX, self.core_grammar]
        if native_ex_lines:
            parts.append(
                "## Module 5: ATTESTED NATIVE KANIGURAM EXAMPLE SENTENCES (Adapt Directly — Do Not Invent Fake Grammar!)\n"
                + "\n".join(native_ex_lines)
            )
        if ref_lines:
            parts.append(
                "## Matched Verb Book / Primer 2 Reference Lines\n"
                + "\n".join(f"- {ln}" for ln in ref_lines)
            )
        parts.append(
            f"## Module 6: TARGETED RELEVANT LEXICON (Dynamically Retrieved for Prompt)\n"
            f"<!-- {len(relevant_items)} verified lexical entries retrieved for: {', '.join(keywords[:20])} -->\n\n"
            f"{lexicon_md}\n"
        )

        optimized_kb = "\n\n---\n\n".join(parts)
        return optimized_kb, keywords, len(relevant_items)
