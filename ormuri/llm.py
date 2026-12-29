"""Gemini access: key rotation, model fallback, JSON answers."""
import json
import os
import re
import threading
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_env = os.path.join(BASE, ".env")
if os.path.exists(_env):
    with open(_env, encoding="utf-8") as f:
        for line in f:
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

MODEL = os.environ.get("GEMINI_MODEL", "gemini-3-flash-preview")
FALLBACKS = ["gemini-3-flash-preview", "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite"]
TIMEOUT_MS = int(os.environ.get("GEMINI_TIMEOUT_MS", "25000"))
BUDGET = 75  # seconds one question to the model may take, over all retries


class LLMError(RuntimeError):
    def __init__(self, message, quota=False):
        super().__init__(message)
        self.quota = quota


class KeyPool:
    def __init__(self):
        raw = os.environ.get("GEMINI_API_KEYS", "") + "," + os.environ.get("GEMINI_API_KEY", "")
        self.keys = list(dict.fromkeys(k.strip() for k in raw.split(",") if k.strip() and not k.strip().startswith("your_")))
        self.i, self.rest, self.clients, self.lock = 0, {}, {}, threading.Lock()

    def next(self, model=""):
        """The next key that still has quota for this model, or None if every key is resting."""
        from google import genai
        from google.genai import types

        with self.lock:
            if not self.keys:
                raise LLMError("No Gemini API key is configured on the server.")
            order = [(self.i + n) % len(self.keys) for n in range(len(self.keys))]
            now = time.time()
            idx = next((j for j in order if self.rest.get((model, j), 0) <= now), None)
            if idx is None:
                return None
            self.i = idx + 1
            if idx not in self.clients:
                self.clients[idx] = genai.Client(api_key=self.keys[idx], http_options=types.HttpOptions(
                    api_version="v1beta",
                    timeout=TIMEOUT_MS, retry_options=types.HttpRetryOptions(attempts=1)))
            return idx, self.clients[idx]

    def cool(self, model, idx, seconds=60):
        with self.lock:
            self.rest[(model, idx)] = time.time() + seconds


POOL = KeyPool()
_resting = {}  # model → time until which it is tried last, after it hung


def ask_json(system, prompt, schema, temperature=0.2, thinking=1024, max_tokens=6000):
    """Return (parsed JSON, model used)."""
    from google.genai import types

    last, quota, started = None, False, time.time()
    for model in sorted(dict.fromkeys([MODEL] + FALLBACKS), key=lambda m: _resting.get(m, 0) > started):
        tries = 0
        while tries < 3:
            if time.time() - started > BUDGET:
                raise LLMError(f"The language model is too slow right now: {last}", quota)
            free = POOL.next(model)
            if not free:
                quota = True
                break
            idx, client = free
            cfg = {"temperature": temperature, "max_output_tokens": max_tokens, "system_instruction": system,
                   "response_mime_type": "application/json", "response_json_schema": schema}
            if "lite" not in model:
                cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=thinking)
            try:
                text = client.models.generate_content(model=model, contents=prompt, config=types.GenerateContentConfig(**cfg)).text or ""
                return json.loads(re.sub(r"^```(?:json)?|```$", "", text.strip()).strip()), model
            except Exception as exc:  # the SDK raises many types; all are handled by moving on
                last, low = exc, str(exc).lower()
                print(f"[llm] {model} key {idx + 1}: {type(exc).__name__}: {str(exc)[:160]}", flush=True)
                if any(w in low for w in ("429", "resource_exhausted", "quota")):
                    quota = True
                    POOL.cool(model, idx, 3600 if "perday" in low else 60)
                    continue  # refused at once, so the next key costs almost no time
                tries += 1
                if "503" in low or "unavailable" in low:
                    time.sleep(0.6)  # usually over within a second; another key often gets through
                elif any(w in low for w in ("404", "not found", "not_found", "timeout", "timed out", "deadline")):
                    _resting[model] = time.time() + 180
                    break
                else:
                    time.sleep(0.4)
    raise LLMError(f"The language model did not answer: {last}", quota)
