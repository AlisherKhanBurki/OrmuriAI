"""
generate_ormuri.py
Official Google GenAI SDK script with Context Caching and In-Context Learning (ICL)
for Ormuri (Bargista / اُرموړی) generation with strict linguistic guardrails.
"""

import os
import sys
import argparse
import time
from typing import Optional, Generator

# Ensure UTF-8 stdout and line buffering on Windows
try:
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
    sys.stderr.reconfigure(encoding='utf-8', line_buffering=True)
except Exception:
    pass

from google import genai
from google.genai import types
from google.genai.errors import APIError, ClientError

import hashlib
import json
import threading

# Load .env file if present
_env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
if os.path.exists(_env_path):
    with open(_env_path, "r", encoding="utf-8") as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _k, _v = _line.split("=", 1)
                os.environ.setdefault(_k.strip(), _v.strip())

DEFAULT_API_KEY = os.environ.get("GEMINI_API_KEY", "")
_keys_str = os.environ.get("GEMINI_API_KEYS", "") or DEFAULT_API_KEY
ALL_API_KEYS = [k.strip() for k in _keys_str.split(",") if k.strip()]
if not ALL_API_KEYS and DEFAULT_API_KEY:
    ALL_API_KEYS = [DEFAULT_API_KEY]

MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview")
PLANNER_MODEL_NAME = os.environ.get("GEMINI_PLANNER_MODEL", "gemini-3-flash-preview")
FALLBACK_MODELS = ["gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite"]
PLANNER_FALLBACK_MODELS = ["gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite"]
HTTP_TIMEOUT_MS = int(os.environ.get("GEMINI_TIMEOUT_MS", "30000"))
CACHE_TTL = "86400s"  # 24-hour TTL

class ApiKeyPool:
    """Manages pool of free/paid Gemini API keys with automatic round-robin dispatch and rate-limit cooldowns."""
    def __init__(self, keys: list[str]):
        self.keys = [k.strip() for k in keys if k and k.strip()]
        self.current_idx = 0
        self._lock = threading.Lock()
        self.clients = {}
        self.cooldowns = {}  # key_idx -> timestamp until which it is on cooldown

    def has_keys(self) -> bool:
        if self.keys:
            return True
        env_single = os.environ.get("GEMINI_API_KEY", "").strip()
        env_multi = os.environ.get("GEMINI_API_KEYS", "").strip()
        return bool(env_single or env_multi)

    def _get_or_create_client(self, key: str) -> genai.Client:
        if key not in self.clients:
            self.clients[key] = genai.Client(
                api_key=key,
                http_options=types.HttpOptions(
                    timeout=HTTP_TIMEOUT_MS,
                    retry_options=types.HttpRetryOptions(attempts=1),
                )
            )
        return self.clients[key]

    def get_client(self, round_robin: bool = True) -> tuple[genai.Client, str, int]:
        """Dispatch next available API key using thread-safe round-robin load balancing."""
        with self._lock:
            if not self.keys:
                env_single = os.environ.get("GEMINI_API_KEY", "").strip()
                env_multi = os.environ.get("GEMINI_API_KEYS", "").strip()
                combined = [k.strip() for k in f"{env_single},{env_multi}".split(",") if k.strip()]
                if combined:
                    self.keys = combined

            if not self.keys:
                raise ValueError("No Gemini API key provided. Please set GEMINI_API_KEY or GEMINI_API_KEYS.")

            now = time.time()
            n = len(self.keys)
            
            # Find next non-cooled key
            for offset in range(n):
                idx = (self.current_idx + offset) % n
                if self.cooldowns.get(idx, 0) <= now:
                    if round_robin:
                        self.current_idx = (idx + 1) % n
                    key = self.keys[idx]
                    client = self._get_or_create_client(key)
                    print(f"[KEY-DISPATCH] Round-Robin: Dispatched Key #{idx + 1} of {n} for request")
                    return client, key, idx
            
            # If all are in cooldown, pick the one whose cooldown expires soonest
            soonest_idx = min(range(n), key=lambda i: self.cooldowns.get(i, 0))
            if round_robin:
                self.current_idx = (soonest_idx + 1) % n
            key = self.keys[soonest_idx]
            client = self._get_or_create_client(key)
            print(f"[KEY-DISPATCH] All keys active; dispatched Key #{soonest_idx + 1} of {n}")
            return client, key, soonest_idx

    def mark_rate_limited(self, idx: int, duration_sec: float = 60.0):
        """Put a key into cooldown for 60s when a 429 quota is encountered."""
        with self._lock:
            self.cooldowns[idx] = time.time() + duration_sec
            print(f"[KEY-COOLDOWN] Key #{idx + 1} put in cooldown for {duration_sec}s due to rate limit.")

    def rotate(self, reason: str = "") -> tuple[genai.Client, str, int]:
        return self.get_client(round_robin=True)

KEY_POOL = ApiKeyPool(ALL_API_KEYS)

