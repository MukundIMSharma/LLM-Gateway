"""FastAPI gateway. Two routes, lifecycle per PLAN.md section 4:

  auth (401) -> budget via has_budget() (429) -> call_with_fallback()
  -> on success only: increment requests_used + add tokens -> respond.

Owns Bearer extraction and the 401/429 responses. The active budget path
is the naive check-then-act (PLAN.md section 3, "Concurrency"); the per-key
asyncio.Lock fix is written but commented out below it — documented,
inactive.
"""
from dotenv import load_dotenv
load_dotenv()

import store
from fastapi import FastAPI, Header, HTTPException, Request

from providers import call_with_fallback

app = FastAPI()


def _extract_key(authorization: str | None) -> str:
    """Bearer token out of the Authorization header. 401 if absent/malformed."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401, detail="Missing or malformed Authorization header"
        )
    return authorization[len("Bearer ") :].strip()


@app.post("/v1/chat/completions")
async def chat_completions(
    request: Request, authorization: str | None = Header(default=None)
):
    # 1. AUTH -> 401 on missing or unknown key.
    vk = _extract_key(authorization)
    key = store.KEYS.get(vk)
    if key is None:
        raise HTTPException(status_code=401, detail="Unknown key")

    # 2. BUDGET -> 429 once exhausted, before any provider call.
    #    Naive check-then-act (active path). The check reads has_budget()
    #    before the only await (the provider call), so N concurrent requests
    #    on a budget-1 key all pass here before any of them increments
    #    requests_used -> all N succeed. That is the predicted behaviour for
    #    the 10-parallel vk_edge test (PLAN.md section 3). The atomic fix is
    #    the commented-out asyncio.Lock version at the bottom of this file.
    if not key.has_budget():
        raise HTTPException(status_code=429, detail="Key over budget")

    body = await request.json()
    messages = body.get("messages", [])

    # 3. PROVIDER -> Groq, then Gemini once. Raises only if both fail.
    try:
        result = await call_with_fallback(messages)
    except Exception:
        # Both providers failed -> no charge (PLAN.md section 3, charging rule).
        raise HTTPException(status_code=502, detail="All providers failed")

    # 4. ON SUCCESS ONLY: charge the key.
    key.requests_used += 1
    key.tokens_in += result["tokens_in"]
    key.tokens_out += result["tokens_out"]

    # 5. RESPOND.
    return {
        "content": result["content"],
        "usage": {
            "prompt_tokens": result["tokens_in"],
            "completion_tokens": result["tokens_out"],
        },
    }


@app.get("/usage")
async def usage(key: str):
    """Pure read from store.KEYS — never touches providers. spend/budget/
    remaining are all in the same unit (requests) and agree:
    spend + remaining == budget."""
    vk = store.KEYS.get(key)
    if vk is None:
        raise HTTPException(status_code=404, detail="Unknown key")
    return {
        "key": vk.key,
        "requests": vk.requests_used,
        "tokens_in": vk.tokens_in,
        "tokens_out": vk.tokens_out,
        "spend": vk.requests_used,
        "budget": vk.budget,
        "remaining": vk.remaining(),
    }


# --- Concurrency fix (INACTIVE — documented, not the active path) -----------
# The active POST handler above is a naive check-then-act: has_budget() is
# read before the only await (the provider call), so N concurrent requests on
# a budget-1 key all pass the check before any increments requests_used ->
# all N succeed. That is the predicted 10/10 for the vk_edge test.
#
# To actually enforce the budget under concurrency, serialize the
# check-call-charge sequence per key with an asyncio.Lock so it is atomic:
#
# import asyncio
#
# _locks: dict[str, asyncio.Lock] = {}
#
# def _lock_for(vk: str) -> asyncio.Lock:
#     lock = _locks.get(vk)
#     if lock is None:
#         lock = asyncio.Lock()
#         _locks[vk] = lock
#     return lock
#
# @app.post("/v1/chat/completions")
# async def chat_completions(
#     request: Request, authorization: str | None = Header(default=None)
# ):
#     vk = _extract_key(authorization)
#     key = store.KEYS.get(vk)
#     if key is None:
#         raise HTTPException(status_code=401, detail="Unknown key")
#     async with _lock_for(vk):  # atomic check -> call -> charge for this key
#         if not key.has_budget():
#             raise HTTPException(status_code=429, detail="Key over budget")
#         body = await request.json()
#         messages = body.get("messages", [])
#         try:
#             result = await call_with_fallback(messages)
#         except Exception:
#             raise HTTPException(status_code=502, detail="All providers failed")
#         key.requests_used += 1
#         key.tokens_in += result["tokens_in"]
#         key.tokens_out += result["tokens_out"]
#     return {
#         "content": result["content"],
#         "usage": {
#             "prompt_tokens": result["tokens_in"],
#             "completion_tokens": result["tokens_out"],
#         },
#     }
