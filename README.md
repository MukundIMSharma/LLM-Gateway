# Aight LLM Gateway

A minimal proxy between callers and real LLM providers: it accepts requests only from issued virtual keys, enforces a per-key request budget (blocking with 429 before any provider is called), tracks usage per key, and falls back from Groq to Gemini if the primary fails — without ever exposing the real provider key.

## Boot (one command)

```bash
cp .env.example .env        # then fill in GROQ_API_KEY and GEMINI_API_KEY
uvicorn main:app --reload
```

That's the whole setup. Three virtual keys are seeded in memory on boot — no migration, no manual setup step.

## Endpoints

**POST /v1/chat/completions**
- Header: `Authorization: Bearer <virtual_key>`
- Body: `{"model": "any-string", "messages": [{"role": "user", "content": "..."}]}`
- `200` → `{"content": "...", "usage": {"prompt_tokens": N, "completion_tokens": N}}`
- `401` → missing or unknown key
- `429` → key over budget

**GET /usage?key=<virtual_key>**
- `{"key": "...", "requests": N, "tokens_in": N, "tokens_out": N, "spend": N, "budget": N, "remaining": N}`
- `spend`, `budget`, and `remaining` are all in requests and agree: `spend + remaining == budget`.

## Seeded keys

| key      | budget (requests) |
|----------|-------------------|
| vk_open  | 50                |
| vk_tiny  | 3                 |
| vk_edge  | 1                 |

## Environment

`.env` (copied from `.env.example`, gitignored):

```
GROQ_API_KEY=
GEMINI_API_KEY=
FORCE_PRIMARY_FAIL=0
```

Set `FORCE_PRIMARY_FAIL=1` to make every primary (Groq) call fail so the Gemini fallback path runs on demand.

## Layout

- `store.py` — in-memory virtual-key store (`VirtualKey` dataclass, seeded dict).
- `providers.py` — Groq (primary) and Gemini (fallback) wrappers + `call_with_fallback`.
- `main.py` — FastAPI app: the two routes and the request lifecycle.

See `DECISIONS.md` for the reasoning behind each choice.