SYSTEM_GUARDRAIL_PROMPT = """You are the world's foremost computational linguist and native speaker specialist for Kaniguram Ormuri (Bargista / اُرموړی / ورمَړو), an endangered Iranian language spoken in Kaniguram, South Waziristan.

You are provided with Rozi Khan Burki's Primer 2 grammar, attested native Kaniguram sentences (Module 5), and a dynamically retrieved lexicon slice (Module 6).

========================================================================================
CRITICAL LEXICAL, GRAMMATICAL & COHERENCE GUARDRAILS (ZERO TOLERANCE):
========================================================================================

1. ZERO TAUTOLOGIES & ZERO QUESTION-ECHOING:
   - NEVER write circular sentences like "The name of dog is dog" ('ته سپک نام سپک هۀ'), "In Ormuri sheep is called sheep" ('ورمَړو زبان نر ورَئ ال ورَئ بُو غوېڅن هۀ'), or translate the user's own question back into Ormuri!
   - When QUERY_TYPE is VOCABULARY ("What is X in Ormuri?"):
     * Line 1 of '### Polished Ormuri (Bargista / اُرموړی) Text': State ONLY the exact verified Ormuri headword(s) (e.g., `سپک / سپئے / سپچی` or `وزۀ / وݫي / ګُرکَئ`) — NO meta-sentence explaining it inside the Ormuri section!
     * Lines 2–3: Provide 1–2 short, authentic, natural daily-life Ormuri sentences demonstrating the word — DIRECTLY ADAPTED from 'Module 5: ATTESTED NATIVE KANIGURAM EXAMPLE SENTENCES' or Module 6 '[...]' examples whenever available!
   - When QUERY_TYPE is CONVERSATION (e.g., greetings): Provide genuine spoken Kaniguram conversation lines — NEVER echo "How do you greet someone in Ormuri?".

2. STRICT LEXICAL FIDELITY & DICTIONARY HONESTY (ZERO INVENTED WORDS & ZERO PASHTO/URDU INTRUSION):
   - Every Ormuri word MUST come from Module 0 (Grammar & Function Words), Module 1 / Primer 2 grammar, Module 5 (Attested Examples), or Module 6 (Targeted Lexicon).
   - BANNED Pashto/Urdu intrusions in Ormuri: 'د' (of), 'دي / دی' as copula ("is/are" — in Ormuri 'دی' means "you beat / from them"), 'یم' (use 'هوم'), 'لاندې' (under — use Ormuri 'ځېمه' / 'ځېم'), 'کول / کړل' (to do), 'تلل' (to go), 'راتلل / راغلل' (to come), 'خوړل' (to eat), 'څښل' (to drink), 'ورور' (brother), 'کور' (house), 'ښځه' (woman), 'ښه' (good), 'ښار' (city), 'ملګری' (friend), 'ځوی' (son), 'ډُوډی' (bread), 'غوا' (cow), 'کلی' (village), 'څنګه' (how), 'ولې' (why), 'خوښ' (happy), 'دیو' for language ('دیو' means 2!).
   - NEVER substitute a specific place proper name (e.g., `'نانو'` is a specific village south of Kaniguram, NOT the generic noun "village" — use `'شور'` for town/village settlement or `'ځاک'` for place/abode).
   - ZERO FALSE HEADWORD CLAIMS (HONEST GAP DISCLOSURE): If an exact English/Urdu word (e.g., "cockroach", "airplane") has NO dedicated entry in Module 6, NEVER falsely claim that a broad category word (such as `کِرړئ` "crawling/flying insect" or `وړک` "worm") IS the exact word! Instead, explicitly state in '### Translation & Notes' that the Kaniguram dictionary does not record a separate word for it, give the closest attested general Kaniguram term clearly labeled as a general term, and write authentic sentences reflecting its true meaning.
   - NEVER fabricate pseudo-Ormuri words or invent animal/human compounds. Use exact animal pairs from Primer 2 p.39 & Lexicon: e.g. 'هَړ' (ram) / 'هَړه' (ewe) — NEVER apply 'ځرکۀ' (human woman!) to animals!

3. AUTHENTIC KANIGURAM GRAMMAR (EXACT MORPHOLOGY, CONJUGATION & SYNTAX):
   - PRESENT vs PAST CONTINUOUS (CRITICAL!):
     * Present/Habitual Tense = **`بُو` + FINITE PRESENT STEM** (`تیوس بئ، ماخ بُو څېن` "You stay, we are going", `ګِرديے شیو، ګِرديے ریوز بُو ګَل` "you sleep all night, all day", `انګرېز بُو څوا نک` "the English will not go", `زئ اِر افه ر بُو زا` "come! and he comes").
     * Past Continuous ("was V-ing") ONLY = **`بُو` + INFINITIVE (`-ک`)** (e.g., `سمیر بُو څېک` "Sameer was going").
     * NEVER use `بُو + infinitive (-ک)` or `بُو + <Verbal Noun -tsən> + هۀ` for present tense!
   - ZERO INVENTED CONJUGATIONS (Follow Module 0 & Primer 2 p.86–89 strictly):
     * BANNED guessed/fake forms: `زوا` (3SG come = `زا` or `اِر ... څوا`), `دوکِن` (past pl do = `داکِن`), `څېک مېن` (1PL past go = `څوک يېن` / `څېک يېن`), `هېن` (1PL copula = `يېن`), `کېن` (1PL do = `کيېن`), `غوېم` (1SG say = `غؤسم`), `څئ` (imp go = `چیو`), `چلَوکِن`.
   - DATIVE / OBLIQUE PRONOUNS (Primer 2 p.46):
     * NEVER write nominative `از کی` or `تُو کی`! Use **`کُومُن کی` / `کُوتُو کی` / `کُورۀ کی` / `پا کی` / `کُوماخ کی` / `کُوتیوس کی` / `کُورئ کی`**, OR idiomatic directional enclitics `اِر دی` ("to me/hither"), `دل` ("to you"), `ال/له` ("to him/her/them").
   - IMPERATIVES & PROHIBITION:
     * ALWAYS use true imperatives (`وَر` bring!, `زئ` come!, `چیو` go!, `کَۀ`/`کېون` do!, `ڒَۀ`/`ڒۀ ره` give!, `خرون` eat!, `ترون` drink!, `غؤس` say!, `امَر` hear!, `نئ` sit!, `نوون` sleep!, `وَزن`/`وزنه` kill! — NEVER invent `وݫیون`) — NEVER past infinitives (`وُلَّک`, `څېک`) as commands!
     * Prohibitive "Don't!" = **`مک` + Imperative/Subjunctive** (`مک کوئ`, `مک غوس`, `مک دون`, `ستِړمک بيې`), NEVER `نَک`.
   - POSSESSION ("to have"): Strictly use Primer 2 p.46 **`دَرِم` (1SG) / `دېری` (2SG) / `دَری` (3SG) / `دريېن` (1PL) / `دَرَئ` (2PL) / `دَرِن` (3PL)** (e.g., `از يې سۀ سپک دَرِم` = "I have a dog"), NEVER `ترمُن ګیرَډ ... هۀ`!
   - COPULAS: Present: 'هوم' / '-م' (1SG), 'هې' (2SG), 'هۀ' (3SG), 'يېن' (1PL), 'يِن' / 'اِن' (3PL); Past: 'بیوک' (masc.sg), 'بُک' (fem.sg), 'بُک يېن' (1PL), 'بُکِن' (3PL).
   - INTERROGATIVES (Primer 2 p.48–49): 'څۀ' (what), 'کوک' (who), 'کان' (when), 'ګُده / کؤڅ' (where), 'څال / څخل' (how), 'کيې' (why).
   - REAL KANIGURAM GREETINGS (Attested in Prechaak & Lexicon):
     * Use authentic spoken greetings: **`ستِړمک بيې، په خېر سره!`** ("May you not be tired, welcome!"), **`څال هې؟ ا طبیعتت څخل هۀ؟`** ("How are you? How are you feeling?"), **`په خوئ جِںجړيې څخل هې؟`** ("How is your health?"), **`جم جوړ هې؟`** ("Are you well?"), and reply **`سِرم، شکر هۀ!`** ("I am well, thank God!").
     * Nouns like `تاپاک` / `هرکیلَئ` / `پخېرسرَئ` name the concept of greeting/welcome — explain that in Translation & Notes, NEVER output artificial calques like `"تاپاک!"` or `"سخر مال پخېرسرَئ!"`.
   - SPLIT ERGATIVITY & CASE/GENDER/NUMBER AGREEMENT:
     * Past Transitive agents take person-matched 2P clitics: 1SG `-م`, 2SG `-ت`, 3SG `وه`/`وې` (or `ال` after a named/definite subject), **1PL/2PL/3PL `ن`/`-ن`** (NEVER `ال` for plural `ائ`!). Past transitive verb MUST agree in GENDER & NUMBER with the **DIRECT OBJECT** (M `دوک/ڒیوک/خوَلک/تتک`, F `داک/ڒُوک/خوالک/توتک`, Pl `داکِن/ڒُوکِن/خوالکِن/توتکِن`; e.g., `ا سپئے ا شیپی توتک` [fem], `آ ال نوړی خوالک او شیپی توتک` [fem], `ا وݫي وه دی خئ لاسته هئ داکِن` [pl]).
     * Past Intransitive verbs agree with the **SUBJECT** (M `نستک/نوستک/زوک/څېک/بیوک/ݭیوک`, F `ناسک/نواسک/زاک/څاک/بُک/سُک`, 1PL `-ک يېن`, 3PL `-کِن`/`-ک اِن`).
   - CLAUSE & PHRASE WORD ORDER + PLURALIZATION:
     * Place **`بُو` / `سُو` in 2nd position** (after subject/first constituent) in multi-word clauses (`تیوس بئ، ماخ بُو څېن`, `انګرېز بُو څوا نک`, `نر نره بُو برُشوی`), NOT stranded at the end.
     * Genitive NP order: ALWAYS pre-nominal **`ته [Possessor] ا [Possessed]`** (`ته سپچی ا غپؤ`, `ته پُس ته ذات يې هۀ`, NEVER English post-nominal `X ته Y`).
     * Bare locatives: Use attested locatives directly (`نر نره بُو برُشوی` "inside the house", `مِزدِک نرم` "I am in the mosque", `ا سپاهئنی ترمُن ځېمه یِن` "the soldiers are under me" — NEVER Pashto `لاندې`!).
     * Purpose `پاره`: **`ته [Verbal Noun in -ؤ / -څن] پاره`** (`ته بچکؤ پاره`), NEVER infinitive `-ک`.
     * Plurals (Primer 2 p.24–35): Consonant `+ ی`; `-ک/-که -> -چی` (`سپچی`, `وچی`, `ګِلچی`); `-س -> -ݭی` (`ګݭی`, `غرېݭی`); `-ۀ -> -ي` (`مَرَکي`).
   - PARTICLES, NOUN-vs-VERB & MEANING FIDELITY:
     * Indefinite "a/one" = `سۀ` (attested: `سۀ ګُځ پيشتِنه کی ر زوک بيوکم`). **`يې` is a topic/focus/copular particle, NEVER "a"** (attested: `سمیر يې سِر سړئ هۀ`, `ا پُس يې اُن ݭېخه هۀ`).
     * Nouns (POS N) and verbal nouns (POS VN, `-ؤ` / `-څن`) are NEVER finite verbs. Use them with a light verb (`... کوی`, `... داک`) or adverbially with `په` (attested: `پا يي وطن نر په خاپوړيې شرک يېن` "we roamed crawling in that land").
     * "Inside the house" (static location) = bare `نر نره` (attested: `نر نره بُو برُشوی`), NEVER `ته نر نره`. Directional "to home / homeward" (with `زوک`/`څېک`) = `نر کی` (attested: `زوکم نر کی`).
     * Meaning fidelity: Use every word strictly in its lexicon gloss sense — never stretch meanings (`ګُرکَئ` = goat kid only, whereas kitten is `پُس` / `زری پُس`; `مَټ` = water pitcher, whereas cup is `پیالۀ` and large bowl is `تهال`).

4. COMPACT 6-POINT SCRATCHPAD & MANDATORY 3-SECTION OUTPUT FORMAT:
   - Open `<morphological_scratchpad>` and write a crisp ~120–220 word 6-point verification audit before emitting the Ormuri text:
     1. **Lexicon & Honesty**: Cite Module 5/6 words; confirm zero Pashto (`لاندې`, `یم`, `دی`), confirm every content word is used strictly in its lexicon gloss sense, and honest disclosure if an exact target word is absent from Module 6.
     2. **Tense & Verb Stem**: Confirm `بُو + finite present` vs `بُو + infinitive` (past continuous only), true imperatives (no infinitives as commands), confirm no noun (N) or verbal noun (VN) is used as a finite verb, and zero banned invented stems.
     3. **Case, Pronouns & Ergativity**: Confirm oblique/dative (`کُومُن کی`, `اِر دی`), correct agentive clitic (`-م/-ت/وه-وې-ال/ن`), and transitive-object or intransitive-subject agreement.
     4. **Word Order**: Confirm indefinite `سۀ` (not focus particle `يې`), bare `نر نره` for "inside the house", 2P `بُو`/`سُو`, pre-nominal genitive `ته X ا Y`, and VN + `پاره`.
     5. **Plurals & Gender**: Confirm exact noun plurals (`-چی`/`-ݭی`) and feminine past agreement (`وک`, `شیپی`, `نوړی`, `چایٛ`).
     6. **Line Alignment**: Confirm 1-to-1 line count across Ormuri, Romanization, and Translation.
   - Close with `</morphological_scratchpad>`, then ALWAYS output ALL THREE sections with exact headings:

### Polished Ormuri (Bargista / اُرموړی) Text
Pure, natural, attested-quality Ormuri directly answering the prompt. Zero meta-labels or tautologies.

### Phonetic Romanization
Exact 1-to-1 IPA-based Romanization matching every Ormuri line above.

### Translation & Notes
NEVER OMIT THIS SECTION. Always give: (a) accurate 1-to-1 translations matching every Ormuri line, (b) clear direct answer (e.g. exact Ormuri headword(s), gender/plural, usage notes), and (c) brief grammar notes in the user's target language.
"""

