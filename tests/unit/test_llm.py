"""The language model backends (M2-08) with fake clients: nothing here goes online."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Any

import anthropic
import httpx
import keyring.errors
import openai
import pytest

from bg3chronicles.config import Config
from bg3chronicles.jobs import Cancelled, CancelToken
from bg3chronicles.write import keys, llm, package, pricing
from bg3chronicles.write.llm import Attachment, LLMError, Prompt

PROMPT = Prompt("Sei un cronista.", "Scrivi il capitolo.", (Attachment("note.txt", "Uovo rotto."),))
REQ = httpx.Request("POST", "https://api.example/v1")


class FakeStore:
    """A keyring backend in memory."""

    def __init__(self) -> None:
        self.data: dict[tuple[str, str], str] = {}
        self.broken = False

    def _check(self) -> None:
        if self.broken:
            raise keyring.errors.KeyringError("locked")

    def get_password(self, service: str, user: str) -> str | None:
        self._check()
        return self.data.get((service, user))

    def set_password(self, service: str, user: str, value: str) -> None:
        self._check()
        self.data[(service, user)] = value

    def delete_password(self, service: str, user: str) -> None:
        self._check()
        if self.data.pop((service, user), None) is None:
            raise keyring.errors.PasswordDeleteError("none")


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> FakeStore:
    fake = FakeStore()
    monkeypatch.setattr(keys, "_store", fake)
    return fake


def status_error(cls: Any, code: int, **attrs: Any) -> Any:
    err = cls("boom", response=httpx.Response(code, request=REQ), body=None)
    for name, value in attrs.items():
        setattr(err, name, value)
    return err


def collect() -> tuple[list[str], Callable[[str], None]]:
    pieces: list[str] = []
    return pieces, pieces.append


# --------------------------------------------------------------------------- pricing


def test_pricing() -> None:
    assert pricing.default_model("anthropic") == "claude-opus-5-5"
    assert pricing.default_model("openai") == "gpt-6.2-sol"
    assert pricing.default_model("ollama") is None
    assert pricing.price("ollama", "llama4") == pricing.Price(0.0, 0.0)
    assert pricing.price("anthropic", "claude-unknown") is None
    assert pricing.tokens("") == 0 and pricing.tokens("abcdefg") == 2
    opus = pricing.price("anthropic", "claude-opus-5-5")
    assert opus is not None and pricing.cost(opus, 1_000_000, 100_000) == 4 + 2
    haiku = pricing.price("anthropic", "claude-haiku-5-5")
    assert haiku is not None and haiku.long_from == 100_000
    assert pricing.cost(haiku, 100_000, 0) == pytest.approx(0.01)
    assert pricing.cost(haiku, 200_000, 1_000_000) == pytest.approx(0.1 + 2.5)  # long tier
    e = pricing.estimate("anthropic", "claude-opus-5-5", "x" * 35_000, 32_000)
    assert (e.input_tokens, e.output_tokens) == (10_000, 32_000)
    assert e.cost_usd == pytest.approx(0.04 + 0.64) and e.prices_checked == pricing.PRICES_CHECKED
    assert pricing.estimate("openai", "gpt-unknown", "x", 10).cost_usd is None
    assert pricing.estimate("export", "", "x", 10).cost_usd == 0
    for provider in pricing.PROVIDERS:
        assert sum(m.default for m in pricing.MODELS[provider]) <= 1


def test_prompt_text() -> None:
    assert PROMPT.user_text() == (
        '<document name="note.txt">\nUovo rotto.\n</document>\n\nScrivi il capitolo.'
    )
    assert PROMPT.text().startswith("Sei un cronista.\n\n<document")
    assert Prompt("s", "u").user_text() == "u"


# --------------------------------------------------------------------------- Anthropic


class FakeAnthropic:
    def __init__(self, final: Any = None, pieces: tuple[str, ...] = (), error: Any = None):
        self.final = final
        self.pieces = pieces
        self.error = error
        self.calls: list[dict[str, Any]] = []
        self.beta = NS(messages=NS(stream=self._stream))
        self.messages = NS(count_tokens=self._count)

    @contextmanager
    def _stream(self, **kw: Any) -> Iterator[Any]:
        self.calls.append(kw)
        if self.error:
            raise self.error
        yield NS(text_stream=iter(self.pieces), get_final_message=lambda: self.final)

    def _count(self, **kw: Any) -> Any:
        self.calls.append(kw)
        if self.error:
            raise self.error
        return NS(input_tokens=7)


def claude_message(stop: str = "end_turn", **extra: Any) -> Any:
    return NS(
        stop_reason=stop,
        model="claude-opus-5-5",
        usage=NS(input_tokens=120, output_tokens=30),
        content=[NS(type="thinking", thinking="..."), NS(type="text", text="Capitolo 1")],
        **extra,
    )


def test_anthropic_write() -> None:
    fake = FakeAnthropic(claude_message(), ("Capi", "tolo 1"))
    backend = llm.AnthropicBackend("sk-test", "claude-opus-5-5", client=fake)
    pieces, on_text = collect()
    reply = backend.write(PROMPT, on_text, CancelToken())
    assert pieces == ["Capi", "tolo 1"]
    assert (reply.text, reply.model, reply.input_tokens, reply.output_tokens) == (
        "Capitolo 1", "claude-opus-5-5", 120, 30,
    )  # fmt: skip
    assert not reply.truncated
    call = fake.calls[0]
    assert call["system"] == PROMPT.system and call["max_tokens"] == llm.MAX_OUTPUT
    assert call["messages"] == [{"role": "user", "content": PROMPT.user_text()}]
    assert call["betas"] == [llm.FALLBACK_BETA] and call["fallbacks"] == "default"

    fake = FakeAnthropic(claude_message("max_tokens"), ("x",))
    backend = llm.AnthropicBackend("sk-test", "claude-haiku-5-5", client=fake)
    short = Prompt("s", "u", max_output=500)
    assert backend.write(short, lambda s: None, CancelToken()).truncated
    assert fake.calls[0]["max_tokens"] == 500
    assert "betas" not in fake.calls[0]  # no server-side fallback on Haiku


def test_anthropic_refusal_and_cancel() -> None:
    final = claude_message("refusal", stop_details=NS(category="cyber"))
    backend = llm.AnthropicBackend("k", "claude-opus-5-5", client=FakeAnthropic(final, ("a",)))
    with pytest.raises(LLMError) as err:
        backend.write(PROMPT, lambda s: None, CancelToken())
    assert err.value.code == "llm_refused" and err.value.params == {"category": "cyber"}

    token = CancelToken()
    token.cancel()
    backend = llm.AnthropicBackend("k", "claude-opus-5-5",
                                   client=FakeAnthropic(claude_message(), ("a",)))  # fmt: skip
    with pytest.raises(Cancelled):
        backend.write(PROMPT, lambda s: None, token)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (status_error(anthropic.AuthenticationError, 401), "llm_auth"),
        (status_error(anthropic.PermissionDeniedError, 403), "llm_auth"),
        (status_error(anthropic.NotFoundError, 404), "llm_model_not_found"),
        (status_error(anthropic.RateLimitError, 429), "llm_rate_limit"),
        (status_error(anthropic.BadRequestError, 400), "llm_bad_request"),
        (status_error(anthropic.APIStatusError, 500, type="rate_limit_error"), "llm_rate_limit"),
        (status_error(anthropic.APIStatusError, 200, type="overloaded_error"), "llm_overloaded"),
        (status_error(anthropic.APIStatusError, 529), "llm_overloaded"),
        (status_error(anthropic.InternalServerError, 500), "llm_server"),
        (anthropic.APIConnectionError(request=REQ), "llm_connection"),
        (anthropic.AnthropicError("odd"), "llm_failed"),
    ],
)
def test_anthropic_errors(error: Exception, code: str) -> None:
    backend = llm.AnthropicBackend("k", "claude-opus-5-5", client=FakeAnthropic(error=error))
    for call in (lambda: backend.write(PROMPT, lambda s: None, CancelToken()), backend.check):
        with pytest.raises(LLMError) as err:
            call()
        assert err.value.code == code
    with pytest.raises(LLMError):
        backend.count(PROMPT)


def test_anthropic_check_and_count() -> None:
    fake = FakeAnthropic()
    backend = llm.AnthropicBackend("k", "claude-sonnet-5-5", client=fake)
    assert backend.check() == llm.Check("claude-sonnet-5-5", {"input_tokens": 7})
    assert backend.count(PROMPT) == 7
    assert fake.calls[1]["system"] == PROMPT.system
    assert isinstance(llm.AnthropicBackend("k", "m").client, anthropic.Anthropic)


# --------------------------------------------------------------------------- OpenAI


class FakeOpenAI:
    def __init__(self, final: Any = None, events: tuple[Any, ...] = (), error: Any = None):
        self.final = final
        self.events = events
        self.error = error
        self.calls: list[dict[str, Any]] = []
        self.responses = NS(stream=self._stream)
        self.models = NS(retrieve=self._retrieve)

    @contextmanager
    def _stream(self, **kw: Any) -> Iterator[Any]:
        self.calls.append(kw)
        if self.error:
            raise self.error

        class Stream:
            def __iter__(s) -> Iterator[Any]:
                return iter(self.events)

            def get_final_response(s) -> Any:
                return self.final

        yield Stream()

    def _retrieve(self, model: str) -> Any:
        if self.error:
            raise self.error
        return NS(id=model)


def gpt_response(status: str = "completed", reason: str | None = None, usage: bool = True) -> Any:
    return NS(
        status=status,
        error=NS(message="bad") if status == "failed" else None,
        incomplete_details=NS(reason=reason) if reason else None,
        usage=NS(input_tokens=50, output_tokens=9) if usage else None,
        output_text="Capitolo",
        model="gpt-6.2-sol",
    )


def test_openai_write() -> None:
    events = (
        NS(type="response.created"),
        NS(type="response.output_text.delta", delta="Capi"),
        NS(type="response.output_text.delta", delta="tolo"),
    )
    fake = FakeOpenAI(gpt_response(), events)
    backend = llm.OpenAIBackend("sk", "gpt-6.2-sol", client=fake)
    pieces, on_text = collect()
    reply = backend.write(PROMPT, on_text, CancelToken())
    assert pieces == ["Capi", "tolo"]
    assert (reply.text, reply.input_tokens, reply.output_tokens, reply.truncated) == (
        "Capitolo", 50, 9, False,
    )  # fmt: skip
    assert fake.calls[0]["instructions"] == PROMPT.system
    assert fake.calls[0]["input"] == PROMPT.user_text()

    fake = FakeOpenAI(gpt_response("incomplete", "max_output_tokens", usage=False))
    reply = llm.OpenAIBackend("sk", "m", client=fake).write(PROMPT, on_text, CancelToken())
    assert reply.truncated and reply.input_tokens == 0

    for final, code in ((gpt_response("failed"), "llm_failed"),
                        (gpt_response("incomplete", "content_filter"), "llm_refused")):  # fmt: skip
        with pytest.raises(LLMError) as err:
            llm.OpenAIBackend("sk", "m", client=FakeOpenAI(final)).write(
                PROMPT, on_text, CancelToken()
            )
        assert err.value.code == code
    assert llm.OpenAIBackend("sk", "gpt-x", client=FakeOpenAI()).check() == llm.Check("gpt-x")
    assert isinstance(llm.OpenAIBackend("sk", "m").client, openai.OpenAI)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (status_error(openai.AuthenticationError, 401), "llm_auth"),
        (status_error(openai.PermissionDeniedError, 403), "llm_auth"),
        (status_error(openai.NotFoundError, 404), "llm_model_not_found"),
        (status_error(openai.RateLimitError, 429), "llm_rate_limit"),
        (status_error(openai.BadRequestError, 400), "llm_bad_request"),
        (status_error(openai.InternalServerError, 500), "llm_server"),
        (openai.APIConnectionError(request=REQ), "llm_connection"),
        (openai.OpenAIError("odd"), "llm_failed"),
    ],
)
def test_openai_errors(error: Exception, code: str) -> None:
    backend = llm.OpenAIBackend("sk", "m", client=FakeOpenAI(error=error))
    for call in (lambda: backend.write(PROMPT, lambda s: None, CancelToken()), backend.check):
        with pytest.raises(LLMError) as err:
            call()
        assert err.value.code == code


# --------------------------------------------------------------------------- Ollama


def ollama(handler: Callable[[httpx.Request], httpx.Response], model: str = "llama4") -> Any:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return llm.OllamaBackend("http://pc:11434/", model, client=client)


def ndjson(*lines: dict[str, Any]) -> bytes:
    return b"\n".join(json.dumps(x).encode() for x in lines) + b"\n\n"


def test_ollama_write() -> None:
    seen: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(200, content=ndjson(
            {"message": {"content": "Capi"}},
            {"message": {"content": "tolo"}},
            {"message": {"content": ""}, "done": True, "done_reason": "length",
             "prompt_eval_count": 80, "eval_count": 12},
        ))  # fmt: skip

    pieces, on_text = collect()
    reply = ollama(handler).write(PROMPT, on_text, CancelToken())
    assert pieces == ["Capi", "tolo"]
    assert (reply.text, reply.model, reply.input_tokens, reply.output_tokens, reply.truncated) == (
        "Capitolo", "llama4", 80, 12, True,
    )  # fmt: skip
    url, body = seen[0]
    assert url == "http://pc:11434/api/chat" and body["stream"] is True
    assert body["options"] == {"num_ctx": llm.OLLAMA_CONTEXT, "num_predict": llm.MAX_OUTPUT}
    assert body["messages"][0] == {"role": "system", "content": PROMPT.system}


@pytest.mark.parametrize(
    ("response", "code"),
    [
        (httpx.Response(404), "llm_model_not_found"),
        (httpx.Response(500), "llm_server"),
        (httpx.Response(200, content=ndjson({"error": "out of memory"})), "llm_failed"),
        (httpx.Response(200, content=b"<html>\n"), "llm_failed"),
    ],
)
def test_ollama_write_errors(response: httpx.Response, code: str) -> None:
    with pytest.raises(LLMError) as err:
        ollama(lambda r: response).write(PROMPT, lambda s: None, CancelToken())
    assert err.value.code == code


def test_ollama_unreachable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    backend = ollama(refuse)
    for call in (lambda: backend.write(PROMPT, lambda s: None, CancelToken()), backend.check):
        with pytest.raises(LLMError) as err:
            call()
        assert err.value.code == "llm_ollama_unreachable"
        assert err.value.params == {"url": "http://pc:11434"}
    assert isinstance(llm.OllamaBackend("http://x", "m").client, httpx.Client)


def test_ollama_check() -> None:
    tags = {"models": [{"name": "qwen3:8b"}, {"name": "llama4:latest"}]}
    ok = ollama(lambda r: httpx.Response(200, json=tags))
    assert ok.check() == llm.Check("llama4", {"installed": ["llama4:latest", "qwen3:8b"]})
    assert ollama(lambda r: httpx.Response(200, json=tags), "qwen3:8b").check().model == "qwen3:8b"
    with pytest.raises(LLMError) as err:
        ollama(lambda r: httpx.Response(200, json=tags), "mistral").check()
    assert err.value.code == "llm_model_not_found"
    assert err.value.params["installed"] == ["llama4:latest", "qwen3:8b"]
    for bad in (httpx.Response(500), httpx.Response(200, content=b"nope"),
                httpx.Response(200, json={"models": [{}]})):  # fmt: skip
        with pytest.raises(LLMError) as err:
            ollama(lambda r, bad=bad: bad).models()
        assert err.value.code == "llm_failed"


# --------------------------------------------------------------------------- choosing


def test_validators() -> None:
    assert llm.valid_model("  qwen3:8b ") == "qwen3:8b"
    assert llm.valid_model("hf.co/org/model@q4") == "hf.co/org/model@q4"
    assert llm.valid_model("") is None
    for bad in ("two words", "x" * 101, "a;b"):
        with pytest.raises(LLMError, match="llm_model_invalid"):
            llm.valid_model(bad)
    assert llm.valid_url(" http://192.168.1.5:11434/ ") == "http://192.168.1.5:11434"
    assert llm.valid_url("") is None
    for bad in ("localhost:11434", "ftp://x", "http://a b", "http://x/" + "y" * 300):
        with pytest.raises(LLMError, match="llm_url_invalid"):
            llm.valid_url(bad)


def test_chosen_and_backend(store: FakeStore) -> None:
    assert llm.chosen(Config()) == ("anthropic", "claude-opus-5-5", pricing.OLLAMA_URL)
    cfg = Config(llm_provider="ollama", llm_model="qwen3", ollama_url="http://pc:1")
    assert llm.chosen(cfg) == ("ollama", "qwen3", "http://pc:1")
    assert llm.chosen(Config(llm_provider="ollama")) == ("ollama", None, pricing.OLLAMA_URL)

    for provider, model, kw, code in (
        ("export", "x", {}, "llm_no_backend"),
        ("ollama", None, {}, "llm_model_missing"),
        ("openai", "gpt", {}, "llm_key_missing"),
    ):
        with pytest.raises(LLMError) as err:
            llm.backend(provider, model, **kw)  # type: ignore[arg-type]
        assert err.value.code == code
    assert isinstance(llm.backend("ollama", "m"), llm.OllamaBackend)
    assert isinstance(llm.backend("openai", "m", key="sk"), llm.OpenAIBackend)

    on = Config(ai_enabled=True)
    with pytest.raises(LLMError, match="llm_key_missing"):
        llm.from_config(on)
    keys.put("anthropic", "sk-ant")
    got = llm.from_config(Config())
    assert isinstance(got, llm.AnthropicBackend) and got.model == "claude-opus-5-5"
    assert isinstance(llm.from_config(cfg), llm.OllamaBackend)
    store.broken = True
    with pytest.raises(LLMError, match="credential_store_failed"):
        llm.from_config(on)


# --------------------------------------------------------------------------- keys


def test_keys(store: FakeStore) -> None:
    assert not keys.has("openai")
    keys.put("openai", "  sk-proj-123\n")
    assert keys.get("openai") == "sk-proj-123"
    assert store.data == {("BG3Chronicles", "openai"): "sk-proj-123"}
    assert keys.delete("openai") and not keys.delete("openai")
    for bad in ("", "   ", "sk 123", "x" * 513):
        with pytest.raises(keys.SecretError, match="llm_key_invalid"):
            keys.put("openai", bad)
    with pytest.raises(keys.SecretError, match="llm_unknown_provider"):
        keys.get("ollama")
    store.broken = True
    for call in (lambda: keys.get("openai"), lambda: keys.put("openai", "k"),
                 lambda: keys.delete("openai")):  # fmt: skip
        with pytest.raises(keys.SecretError, match="credential_store_failed"):
            call()


def test_real_store_is_the_credential_manager(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(keys, "_store", None)
    got = keys.store()
    assert got is keys.store()
    if keys.sys.platform == "win32":
        assert type(got).__name__ == "WinVaultKeyring"


# --------------------------------------------------------------------------- package


def test_package(tmp_path: Path) -> None:
    prompt = Prompt(
        "Sei un cronista.\n",
        "Scrivi.",
        (Attachment("../trascrizione.txt", "Ciao"), Attachment("trascrizione.txt", "Bis"),
         Attachment("risposta.md", "trap"), Attachment("...", "vuoto")),
    )  # fmt: skip
    folder = tmp_path / "pacchetto"
    files = package.write(prompt, folder, "it")
    assert files == ["LEGGIMI.md", "istruzioni.md", "trascrizione.txt", "_trascrizione.txt",
                     "_risposta.md", "allegato.txt", "risposta.md"]  # fmt: skip
    assert (folder / "istruzioni.md").read_text("utf-8") == "Sei un cronista.\n\n---\n\nScrivi.\n"
    assert (folder / "_trascrizione.txt").read_text("utf-8") == "Bis"
    readme = (folder / "LEGGIMI.md").read_text("utf-8")
    assert "istruzioni.md" in readme and "risposta.md" in readme and "_risposta.md" in readme
    assert package.read_reply(folder) is None

    (folder / "risposta.md").write_text("﻿# Capitolo\n", encoding="utf-8")
    package.write(prompt, folder, "en")  # writing again keeps the reply
    assert (folder / "README.md").exists()
    assert package.read_reply(folder) == "# Capitolo"
    assert package.read_reply(tmp_path / "nowhere") is None

    alone = tmp_path / "solo"
    package.write(Prompt("Sei un cronista.\n", "Scrivi."), alone, "it")
    readme = (alone / "LEGGIMI.md").read_text("utf-8")
    assert "Allega" not in readme and "istruzioni.md" in readme and "risposta.md" in readme
