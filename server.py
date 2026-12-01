"""
server.py
Lightweight, multithreaded backend server for the Ormuri AI Playground.
Serves static frontend files and exposes API endpoints for prompt generation,
scratchpad extraction, lexicon lookup, and system status.
"""

import os
import sys
import json
import re
import urllib.parse
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from typing import Dict, Any

# Force UTF-8 and immediate line buffering on Windows
try:
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    sys.stderr.reconfigure(encoding='utf-8', line_buffering=True)
except Exception:
    pass

from generate_ormuri import (
    load_knowledge_base,
    get_or_create_cache,
    generate_ormuri,
    generate_ormuri_stream,
    generate_english_grounding,
    DEFAULT_API_KEY,
    MODEL_NAME,
    KEY_POOL
)
from rag_optimizer import OrmuriRAGOptimizer
from google import genai

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")
CORE_KB_PATH = os.path.join(BASE_DIR, "ormuri_core_kb.md")
KB_PATH = CORE_KB_PATH if os.path.exists(CORE_KB_PATH) else os.path.join(BASE_DIR, "ormuri_knowledge_base.md")
LEXICON_PATH = os.path.join(BASE_DIR, "lexicon.json")

PORT = int(os.environ.get("PORT", 8080))

# Preload resources
print("[*] Initializing Ormuri AI Playground Server...")
KB_CONTENT = load_knowledge_base(KB_PATH)

print("[*] Loading Lexicon Database...")
LEXICON_DATA = []
if os.path.exists(LEXICON_PATH):
    with open(LEXICON_PATH, "r", encoding="utf-8") as f:
        LEXICON_DATA = json.load(f)
print(f"[OK] Loaded {len(LEXICON_DATA)} lexicon entries.")

print("[*] Initializing Dynamic RAG Optimizer & Lexicon Index...")
RAG_OPTIMIZER = OrmuriRAGOptimizer(KB_PATH, LEXICON_PATH)

# Initialize GenAI Client using Key Pool (failsafe if no API key is yet configured in Render)
CLIENT = None
ACTIVE_KEY = None
KEY_IDX = -1
CACHE_NAME = None

if KEY_POOL.has_keys():
    try:
        CLIENT, ACTIVE_KEY, KEY_IDX = KEY_POOL.get_client()
        print(f"[*] Initialized GenAI Client with Key #{KEY_IDX + 1} of {len(KEY_POOL.keys)}.", flush=True)
        if os.environ.get("ENABLE_CONTEXT_CACHE", "").lower() == "true":
            CACHE_NAME = get_or_create_cache(CLIENT, KB_CONTENT, model_name=MODEL_NAME)
        else:
            CACHE_NAME = None
            print("[INFO] Startup Context Cache skipped; Dynamic RAG active.", flush=True)
    except Exception as exc:
        print(f"[WARNING] Could not initialize Gemini client at startup: {exc}", flush=True)
else:
    print("[WARNING] No Gemini API key detected in environment.", flush=True)
    print("          Server will start and serve frontend, corpus archive, and lexicon.", flush=True)
    print("          To enable generation, configure GEMINI_API_KEY in Render Environment Variables.", flush=True)


def clean_section(text: str) -> str:
    """Clean markdown artifacts, dividers, and trailing delimiters from extracted section."""
    if not text:
        return ""
    # Strip leading/trailing horizontal rules (---, ___, ***)
    text = re.sub(r'^\s*[-=_*]{3,}\s*', '', text)
    text = re.sub(r'\s*[-=_*]{3,}\s*$', '', text)
    # Strip any leading heading line left inside section
    text = re.sub(r'^\s*#{1,4}\s+[^\n]+\n+', '', text)
    return text.strip()