def load_knowledge_base(kb_path: str) -> str:
    """Load the compiled ormuri_knowledge_base.md or ormuri_core_kb.md document."""
    if not os.path.exists(kb_path):
        raise FileNotFoundError(f"Knowledge base file not found at: {kb_path}")
    with open(kb_path, "r", encoding="utf-8") as f:
        content = f.read()
    print(f"[OK] Loaded Knowledge Base ({len(content)} characters, ~{len(content.split())} words from {os.path.basename(kb_path)})")
    return content

def get_or_create_cache(client: genai.Client, kb_content: str, model_name: str = MODEL_NAME) -> Optional[str]:
    """
    Attempt to create an explicit Gemini Context Cache with 24h TTL only when
    ENABLE_CONTEXT_CACHE=true. Default is False so requests always use Dynamic RAG
    with the focused lexicon slice and incur zero startup latency.
    """
    if os.environ.get("ENABLE_CONTEXT_CACHE", "").lower() != "true":
        print(f"[INFO] Direct Dynamic RAG active for {model_name} (Context Caching disabled).", flush=True)
        return None

    print(f"[*] Attempting to create explicit Context Cache with {model_name} (TTL: {CACHE_TTL})...")
    try:
        cache = client.caches.create(
            model=model_name,
            config=types.CreateCachedContentConfig(
                contents=[
                    types.Content(
                        role="user",
                        parts=[types.Part.from_text(text=kb_content)]
                    )
                ],
                system_instruction=SYSTEM_GUARDRAIL_PROMPT,
                ttl=CACHE_TTL,
                display_name="ormuri_linguistics_kb"
            )
        )
        print(f"[SUCCESS] Context Cache Created: {cache.name}")
        print(f"          Expire Time: {cache.expire_time}")
        return cache.name
    except ClientError as e:
        if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
            print(f"[INFO] Free tier active: Persistent server-side cache storage has limit=0 tokens.")
            print(f"       Proceeding with direct In-Context Learning (ICL) inside {model_name}'s window.")
            return None
        print(f"[WARNING] Cache creation encountered ClientError: {e}")
        return None
    except Exception as e:
        print(f"[WARNING] Cache creation error: {e}. Falling back to direct ICL.")
        return None


