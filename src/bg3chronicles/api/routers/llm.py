"""The language model that writes the journal (M2-08): provider, model, Ollama address, API keys
in the Windows Credential Manager (ADR-007), and a connection test that costs nothing."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool

from bg3chronicles.api.deps import AI, Ctx
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import LlmCheck, LlmKey, LlmSettingsUpdate, LlmStatus
from bg3chronicles.write import ai, keys, llm, pricing

router = APIRouter(prefix="/llm", tags=["llm"])


def _key_stored(provider: str) -> bool:
    try:
        return keys.has(provider)
    except keys.SecretError:
        return False


def _status(ctx: Ctx) -> dict[str, Any]:
    provider, model, url = llm.chosen(ctx.config)
    providers = []
    for p in pricing.PROVIDERS:
        models = []
        for m in pricing.MODELS[p]:
            price = m.price
            models.append({
                "id": m.id, "default": m.default,
                "input": price.input if price else None, "output": price.output if price else None,
                "long_from": price.long_from if price else None,
                "long_input": price.long_input if price else None,
                "long_output": price.long_output if price else None,
            })  # fmt: skip
        needs = p in keys.NEEDS_KEY
        providers.append({
            "id": p, "models": models, "needs_key": needs,
            "key_stored": needs and _key_stored(p), "pricing_url": pricing.SOURCES.get(p),
        })  # fmt: skip
    return {
        "settings": {"provider": provider, "model": model, "ollama_url": url},
        "providers": providers,
        "prices_checked": pricing.PRICES_CHECKED,
    }


@router.get("", response_model=LlmStatus)
async def status(ctx: Ctx) -> dict[str, Any]:
    return await run_in_threadpool(_status, ctx)


@router.put("/settings", response_model=LlmStatus)
async def update_settings(req: LlmSettingsUpdate, ctx: Ctx) -> dict[str, Any]:
    cfg = ctx.config
    sent = req.model_fields_set
    await run_in_threadpool(ai.settle, cfg)  # going back to the defaults keeps the features on
    if "provider" in sent:
        if req.provider != cfg.llm_provider and "model" not in sent:
            cfg.llm_model = None  # another provider's model makes no sense
        cfg.llm_provider = req.provider
    try:
        if "model" in sent:
            cfg.llm_model = llm.valid_model(req.model or "")
        if "ollama_url" in sent:
            cfg.ollama_url = llm.valid_url(req.ollama_url or "")
    except llm.LLMError as err:
        raise ApiError(422, err.code, **err.params) from err
    ctx.save_config()
    return await status(ctx)


def _secret_error(err: keys.SecretError) -> ApiError:
    return ApiError(404 if err.code == "llm_unknown_provider" else 422, err.code, **err.params)


@router.put("/keys/{provider}", response_model=LlmStatus)
async def put_key(provider: str, req: LlmKey, ctx: Ctx) -> dict[str, Any]:
    """Store the API key of a provider in the Credential Manager; it is never sent back."""
    try:
        await run_in_threadpool(keys.put, provider, req.key)
    except keys.SecretError as err:
        raise _secret_error(err) from err
    return await status(ctx)


@router.delete("/keys/{provider}", response_model=LlmStatus)
async def delete_key(provider: str, ctx: Ctx) -> dict[str, Any]:
    if await run_in_threadpool(ai.settle, ctx.config):  # the key may be all that says "on"
        ctx.save_config()
    try:
        await run_in_threadpool(keys.delete, provider)
    except keys.SecretError as err:
        raise _secret_error(err) from err
    return await status(ctx)


def error(err: llm.LLMError) -> ApiError:
    """Missing key, model or backend are the user's to fix here (409); the rest
    come from the provider (502)."""
    status_code = (
        409 if err.code in ("llm_key_missing", "llm_no_backend", "llm_model_missing") else 502
    )
    return ApiError(status_code, err.code, **err.params)


@router.post("/check", response_model=LlmCheck, dependencies=AI)
async def check(ctx: Ctx) -> dict[str, Any]:
    """Try the key, the address and the model without paying for a reply: Anthropic counts the
    tokens of a word, OpenAI reads the model, Ollama lists its models."""

    def run() -> dict[str, Any]:
        backend = llm.from_config(ctx.config)
        result = backend.check()
        return {"provider": backend.provider, "model": result.model, "detail": result.detail}

    try:
        return await run_in_threadpool(run)
    except llm.LLMError as err:
        raise error(err) from err