def _classify_top_heading(heading_text: str) -> str:
    """Classify a candidate top-level heading into 'ormuri', 'roman', 'translation', or ''."""
    h = heading_text.lower().strip()
    is_roman = any(k in h for k in ("phonetic", "roman", "ipa", "transliterat"))
    is_trans = any(k in h for k in (
        "translat", "meaning", "notes", "gloss", "explanation", "breakdown",
        "analysis", "answer", "summary", "ترجمہ", "ترجمه", "معنی",
        "تشریح", "وضاحت", "ژباړه", "معنا", "توضیحات"
    ))
    is_ormuri = any(k in h for k in (
        "polished", "ormuri", "bargista", "perso-arabic",
        "اُرموړی", "ارموڑی", "اُرمَڑی", "بارګسته", "ورمړو"
    ))
    if is_roman and not is_trans:
        return "roman"
    if is_trans:
        return "translation"
    if is_ormuri and not is_roman and not is_trans:
        return "ormuri"
    return ""


def parse_ormuri_output(raw_text: str) -> Dict[str, Any]:
    """Parse output into scratchpad, ormuri text, romanization, and translation reliably."""
    scratchpad = ""
    heading_guard = (
        r"(?:#{1,4}\s+|\*{2,3}\s*)(?:Polished|Ormuri|Bargista|Phonetic|Roman|"
        r"Translation|Meaning|Notes|Urdu|Pashto|English|ترجمہ|ژباړه)"
    )

    closed_sp = re.search(
        r"<morphological_scratchpad>(.*?)</morphological_scratchpad>",
        raw_text,
        re.DOTALL | re.IGNORECASE,
    )
    if closed_sp:
        scratchpad = closed_sp.group(1).strip()
        content_after = (raw_text[:closed_sp.start()] + "\n" + raw_text[closed_sp.end():]).strip()
    else:
        open_sp = re.search(
            rf"<morphological_scratchpad>(.*?)(?=\n\s*{heading_guard})",
            raw_text,
            re.DOTALL | re.IGNORECASE,
        )
        if open_sp:
            scratchpad = open_sp.group(1).strip()
            content_after = raw_text[open_sp.end():].strip()
        elif "<morphological_scratchpad>" in raw_text.lower():
            idx_sp = raw_text.lower().find("<morphological_scratchpad>")
            scratchpad = raw_text[idx_sp + len("<morphological_scratchpad>"):].strip()
            content_after = raw_text[:idx_sp].strip()
        else:
            content_after = raw_text.strip()

    content_after = re.sub(r"^```(?:markdown)?\s*", "", content_after).strip()
    content_after = re.sub(r"\s*```$", "", content_after).strip()

    # Unified Top-Level Section Splitter (line-based state machine)
    header_rx = re.compile(
        r"^(?:\s*(#{1,4})\s+(.+?)\s*|\s*(?:\d+[\.\)]\s*)?\*{2,3}\s*([^*\n]{3,90}?)\s*\*{2,3}:?\s*)$",
        re.MULTILINE,
    )

    sections: Dict[str, str] = {"ormuri": "", "roman": "", "translation": ""}
    matched_headers = []
    seen_kinds = set()
    for m in header_rx.finditer(content_after):
        heading_label = (m.group(2) or m.group(3) or "").strip()
        sec_kind = _classify_top_heading(heading_label)
        if sec_kind and sec_kind not in seen_kinds:
            matched_headers.append((sec_kind, m.start(), m.end()))
            seen_kinds.add(sec_kind)
            if sec_kind == "translation":
                break

    for idx_h, (sec_kind, _, body_start) in enumerate(matched_headers):
        body_end = matched_headers[idx_h + 1][1] if idx_h + 1 < len(matched_headers) else len(content_after)
        chunk = clean_section(content_after[body_start:body_end])
        if chunk:
            sections[sec_kind] = f"{sections[sec_kind]}\n\n{chunk}".strip() if sections[sec_kind] else chunk

    ormuri_text = sections["ormuri"]
    romanization = sections["roman"]
    translation = sections["translation"]

    # Guard against heading bleed
    if translation and re.match(r"^\s*#{0,4}\s*Polished\s*Ormuri", translation, re.IGNORECASE):
        translation = ""

    # Ordered Positional Guarantee: split divider-separated tail under Romanization if Translation wasn't headed
    if romanization and not translation:
        split_div = re.search(r"\n\s*[-=_*]{3,}\s*\n+", romanization)
        if split_div:
            tail_after_div = clean_section(romanization[split_div.end():])
            if tail_after_div and not re.match(r"^\s*#{0,4}\s*Polished\s*Ormuri", tail_after_div, re.IGNORECASE):
                romanization = clean_section(romanization[:split_div.start()])
                translation = tail_after_div

    # Non-Duplicating Paragraph Fallback for any missing slot
    if not (ormuri_text and romanization and translation) and content_after:
        existing_norm_parts = [
            re.sub(r"\s+", " ", s).strip()
            for s in (ormuri_text, romanization, translation)
            if s
        ]

        def _is_already_captured(para: str) -> bool:
            p_norm = re.sub(r"\s+", " ", para).strip()
            return any(p_norm and (p_norm in ex or ex in p_norm) for ex in existing_norm_parts)

        raw_paragraphs = [p.strip() for p in content_after.split("\n\n") if p.strip()]
        trans_paragraphs = []
        for p in raw_paragraphs:
            if re.match(r"^(?:#{1,4}\s+.*|[-=_*]{3,})$", p):
                continue
            cleaned_p = clean_section(p)
            if not cleaned_p or re.match(r"^Polished\s*Ormuri", cleaned_p, re.IGNORECASE):
                continue
            if _is_already_captured(cleaned_p):
                continue

            arb_chars = len(re.findall(r"[\u0600-\u06FF]", cleaned_p))
            lat_chars = len(re.findall(r"[A-Za-z]", cleaned_p))

            if arb_chars > lat_chars and arb_chars >= 3 and not ormuri_text:
                ormuri_text = cleaned_p
                existing_norm_parts.append(re.sub(r"\s+", " ", cleaned_p).strip())
            elif lat_chars > arb_chars and not romanization:
                has_ipa = any(c in cleaned_p for c in "əʌɪʊšžřɕʑčǰāēīōūḍṭṇṛɡɣʂʐ")
                if has_ipa or not ormuri_text:
                    romanization = cleaned_p
                    existing_norm_parts.append(re.sub(r"\s+", " ", cleaned_p).strip())
                else:
                    trans_paragraphs.append(cleaned_p)
            else:
                trans_paragraphs.append(cleaned_p)

        if not translation and trans_paragraphs:
            translation = clean_section("\n\n".join(trans_paragraphs))

    return {
        "scratchpad": scratchpad.strip(),
        "ormuri_text": ormuri_text.strip(),
        "romanization": romanization.strip(),
        "translation": translation.strip(),
        "raw_text": raw_text.strip(),
    }