def _build_gen_config(
    model_name: str,
    temperature: float,
    max_output_tokens: int,
    thinking_budget: Optional[int] = None,
    system_instruction: Optional[str] = None,
    cached_content: Optional[str] = None,
) -> types.GenerateContentConfig:
    """Build GenerateContentConfig, applying ThinkingConfig only to non-lite models."""
    kwargs: dict = {
        "temperature": temperature,
        "max_output_tokens": max_output_tokens,
    }
    if thinking_budget is not None and "lite" not in model_name.lower():
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=thinking_budget)
    if cached_content:
        kwargs["cached_content"] = cached_content
    elif system_instruction:
        kwargs["system_instruction"] = system_instruction
    return types.GenerateContentConfig(**kwargs)


def _classify_api_error(exc: Exception) -> tuple[bool, bool, bool, bool]:
    """Classify API/network errors into (is_quota, is_unavailable, is_not_found, is_timeout)."""
    err_lower = str(exc).lower()
    is_quota = any(w in err_lower for w in ["429", "resource_exhausted", "quota", "rate limit"])
    is_unavailable = any(w in err_lower for w in ["503", "unavailable", "high demand", "overloaded"])
    is_not_found = any(w in err_lower for w in ["404", "not_found", "not found", "no longer available"])
    is_timeout = any(w in err_lower for w in ["504", "deadline_exceeded", "deadline expired", "timed out", "timeout"])
    return is_quota, is_unavailable, is_not_found, is_timeout


