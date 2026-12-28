"""The language model that writes the journal (M2-08): one interface, three backends.

- ``anthropic``: Claude through the official ``anthropic`` SDK, streamed, with the server-side
  fallback for refusals on the models that have it;
- ``openai``: the Responses API through the official ``openai`` SDK, streamed;
- ``ollama``: a local Ollama server (``/api/chat``, newline-delimited JSON), nothing leaves the PC.

The fourth choice, a prompt package to paste into any chat, needs no backend: see
:mod:`.package`. The app goes online only here, and only when the user asks (writing, or testing
the connection, which costs nothing: it counts tokens or reads the model list).

Keys come from :mod:`.keys`, never from the configuration or the logs. Every failure becomes
an :class:`LLMError` with a code the interface translates.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from bg3chronicles.config import Config
from bg3chronicles.jobs import CancelToken
from bg3chronicles.write import ai, keys
from bg3chronicles.write.pricing import OLLAMA_URL, PROVIDERS, Provider, default_model

if TYPE_CHECKING:
    import httpx

MAX_OUTPUT = 32_000  # reply tokens when a prompt sets no limit
OLLAMA_CONTEXT = 32_768  # tokens of context asked of Ollama (its default is far smaller)
TIMEOUT = 600.0  # seconds without a byte before giving up on a reply
# Claude models whose refusals the API can hand to another model (server-side fallback)
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1")


@dataclass(frozen=True)
class Attachment:
    name: str  # e.g. "trascrizione.txt"
    text: str


@dataclass(frozen=True)
class Prompt:
    """Instructions (``system``), the request (``user``) and the material it works on."""

    system: str
    user: str
    attachments: tuple[Attachment, ...] = ()
    max_output: int = MAX_OUTPUT  # the reply's token limit

    def user_text(self) -> str:
        """The request with the attachments before it, each in a tagged block."""
        parts = [f'<document name="{a.name}">\n{a.text}\n</document>' for a in self.attachments]
        return "\n\n".join([*parts, self.user])

    def text(self) -> str:
        """Everything that is sent, to estimate its size."""
        return self.system + "\n\n" + self.user_text()


@dataclass(frozen=True)
class Reply:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    truncated: bool = False  # stopped at the token limit
    seconds: float = 0.0


@dataclass(frozen=True)
class Check:
    """The result of a connection test."""

    model: str
    detail: dict[str, Any] = field(default_factory=dict)


class LLMError(Exception):
    """Codes: ``llm_key_missing``, ``llm_auth``, ``llm_model_not_found``, ``llm_rate_limit``,
    ``llm_overloaded``, ``llm_bad_request``, ``llm_server``, ``llm_connection``,
    ``llm_refused``, ``llm_failed``, ``llm_no_backend``, ``llm_model_missing``,
    ``llm_ollama_unreachable``, ``ai_disabled``, and the codes of :class:`.keys.SecretError`."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code)
        self.code = code
        self.params = params


TextFn = Callable[[str], None]


class LLMBackend(Protocol):
    provider: Provider
    model: str

    def write(self, prompt: Prompt, on_text: TextFn, token: CancelToken) -> Reply:
        """Stream the reply, calling ``on_text`` with each piece; ``token`` stops it."""
        ...

    def check(self) -> Check:
        """Whether the key, the address and the model work, without paying for a reply."""
        ...


# --------------------------------------------------------------------------- Anthropic


