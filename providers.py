"""Provider wrappers + fallback logic.

Groq (primary), Gemini (fallback) per PLAN.md section 3. Each wrapper
returns the normalized shape {"content", "tokens_in", "tokens_out"}.
call_with_fallback() tries Groq once, then Gemini once — no retry loops
on either provider (explicitly forbidden). FORCE_PRIMARY_FAIL=1 skips Groq
entirely so the fallback path can be graded on demand.

No FastAPI, no store knowledge. httpx.AsyncClient for both providers.
"""

import os

import httpx

# The contract body model is "any-string" (PLAN.md section 2), so we don't
# forward it to the providers — an arbitrary string would 400 on Groq and
# force fallback on every call. Each provider uses its own known-good model.
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "llama-3.1-8b-instant"

GEMINI_MODEL = "gemini-2.0-flash"
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent"
)

TIMEOUT = 30.0


async def call_groq(messages: list[dict]) -> dict:
    """Primary provider. OpenAI-compatible chat completions endpoint."""
    payload = {"model": GROQ_MODEL, "messages": messages}
    headers = {"Authorization": f"Bearer {os.getenv('GROQ_API_KEY')}"}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.post(GROQ_URL, json=payload, headers=headers)
        resp.raise_for_status()  # non-200 -> raises -> caught by fallback
        data = resp.json()
    return {
        "content": data["choices"][0]["message"]["content"],
        "tokens_in": data["usage"]["prompt_tokens"],
        "tokens_out": data["usage"]["completion_tokens"],
    }


async def call_gemini(messages: list[dict]) -> dict:
    """Fallback provider. Maps the OpenAI-style messages to Gemini's
    contents/parts shape and normalizes the response back."""
    contents = [
        {
            "role": "model" if m.get("role") == "assistant" else "user",
            "parts": [{"text": m.get("content", "")}],
        }
        for m in messages
    ]
    payload = {"contents": contents}
    params = {"key": os.getenv("GEMINI_API_KEY")}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.post(GEMINI_URL, json=payload, params=params)
        resp.raise_for_status()
        data = resp.json()
    parts = data["candidates"][0]["content"]["parts"]
    content = "".join(p.get("text", "") for p in parts)
    usage = data.get("usageMetadata", {})
    return {
        "content": content,
        "tokens_in": usage.get("promptTokenCount", 0),
        "tokens_out": usage.get("candidatesTokenCount", 0),
    }


async def call_with_fallback(messages: list[dict]) -> dict:
    """Try Groq, fall back to Gemini once. Raises if both fail.

    FORCE_PRIMARY_FAIL=1 -> skip Groq entirely, go straight to Gemini
    (read at call time so a restart with the flag set takes effect).
    """
    if os.getenv("FORCE_PRIMARY_FAIL") != "1":
        try:
            return await call_groq(messages)
        except Exception:
            pass  # any Groq failure -> a single Gemini attempt below
    return await call_gemini(messages)