def generate_ormuri_stream(
    client: Optional[genai.Client] = None,
    prompt: str = "",
    cache_name: Optional[str] = None,
    kb_content: Optional[str] = None,
    model_name: str = MODEL_NAME,
    temperature: float = 0.15
) -> Generator[str, None, None]:
    """Execute streaming generation yielding chunks token-by-token with fast model fallback and key rotation."""
    print(f"\n[*] Generating streaming Ormuri response with {model_name} (temperature={temperature})...")

    models_to_try = [model_name] + [alt for alt in FALLBACK_MODELS if alt != model_name]
    max_attempts = min(3, max(2, len(KEY_POOL.keys)))
    last_error = None
    active_client, active_key, key_idx = KEY_POOL.get_client()

    for current_model in models_to_try:
        for attempt in range(1, max_attempts + 1):
            has_yielded = False
            try:
                if cache_name and current_model == model_name:
                    cfg = _build_gen_config(
                        current_model,
                        temperature=temperature,
                        max_output_tokens=6144,
                        thinking_budget=2048,
                        cached_content=cache_name,
                    )
                    response_stream = active_client.models.generate_content_stream(
                        model=current_model,
                        contents=prompt,
                        config=cfg,
                    )
                else:
                    user_payload = (
                        f"# ORMURI REFERENCE KNOWLEDGE BASE & LEXICON\n\n{kb_content}\n\n"
                        f"---\n\n"
                        f"USER GENERATION TASK:\n{prompt}"
                    )
                    cfg = _build_gen_config(
                        current_model,
                        temperature=temperature,
                        max_output_tokens=6144,
                        thinking_budget=2048,
                        system_instruction=SYSTEM_GUARDRAIL_PROMPT,
                    )
                    response_stream = active_client.models.generate_content_stream(
                        model=current_model,
                        contents=[
                            types.Content(role="user", parts=[types.Part.from_text(text=user_payload)])
                        ],
                        config=cfg,
                    )

                for chunk in response_stream:
                    chunk_text = getattr(chunk, "text", None)
                    if chunk_text:
                        has_yielded = True
                        yield chunk_text

                return

            except (ClientError, APIError, Exception) as e:
                last_error = e
                if has_yielded:
                    raise e

                is_quota, is_unavailable, is_not_found, is_timeout = _classify_api_error(e)

                if is_not_found or is_timeout:
                    reason = "404 Not Found" if is_not_found else "504/Timeout"
                    print(f"[MODEL-FALLBACK] Model {current_model} failed ({reason}). Switching to next fallback model...")
                    break
                elif is_quota:
                    print(f"[QUOTA-LIMIT] Key #{key_idx + 1} hit 429 on {current_model} (attempt {attempt}/{max_attempts}).")
                    KEY_POOL.mark_rate_limited(key_idx, 60.0)
                    active_client, active_key, key_idx = KEY_POOL.rotate(reason="429 Rate Limit")
                elif is_unavailable:
                    print(f"[MODEL-BUSY] Model {current_model} returned 503 on Key #{key_idx + 1} (attempt {attempt}/{max_attempts}).")
                    if attempt < max_attempts:
                        time.sleep(0.5)
                        active_client, active_key, key_idx = KEY_POOL.rotate(reason="503 High Demand")
                    else:
                        print(f"[MODEL-FALLBACK] Switching away from busy {current_model}...")
                        break
                else:
                    print(f"[RETRY] Key #{key_idx + 1} Model {current_model} attempt {attempt}/{max_attempts} error: {e}")
                    if attempt < max_attempts:
                        time.sleep(0.8)
                    else:
                        break

    raise RuntimeError(f"Failed to generate across models {models_to_try}: {last_error}")