def build_mode_prompt(prompt: str, mode: str, prompt_lang: str) -> tuple[str, str]:
    ps_chars = sum(prompt.count(c) for c in ['ښ', 'ږ', 'ڼ', 'ۍ', 'ې', 'څ', 'ځ'])
    ps_words = sum(1 for w in ['څنګه', 'ولې', 'پښتو', 'کې', 'سره', 'ژبه', 'زده', 'کړ', 'دا'] if w in prompt)
    ps_score = ps_chars * 2 + ps_words * 3

    ur_chars = sum(prompt.count(c) for c in ['ٹ', 'ڈ', 'ڑ', 'ں', 'ے', 'ہ', 'ھ'])
    ur_words = sum(1 for w in ['کیا', 'ہے', 'ہیں', 'تھا', 'تھی', 'میں', 'اردو', 'بتائیں', 'سکھائیں', 'کیوں', 'اور', 'کے', 'کی', 'کو', 'بارے'] if w in prompt)
    ur_score = ur_chars * 2 + ur_words * 3

    detected_lang = prompt_lang
    if detected_lang not in ["ur", "ps", "en"] or (detected_lang == "ps" and ps_score == 0 and ur_score > 0):
        if ur_score > ps_score and ur_score > 0:
            detected_lang = "ur"
        elif ps_score > ur_score and ps_score > 0:
            detected_lang = "ps"
        else:
            arb = len(re.findall(r'[\u0600-\u06FF]', prompt))
            lat = len(re.findall(r'[A-Za-z]', prompt))
            detected_lang = "ur" if arb > lat else "en"

    mode_directives = {
        "qa_general": (
            "MODE: DIRECT QUESTION ANSWERING & TRANSLATION.\n"
            "- If STAGE 1 indicates QUERY_TYPE: VOCABULARY, list ONLY the exact verified Ormuri headword(s) on Line 1, then follow with 1–2 authentic daily-life Ormuri sentences directly adapted from Module 5 ('ATTESTED NATIVE KANIGURAM EXAMPLE SENTENCES') or Module 6 '[...]' examples.\n"
            "- NEVER write circular tautologies ('The name of X is X', 'In Ormuri X is called X') or echo the user's question back in Ormuri.\n"
            "- NEVER falsely equate a broad category word or a proper place name (e.g. `نانو`) with a missing dictionary headword; if Module 6 has no exact entry for a target word, disclose that honestly in '### Translation & Notes' and clearly label the closest general term.\n"
            "- If STAGE 1 indicates QUERY_TYPE: CONVERSATION (e.g. greetings), output genuine spoken Kaniguram greeting lines ('ستِړمک بيې، په خېر سره!', 'څال هې؟ ا طبیعتت څخل هۀ؟', 'سِرم!').\n"
            "- Strictly obey Module 0 verb conjugations (`بُو` + finite present vs `بُو` + infinitive past continuous; true imperatives like `وَر`/`چیو`/`زئ`; oblique pronouns `کُومُن کی`/`اِر دی`; 2P `بُو`; split ergativity with object agreement; NEVER 'بُو + <VN> + هۀ').\n"
            "- Keep all grammatical explanations, glosses, and answers inside '### Translation & Notes' (never inside the Ormuri section)."
        ),
        "qa_context": (
            "MODE: CORPUS & HISTORICAL CONTEXT Q/A.\n"
            "- Ground your answer strictly in the verified Kaniguram dictionary entries, Verb Book paradigms, and historical Ormuri sources in your context.\n"
            "- Present relevant Ormuri words/sentences in '### Polished Ormuri (Bargista / اُرموړی) Text' and provide citations and analysis in '### Translation & Notes'."
        ),
        "teach": (
            "MODE: STRUCTURED ORMURI LANGUAGE LESSON.\n"
            "- Present the exact target vocabulary and 2–4 practice sentences directly matching the lesson topic in '### Polished Ormuri (Bargista / اُرموړی) Text'.\n"
            "- Match 1-to-1 Romanization, then break down vocabulary, grammar rules, and usage tips in '### Translation & Notes'."
        ),
        "story": (
            "MODE: SHORT COHERENT STORY.\n"
            "- Compose a clear, cohesive 1–2 paragraph traditional story directly addressing the user's prompt using ONLY verified Ormuri vocabulary.\n"
            "- Match 1-to-1 Romanization and provide a complete sentence-by-sentence translation in '### Translation & Notes'."
        ),
        "dialogue": (
            "MODE: NATURAL CONVERSATIONAL DIALOGUE.\n"
            "- Write a realistic 4–6 line native Ormuri dialogue directly on the requested topic using verified daily vocabulary.\n"
            "- Match 1-to-1 Romanization and translate every dialogue line in '### Translation & Notes'."
        ),
        "grammar_check": (
            "MODE: MORPHOLOGICAL & ERGATIVE GRAMMAR ANALYSIS.\n"
            "- Provide the corrected, grammatically verified Ormuri sentence(s) (strictly checking TAM markers, split ergativity, object-verb agreement, and clitics) and explain each grammatical rule in '### Translation & Notes'."
        ),
    }
    norm_mode = "qa_general" if mode in ("qa", "free", "general", "learn", "") else mode
    directive = mode_directives.get(norm_mode, f"MODE: {mode}")

    if detected_lang == "ur":
        lang_req = "TARGET LANGUAGE REQUIREMENT: Write the ENTIRE '### Translation & Notes' section (translations, explanations, and vocabulary notes) in URDU (اردو). Do NOT skip it or fall back to English prose."
    elif detected_lang == "ps":
        lang_req = "TARGET LANGUAGE REQUIREMENT: Write the ENTIRE '### Translation & Notes' section (translations, explanations, and vocabulary notes) in PASHTO (پښتو). Do NOT skip it or fall back to English prose."
    else:
        lang_req = "TARGET LANGUAGE REQUIREMENT: Write the ENTIRE '### Translation & Notes' section (translations, glosses, and grammatical notes) in clear English."

    full_prompt = (
        f"{directive}\n\n"
        f"USER REQUEST: {prompt}\n\n"
        f"{lang_req}\n"
        f"REMINDER: First output a concise `<morphological_scratchpad>...</morphological_scratchpad>`, then ALWAYS emit all three sections with these exact headings in order:\n"
        f"1. `### Polished Ormuri (Bargista / اُرموړی) Text`\n"
        f"2. `### Phonetic Romanization`\n"
        f"3. `### Translation & Notes`"
    )
    return full_prompt, detected_lang


class PlaygroundHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=FRONTEND_DIR, **kwargs)

    def end_headers(self):
        if self.path.startswith("/sw.js"):
            self.send_header("Service-Worker-Allowed", "/")
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        elif self.path.startswith("/manifest.json"):
            self.send_header("Content-Type", "application/manifest+json")
        else:
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
        super().end_headers()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/api/status":
            self.send_json({
                "status": "online",
                "model": MODEL_NAME,
                "cached": bool(CACHE_NAME),
                "cache_name": CACHE_NAME or "Direct In-Context Learning",
                "kb_characters": len(KB_CONTENT),
                "kb_tokens": int(len(KB_CONTENT.split()) * 1.3),
                "lexicon_entries": len(LEXICON_DATA),
                "active_key_count": len(KEY_POOL.keys)
            })
            return

        elif path == "/api/lexicon":
            search_query = query.get("q", [""])[0].strip().lower()
            pos_filter = query.get("pos", [""])[0].strip().lower()
            try:
                offset = max(0, int(query.get("offset", [0])[0]))
            except (ValueError, TypeError):
                offset = 0
            try:
                limit = int(query.get("limit", [100])[0])
            except (ValueError, TypeError):
                limit = 100

            matched = []
            for item in LEXICON_DATA:
                hw = item.get("headword", item.get("word", ""))
                ipa = item.get("ipa", "")
                meaning = item.get("meaning", item.get("gloss", ""))
                
                # Filter by search query across headword, IPA, and meaning
                if search_query:
                    text_corpus = f"{hw} {ipa} {meaning}".lower()
                    if search_query not in text_corpus:
                        continue
                
                # Filter by Part of Speech
                if pos_filter:
                    if pos_filter not in item.get("pos", "").lower():
                        continue
                
                matched.append({
                    "word": hw,
                    "headword": hw,
                    "ipa": ipa,
                    "pos": item.get("pos", ""),
                    "gloss": meaning,
                    "meaning": meaning
                })

            total_matches = len(matched)
            if limit > 0:
                paged = matched[offset:offset + limit]
            else:
                paged = matched[offset:]

            self.send_json({
                "query": search_query,
                "pos": pos_filter,
                "total_matches": total_matches,
                "offset": offset,
                "limit": limit,
                "has_more": (offset + len(paged)) < total_matches,
                "results": paged
            })
            return

        # Default static file serving
        return super().do_GET()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path in ["/api/generate_stream", "/api/generate"]:
            content_length = int(self.headers.get("Content-Length", 0))
            post_data = self.rfile.read(content_length).decode("utf-8")
            is_stream_request = (parsed.path == "/api/generate_stream")

            try:
                data = json.loads(post_data)
                prompt = data.get("prompt", "").strip()
                temperature = float(data.get("temperature", 0.15))
                mode = data.get("mode", "qa")
                prompt_lang = data.get("prompt_lang", "auto")

                if not prompt:
                    self.send_json({"error": "Prompt cannot be empty"}, status=400)
                    return

                if not KEY_POOL.has_keys():
                    self.send_json({
                        "success": False,
                        "error": "No GEMINI_API_KEY configured in server environment. Please set GEMINI_API_KEY in your Render dashboard under 'Environment Variables'.",
                        "is_quota_limit": False
                    }, status=200)
                    return

                # Build mode-specific directives and language requirements
                full_prompt, detected_lang = build_mode_prompt(prompt, mode, prompt_lang)

                if is_stream_request:
                    # Server-Sent Events (SSE) Streaming Response
                    self.close_connection = True
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache, no-transform")
                    self.send_header("Connection", "close")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                    self.send_header("Access-Control-Allow-Headers", "Content-Type")
                    self.end_headers()

                    # 1. Send Stage 1 Init Event: English Grounding
                    init_plan_data = json.dumps({
                        "stage": "planning",
                        "status": "Formulating English response & semantic grounding...",
                        "mode": mode,
                        "detected_lang": detected_lang
                    }, ensure_ascii=False)
                    self.wfile.write(f"event: init\ndata: {init_plan_data}\n\n".encode("utf-8"))
                    self.wfile.flush()

                    # STAGE 1: Generate concise English conceptual plan & keywords
                    print(f"[STAGE 1] Planning lexical grounding for: '{prompt[:40]}...' (mode={mode}, lang={detected_lang})", flush=True)
                    english_grounding = generate_english_grounding(prompt, mode=mode, prompt_lang=detected_lang)

                    # STAGE 2: Run Dynamic RAG separately weighting prompt/KEYWORDS and target sentences
                    optimized_kb, keywords, vocab_count = RAG_OPTIMIZER.build_optimized_context(
                        prompt, max_lexicon_entries=60, grounding_text=english_grounding
                    )
                    print(f"[STAGE 2] Dynamic RAG retrieved {vocab_count} verified Ormuri words ({len(optimized_kb)}c) for keywords: {keywords[:12]}", flush=True)

                    # 2. Send Stage 2 Init Event: RAG Vocabulary Ready
                    init_rag_data = json.dumps({
                        "stage": "rag_complete",
                        "keywords": keywords[:10],
                        "vocab_count": vocab_count,
                        "mode": mode,
                        "detected_lang": detected_lang
                    }, ensure_ascii=False)
                    self.wfile.write(f"event: init\ndata: {init_rag_data}\n\n".encode("utf-8"))
                    self.wfile.flush()

                    # STAGE 3: Build final generation prompt incorporating concise Stage 1 plan
                    augmented_prompt = (
                        f"{full_prompt}\n\n"
                        f"---\n\n"
                        f"STAGE 1 — PLANNED INTENT & ENGLISH TARGETS:\n"
                        f"{english_grounding}"
                    )

                    accumulated_chunks = []
                    for chunk in generate_ormuri_stream(
                        client=CLIENT,
                        prompt=augmented_prompt,
                        cache_name=CACHE_NAME,
                        kb_content=optimized_kb,
                        model_name=MODEL_NAME,
                        temperature=temperature
                    ):
                        accumulated_chunks.append(chunk)
                        chunk_payload = json.dumps({"text": chunk}, ensure_ascii=False)
                        self.wfile.write(f"event: chunk\ndata: {chunk_payload}\n\n".encode("utf-8"))
                        self.wfile.flush()

                    # 3. Parse accumulated output and emit Done Event
                    full_text = "".join(accumulated_chunks)
                    parsed_output = parse_ormuri_output(full_text)
                    parsed_output["detected_lang"] = detected_lang
                    done_payload = json.dumps({
                        "success": True,
                        "parsed": parsed_output,
                        "prompt": prompt,
                        "mode": mode,
                        "model": MODEL_NAME,
                        "detected_lang": detected_lang,
                        "raw_text": full_text,
                        "rag_vocab_count": vocab_count,
                        "english_grounding": english_grounding
                    }, ensure_ascii=False)
                    self.wfile.write(f"event: done\ndata: {done_payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    return

                else:
                    # Non-Streaming JSON Response (uses English-grounded Dynamic RAG)
                    print(f"[API] Generating non-streaming response ({len(prompt)} chars, mode={mode})...", flush=True)

                    # STAGE 1: English planning
                    print(f"[STAGE 1] Planning lexical grounding for: '{prompt[:40]}...'", flush=True)
                    english_grounding = generate_english_grounding(prompt, mode=mode, prompt_lang=detected_lang)

                    # STAGE 2: Dynamic RAG
                    optimized_kb, keywords, vocab_count = RAG_OPTIMIZER.build_optimized_context(
                        prompt, max_lexicon_entries=60, grounding_text=english_grounding
                    )
                    print(f"[STAGE 2] Dynamic RAG retrieved {vocab_count} verified Ormuri words ({len(optimized_kb)}c) for keywords: {keywords[:12]}", flush=True)

                    # STAGE 3: Final Ormuri generation
                    augmented_prompt = (
                        f"{full_prompt}\n\n"
                        f"---\n\n"
                        f"STAGE 1 — PLANNED INTENT & ENGLISH TARGETS:\n"
                        f"{english_grounding}"
                    )
                    result_text = generate_ormuri(
                        CLIENT,
                        augmented_prompt,
                        cache_name=CACHE_NAME,
                        kb_content=optimized_kb,
                        model_name=MODEL_NAME,
                        temperature=temperature
                    )
                    parsed_output = parse_ormuri_output(result_text)
                    parsed_output["detected_lang"] = detected_lang
                    self.send_json({
                        "success": True,
                        "prompt": prompt,
                        "mode": mode,
                        "model": MODEL_NAME,
                        "detected_lang": detected_lang,
                        "parsed": parsed_output,
                        "rag_vocab_count": vocab_count,
                        "english_grounding": english_grounding
                    })
                    return

            except Exception as exc:
                err_msg = str(exc)
                print(f"[ERROR] API generation failed: {err_msg}", flush=True)
                is_quota = any(w in err_msg.lower() for w in [
                    "429", "quota", "resource_exhausted", "rate", "limit", "cost", "credit", "exceeded", "exhausted", "billing"
                ])
                if is_stream_request:
                    err_payload = json.dumps({"success": False, "error": err_msg, "is_quota_limit": is_quota}, ensure_ascii=False)
                    try:
                        self.wfile.write(f"event: error\ndata: {err_payload}\n\n".encode("utf-8"))
                        self.wfile.flush()
                    except Exception:
                        pass
                else:
                    self.send_json({
                        "success": False,
                        "error": err_msg,
                        "is_quota_limit": is_quota
                    }, status=200)
                return

        self.send_response(404)
        self.end_headers()

    def send_json(self, data: Any, status: int = 200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)


def run_server(port: int = PORT):
    os.makedirs(FRONTEND_DIR, exist_ok=True)
    server_address = ("0.0.0.0", port)
    httpd = ThreadingHTTPServer(server_address, PlaygroundHandler)
    print(f"\n==================================================================", flush=True)
    print(f"  🚀 Ormuri AI Playground Server running at http://0.0.0.0:{port}", flush=True)
    print(f"  📂 Serving Frontend from: {FRONTEND_DIR}", flush=True)
    print(f"  🧠 Model: {MODEL_NAME} | KB Tokens: 866,060 | Lexicon: {len(LEXICON_DATA)}", flush=True)
    print(f"==================================================================\n", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[*] Shutting down server...", flush=True)
        httpd.server_close()


if __name__ == "__main__":
    port = PORT
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        port = int(sys.argv[1])
    run_server(port)