def _anthropic_error(err: Exception, model: str) -> LLMError:
    import anthropic

    if isinstance(err, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return LLMError("llm_auth", provider="anthropic")
    if isinstance(err, anthropic.NotFoundError):
        return LLMError("llm_model_not_found", model=model)
    if isinstance(err, anthropic.RateLimitError):
        return LLMError("llm_rate_limit", provider="anthropic")
    if isinstance(err, anthropic.BadRequestError):
        return LLMError("llm_bad_request", message=err.message)
    if isinstance(err, anthropic.APIStatusError):
        # an error inside a stream arrives as a plain APIStatusError: branch on its type
        kind = getattr(err, "type", None) or ""
        if kind == "rate_limit_error":
            return LLMError("llm_rate_limit", provider="anthropic")
        if kind == "overloaded_error" or err.status_code == 529:
            return LLMError("llm_overloaded", provider="anthropic")
        return LLMError("llm_server", provider="anthropic", status=err.status_code)
    if isinstance(err, anthropic.APIConnectionError):
        return LLMError("llm_connection", provider="anthropic")
    return LLMError("llm_failed", message=str(err))


class AnthropicBackend:
    provider: Provider = "anthropic"

    def __init__(self, api_key: str, model: str, client: Any = None) -> None:
        import anthropic

        self.model = model
        self.client: Any = client or anthropic.Anthropic(api_key=api_key, timeout=TIMEOUT)

    def _messages(self, prompt: Prompt) -> list[dict[str, Any]]:
        return [{"role": "user", "content": prompt.user_text()}]

    def write(self, prompt: Prompt, on_text: TextFn, token: CancelToken) -> Reply:
        import anthropic

        extra: dict[str, Any] = {}
        if self.model in FALLBACK_MODELS:
            extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        start = time.monotonic()
        try:
            with self.client.beta.messages.stream(
                model=self.model,
                max_tokens=prompt.max_output,
                system=prompt.system,
                messages=self._messages(prompt),
                **extra,
            ) as stream:
                for piece in stream.text_stream:
                    token.check()
                    on_text(piece)
                final = stream.get_final_message()
        except anthropic.AnthropicError as err:
            raise _anthropic_error(err, self.model) from err
        if final.stop_reason == "refusal":
            details = getattr(final, "stop_details", None)
            raise LLMError("llm_refused", category=getattr(details, "category", None))
        text = "".join(b.text for b in final.content if getattr(b, "type", "") == "text")
        return Reply(
            text,
            final.model,
            final.usage.input_tokens,
            final.usage.output_tokens,
            final.stop_reason == "max_tokens",
            round(time.monotonic() - start, 1),
        )

    def check(self) -> Check:
        import anthropic

        try:
            counted = self.client.messages.count_tokens(
                model=self.model, messages=[{"role": "user", "content": "Ciao"}]
            )
        except anthropic.AnthropicError as err:
            raise _anthropic_error(err, self.model) from err
        return Check(self.model, {"input_tokens": counted.input_tokens})

    def count(self, prompt: Prompt) -> int:
        """The exact input tokens of ``prompt`` (free, needs the network)."""

        import anthropic

        try:
            counted = self.client.messages.count_tokens(
                model=self.model, system=prompt.system, messages=self._messages(prompt)
            )
        except anthropic.AnthropicError as err:
            raise _anthropic_error(err, self.model) from err
        return int(counted.input_tokens)


# --------------------------------------------------------------------------- OpenAI


def _openai_error(err: Exception, model: str) -> LLMError:
    import openai

    if isinstance(err, openai.AuthenticationError | openai.PermissionDeniedError):
        return LLMError("llm_auth", provider="openai")
    if isinstance(err, openai.NotFoundError):
        return LLMError("llm_model_not_found", model=model)
    if isinstance(err, openai.RateLimitError):
        return LLMError("llm_rate_limit", provider="openai")
    if isinstance(err, openai.BadRequestError):
        return LLMError("llm_bad_request", message=err.message)
    if isinstance(err, openai.APIStatusError):
        return LLMError("llm_server", provider="openai", status=err.status_code)
    if isinstance(err, openai.APIConnectionError):
        return LLMError("llm_connection", provider="openai")
    return LLMError("llm_failed", message=str(err))


class OpenAIBackend:
    provider: Provider = "openai"

    def __init__(self, api_key: str, model: str, client: Any = None) -> None:
        import openai

        self.model = model
        self.client: Any = client or openai.OpenAI(api_key=api_key, timeout=TIMEOUT)

    def write(self, prompt: Prompt, on_text: TextFn, token: CancelToken) -> Reply:
        import openai

        start = time.monotonic()
        try:
            with self.client.responses.stream(
                model=self.model,
                instructions=prompt.system,
                input=prompt.user_text(),
                max_output_tokens=prompt.max_output,
            ) as stream:
                for event in stream:
                    token.check()
                    if event.type == "response.output_text.delta":
                        on_text(event.delta)
                final = stream.get_final_response()
        except openai.OpenAIError as err:
            raise _openai_error(err, self.model) from err
        if final.status == "failed":
            raise LLMError("llm_failed", message=str(final.error))
        usage = final.usage
        reason = getattr(final.incomplete_details, "reason", None)
        if reason == "content_filter":
            raise LLMError("llm_refused", category="content_filter")
        return Reply(
            final.output_text,
            final.model,
            usage.input_tokens if usage else 0,
            usage.output_tokens if usage else 0,
            reason == "max_output_tokens",
            round(time.monotonic() - start, 1),
        )

    def check(self) -> Check:
        import openai

        try:
            info = self.client.models.retrieve(self.model)
        except openai.OpenAIError as err:
            raise _openai_error(err, self.model) from err
        return Check(info.id)


# --------------------------------------------------------------------------- Ollama


class OllamaBackend:
    provider: Provider = "ollama"

    def __init__(self, url: str, model: str, client: httpx.Client | None = None) -> None:
        import httpx

        self.url = url.rstrip("/")
        self.model = model
        self.client = client or httpx.Client(timeout=httpx.Timeout(TIMEOUT, connect=5.0))

    def _lines(self, prompt: Prompt) -> Iterator[dict[str, Any]]:
        body = {
            "model": self.model,
            "stream": True,
            "options": {"num_ctx": OLLAMA_CONTEXT, "num_predict": prompt.max_output},
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user_text()},
            ],
        }
        with self.client.stream("POST", f"{self.url}/api/chat", json=body) as response:
            if response.status_code == 404:
                raise LLMError("llm_model_not_found", model=self.model)
            if response.status_code >= 400:
                raise LLMError("llm_server", provider="ollama", status=response.status_code)
            for line in response.iter_lines():
                if line.strip():
                    yield json.loads(line)

    def write(self, prompt: Prompt, on_text: TextFn, token: CancelToken) -> Reply:
        import httpx

        start = time.monotonic()
        parts: list[str] = []
        last: dict[str, Any] = {}
        try:
            for data in self._lines(prompt):
                token.check()
                if data.get("error"):
                    raise LLMError("llm_failed", message=data["error"])
                piece = (data.get("message") or {}).get("content") or ""
                if piece:
                    parts.append(piece)
                    on_text(piece)
                last = data
        except httpx.TransportError as err:
            raise LLMError("llm_ollama_unreachable", url=self.url) from err
        except ValueError as err:  # not JSON: not an Ollama server
            raise LLMError("llm_failed", message=str(err)) from err
        return Reply(
            "".join(parts),
            self.model,
            int(last.get("prompt_eval_count") or 0),
            int(last.get("eval_count") or 0),
            last.get("done_reason") == "length",
            round(time.monotonic() - start, 1),
        )

    def models(self) -> list[str]:
        """The models installed in the Ollama server."""

        import httpx

        try:
            response = self.client.get(f"{self.url}/api/tags", timeout=10.0)
            response.raise_for_status()
            return sorted(m["name"] for m in response.json().get("models", []))
        except httpx.TransportError as err:
            raise LLMError("llm_ollama_unreachable", url=self.url) from err
        except (httpx.HTTPStatusError, ValueError, KeyError, TypeError) as err:
            raise LLMError("llm_failed", message=str(err)) from err

    def check(self) -> Check:
        installed = self.models()
        if self.model not in installed and f"{self.model}:latest" not in installed:
            raise LLMError("llm_model_not_found", model=self.model, installed=installed)
        return Check(self.model, {"installed": installed})