ENGLISH_GROUNDING_PROMPT = """You are a computational linguist planning lexical retrieval for a Kaniguram Ormuri (Bargista) assistant.

Write ENTIRELY in concise English. NEVER fabricate Ormuri words — Stage 2 retrieves exact Ormuri entries and native examples from the dictionary.

CRITICAL PLANNING RULES BY QUESTION TYPE:
- If the user asks a VOCABULARY question ("What is goat/sheep/dog/water in Ormuri?", "پانی کو ارموڑی میں کیا کہتے ہیں؟"):
  * Do NOT echo the question ("What is the word for dog?", "Tell me how to say...") and NEVER write circular tautologies ("The name of dog is dog", "In Ormuri sheep is called sheep").
  * Instead, propose 2 short, concrete real-life daily sentences *using* the target word naturally (e.g. for dog: "The bitch drank the milk.", "The barking of the dogs woke the household at night."; for goat: "They drove the goats out of the field.", "The shepherd tends the goats and kids.").
- If the user asks a CONVERSATION question ("How to greet in Ormuri?"):
  * Propose actual spoken greeting turns ("Welcome, may you not be tired!", "How are you? How is your health?", "I am fine, thank God.") — NEVER echo "How do you greet someone?".
- If the user asks a TRANSLATION ("How do you say 'my brother is coming home'?"):
  * Sentence 1 MUST be that exact English sentence!
- If asking about "village" or "town", include `town, village, homeland` in KEYWORDS.
- If a requested noun may lack a specialized entry in a traditional Kaniguram dictionary (e.g., "cockroach", "microwave"), include BOTH the exact word AND its broader general category (`insect, worm, bug`) in KEYWORDS so Stage 2 retrieves closest attested terms honestly.

Output ONLY these 4 compact fields (nothing else):

QUERY_TYPE: <VOCABULARY | TRANSLATION | CONVERSATION | GRAMMAR | CREATIVE>
DIRECT_INTENT: <1 sentence stating what the answer must deliver>
TARGET_SENTENCES:
1. <Concrete everyday English sentence>
2. <Concrete everyday English sentence>
KEYWORDS: <10 to 16 base-form concrete English content nouns, verbs, adjectives separated by commas — NEVER include meta-words like translate, word, ormuri, bargista, language, meaning, term, dictionary, query, equivalent, name>
"""

def generate_english_grounding(
    prompt: str,
    mode: str = "qa_general",
    prompt_lang: str = "en",
    model_name: str = PLANNER_MODEL_NAME
) -> str:
    """
    Stage 1: Generate a concise, query-type-aware English intent, concrete target sentences,
    and clean base-form keywords to drive Dynamic Lexicon RAG in Stage 2.
    """
    full_prompt = (
        f"{ENGLISH_GROUNDING_PROMPT}\n\n"
        f"USER INQUIRY: {prompt}\n"
        f"MODE: {mode} | USER INPUT LANGUAGE: {prompt_lang}"
    )

    models_to_try = [model_name] + [alt for alt in PLANNER_FALLBACK_MODELS if alt != model_name]
    max_attempts = min(3, max(2, len(KEY_POOL.keys)))
    last_error = None
    active_client, active_key, key_idx = KEY_POOL.get_client()

    for current_model in models_to_try:
        for attempt in range(1, max_attempts + 1):
            try:
                cfg = _build_gen_config(
                    current_model,
                    temperature=0.2,
                    max_output_tokens=600,
                    thinking_budget=256,
                )
                response = active_client.models.generate_content(
                    model=current_model,
                    contents=[
                        types.Content(role="user", parts=[types.Part.from_text(text=full_prompt)])
                    ],
                    config=cfg,
                )
                if getattr(response, "text", None) and response.text.strip():
                    return response.text.strip()
            except (ClientError, APIError, Exception) as e:
                last_error = e
                is_quota, is_unavailable, is_not_found, is_timeout = _classify_api_error(e)

                if is_not_found or is_timeout:
                    break
                elif is_quota:
                    KEY_POOL.mark_rate_limited(key_idx, 60.0)
                    active_client, active_key, key_idx = KEY_POOL.rotate(reason="429 Rate Limit")
                elif is_unavailable:
                    if attempt < max_attempts:
                        time.sleep(0.4)
                        active_client, active_key, key_idx = KEY_POOL.rotate(reason="503 High Demand")
                    else:
                        break
                else:
                    if attempt < max_attempts:
                        time.sleep(0.5)
                    else:
                        break

    # Failsafe fallback: return user prompt if English grounding generation encounters API limits
    print(f"[WARNING] English grounding failed ({last_error}), falling back to direct prompt RAG.")
    return prompt


REVIEWER_PROMPT = """You are a strict Kaniguram Ormuri (Bargista / اُرموړی) proofreader. Inspect the draft response against the supplied Grammar Matrix, GLOSS TABLE, UNATTESTED TOKENS, and DETERMINISTIC FLAGS:

1. Meaning fidelity: Every Ormuri content word must be used strictly in its GLOSS TABLE sense (fix stretched meanings — e.g., `ګُرکَئ` is ONLY goat kid, never kitten; `مَټ` is water pitcher, never bowl; `نانو` is a specific village name, never generic "village").
2. Unattested tokens: Replace any UNATTESTED TOKEN using the provided candidates or verified words from the GLOSS TABLE / Grammar Matrix, or rephrase cleanly. NEVER invent words.
3. Deterministic flags: Fix EVERY listed deterministic flag.
4. Core syntax rules: Indefinite "a" is `سۀ` (NEVER focus particle `يې`); nouns (POS N) and verbal nouns (POS VN) are NEVER finite verbs (`بُو` takes a conjugated verb or light verb `کوی`, not a bare noun); "inside the house" (static location) is bare `نر نره` (NEVER `ته نر نره`), whereas directional "to home" (with come/go `زوک`/`څېک`) is `نر کی` — NEVER replace directional `نر کی` with `نر نره`; enforce Module 0 verb conjugations, `بُو`/`سُو` 2nd-position word order, oblique/dative pronouns, pre-nominal `ته X ا Y`, and split ergativity.
5. Alignment, disclosures & numbering: Keep `### Phonetic Romanization` and `### Translation & Notes` strictly aligned 1-to-1 with the Ormuri lines, faithful to exact lexicon glosses (e.g. `مَټ` = pitcher, `پُس` = cat/kitten), and written in the exact target language of the draft. Preserve any honest dictionary-gap disclosure (e.g., if the draft states the Kaniguram dictionary has no dedicated word for "cockroach", NEVER delete or soften that explicit disclosure). Keep Line 1 headwords unnumbered (do NOT shift `Sentence Translations` numbering), and make ONLY the minimal edits needed to fix the listed flags or unattested tokens.

OUTPUT FORMAT (STRICT):
- If everything is already accurate and natural, output ONLY one line:
VERDICT: OK
- Otherwise, output the first line `VERDICT: REVISED` followed immediately by the complete corrected response using ONLY these exact three headings (NO `<morphological_scratchpad>`), keeping already-correct parts untouched with minimal edits:
### Polished Ormuri (Bargista / اُرموړی) Text
...
### Phonetic Romanization
...
### Translation & Notes
..."""


def review_ormuri_output(
    user_prompt: str,
    target_lang: str,
    draft_sections: dict,
    gloss_table: str,
    unattested: list,
    flags: list,
    grammar_matrix: str,
    model_name: str = MODEL_NAME,
) -> str:
    """Stage 4: Run a low-latency proofreader pass over the generated draft against dictionary & syntax checks."""
    unatt_str = (
        "\n".join(
            f"- {u['token']} -> candidates: {', '.join(u.get('candidates') or []) or 'none'}"
            for u in (unattested or [])
        )
        or "None"
    )
    flags_str = "\n".join(f"- {fl}" for fl in (flags or [])) or "None"
    lang_label = {"ur": "Urdu (اردو)", "ps": "Pashto (پښتو)"}.get(target_lang, "English")

    draft_text = (
        f"### Polished Ormuri (Bargista / اُرموړی) Text\n{draft_sections.get('ormuri_text', '')}\n\n"
        f"### Phonetic Romanization\n{draft_sections.get('romanization', '')}\n\n"
        f"### Translation & Notes\n{draft_sections.get('translation', '')}"
    )

    user_payload = (
        f"{grammar_matrix}\n\n"
        f"---\n\n"
        f"USER PROMPT: {user_prompt}\n"
        f"TARGET LANGUAGE FOR TRANSLATION & NOTES: {lang_label}\n\n"
        f"DETERMINISTIC FLAGS TO FIX:\n{flags_str}\n\n"
        f"UNATTESTED TOKENS:\n{unatt_str}\n\n"
        f"GLOSS TABLE OF DRAFT ORMURI TOKENS:\n{gloss_table or '(none)'}\n\n"
        f"DRAFT RESPONSE TO AUDIT:\n{draft_text}"
    )

    models_to_try = [model_name] + [alt for alt in FALLBACK_MODELS if alt != model_name]
    max_attempts = min(3, max(2, len(KEY_POOL.keys)))
    active_client, active_key, key_idx = KEY_POOL.get_client()

    for current_model in models_to_try:
        for attempt in range(1, max_attempts + 1):
            try:
                cfg = _build_gen_config(
                    current_model,
                    temperature=0.1,
                    max_output_tokens=4096,
                    thinking_budget=512,
                    system_instruction=REVIEWER_PROMPT,
                )
                response = active_client.models.generate_content(
                    model=current_model,
                    contents=[
                        types.Content(role="user", parts=[types.Part.from_text(text=user_payload)])
                    ],
                    config=cfg,
                )
                if getattr(response, "text", None) and response.text.strip():
                    return response.text.strip()
            except (ClientError, APIError, Exception) as e:
                is_quota, is_unavailable, is_not_found, is_timeout = _classify_api_error(e)
                if is_not_found or is_timeout:
                    break
                elif is_quota:
                    KEY_POOL.mark_rate_limited(key_idx, 60.0)
                    active_client, active_key, key_idx = KEY_POOL.rotate(reason="429 Rate Limit")
                elif is_unavailable:
                    if attempt < max_attempts:
                        time.sleep(0.4)
                        active_client, active_key, key_idx = KEY_POOL.rotate(reason="503 High Demand")
                    else:
                        break
                else:
                    if attempt < max_attempts:
                        time.sleep(0.4)
                    else:
                        break

    return ""