MODEL_ID = re.compile(r"^[\w.:/@-]{1,100}$")
URL = re.compile(r"^https?://[^\s/]+(/\S*)?$")


def valid_model(model: str) -> str | None:
    """A model id as the user typed it (``None`` when empty); ``llm_model_invalid`` else."""
    model = model.strip()
    if model and not MODEL_ID.match(model):
        raise LLMError("llm_model_invalid", model=model)
    return model or None


def valid_url(url: str) -> str | None:
    """An Ollama address (``None`` when empty); ``llm_url_invalid`` else."""
    url = url.strip().rstrip("/")
    if url and (len(url) > 300 or not URL.match(url)):
        raise LLMError("llm_url_invalid", url=url)
    return url or None


def chosen(cfg: Config) -> tuple[Provider, str | None, str]:
    """Provider, model and Ollama address from the settings, with the defaults filled in."""
    default: Provider = "anthropic"
    provider = next((p for p in PROVIDERS if p == cfg.llm_provider), default)
    return provider, cfg.llm_model or default_model(provider), cfg.ollama_url or OLLAMA_URL


def backend(provider: Provider, model: str | None, *, key: str | None = None,
            url: str | None = None) -> LLMBackend:  # fmt: skip
    """The backend for these settings; ``llm_key_missing`` without the key a provider needs."""
    if provider not in ("anthropic", "openai", "ollama"):
        raise LLMError("llm_no_backend", provider=provider)
    if not model:
        raise LLMError("llm_model_missing", provider=provider)
    if provider == "ollama":
        return OllamaBackend(url or OLLAMA_URL, model)
    if not key:
        raise LLMError("llm_key_missing", provider=provider)
    if provider == "anthropic":
        return AnthropicBackend(key, model)
    return OpenAIBackend(key, model)


def from_config(cfg: Config) -> LLMBackend:
    """The backend the settings choose, with its key from the Credential Manager;
    ``ai_disabled`` with the AI features off (M4-10): the last barrier before any request."""
    if not ai.enabled(cfg):
        raise LLMError("ai_disabled")
    provider, model, url = chosen(cfg)
    try:
        key = keys.get(provider) if provider in keys.NEEDS_KEY else None
    except keys.SecretError as err:
        raise LLMError(err.code, **err.params) from err
    return backend(provider, model, key=key, url=url)