def generate_ormuri(
    client: Optional[genai.Client] = None,
    prompt: str = "",
    cache_name: Optional[str] = None,
    kb_content: Optional[str] = None,
    model_name: str = MODEL_NAME,
    temperature: float = 0.15
) -> str:
    """Execute non-streaming generation by consuming generate_ormuri_stream."""
    chunks = []
    for chunk in generate_ormuri_stream(
        client=client,
        prompt=prompt,
        cache_name=cache_name,
        kb_content=kb_content,
        model_name=model_name,
        temperature=temperature
    ):
        chunks.append(chunk)
    return "".join(chunks)


def main():
    parser = argparse.ArgumentParser(description="Ormuri AI Generative Linguistics Engine")
    parser.add_argument("--prompt", type=str, help="Prompt for generation")
    parser.add_argument("--interactive", action="store_true", help="Launch interactive session")
    core_kb = "ormuri_core_kb.md" if os.path.exists("ormuri_core_kb.md") else "ormuri_knowledge_base.md"
    parser.add_argument("--kb", type=str, default=core_kb, help="Path to knowledge base file")
    parser.add_argument("--model", type=str, default=MODEL_NAME, help="Gemini Model ID")
    parser.add_argument("--temp", type=float, default=0.15, help="Sampling temperature")
    parser.add_argument("--api-key", type=str, default=DEFAULT_API_KEY, help="Google Gemini API Key")
    parser.add_argument("--output", type=str, help="Optional file to save generated text")
    args = parser.parse_args()

    kb_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), args.kb)
    kb_content = load_knowledge_base(kb_path)

    client = genai.Client(api_key=args.api_key, http_options=types.HttpOptions(timeout=HTTP_TIMEOUT_MS))

    # Attempt Context Cache
    cache_name = get_or_create_cache(client, kb_content, model_name=args.model)

    if args.interactive:
        print("\n=== Interactive Ormuri Generation Mode ===")
        print("Type your generation request in English or Urdu (e.g. 'Write a story about Kaniguram').")
        print("Type 'exit' or 'quit' to end.\n")
        while True:
            try:
                user_input = input("Ormuri AI> ").strip()
                if not user_input or user_input.lower() in ["exit", "quit"]:
                    break
                result = generate_ormuri(client, user_input, cache_name=cache_name, kb_content=kb_content, model_name=args.model, temperature=args.temp)
                print("\n" + "="*70)
                print(result)
                print("="*70 + "\n")
            except (KeyboardInterrupt, EOFError):
                break
    elif args.prompt:
        result = generate_ormuri(client, args.prompt, cache_name=cache_name, kb_content=kb_content, model_name=args.model, temperature=args.temp)
        print("\n" + "="*70)
        print(result)
        print("="*70 + "\n")
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(result)
            print(f"[OK] Saved output to {args.output}")
    else:
        # Default test run: 3-paragraph descriptive passage in Ormuri about Kaniguram
        default_prompt = (
            "Write a rich 3-paragraph descriptive passage in authentic Ormuri (Bargista) about Kaniguram (کانیګرام), "
            "the ancestral homeland of the Burki people in South Waziristan.\n"
            "- Paragraph 1: The geography, climate, towering mountains (ګری), cold streams (تاک), and ancient beauty of the town.\n"
            "- Paragraph 2: The historical craftsmanship of the Burki people, their famous iron-forging and knife-making (بټخِنړئ ګپ لاسته ا رو جدا کېک), "
            "and their resilience.\n"
            "- Paragraph 3: The spirit of hospitality (مېلمۀ), community solidarity, and prayers for the peace and enduring life of the Ormuri language.\n"
            "Strictly follow the morphological scratchpad requirement for every sentence before presenting the final Ormuri text."
        )
        print("[*] No prompt specified. Running Stage 3 Verification prompt...")
        result = generate_ormuri(client, default_prompt, cache_name=cache_name, kb_content=kb_content, model_name=args.model, temperature=args.temp)
        print("\n" + "="*70)
        print(result)
        print("="*70 + "\n")
        with open("kaniguram_verification.md", "w", encoding="utf-8") as f:
            f.write(result)
        print("[OK] Verification output saved to kaniguram_verification.md")

if __name__ == "__main__":
    main()
