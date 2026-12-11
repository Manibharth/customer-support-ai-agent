"""Local LLM access through Ollama (never a paid cloud API).

* ``OllamaLLM`` talks to http://127.0.0.1:11434 with explicit timeouts, a
  concurrency semaphore (protects an 8 GB M1 from parallel generations) and
  typed errors so callers can degrade gracefully.
* ``FakeLLM`` is a deterministic stand-in used by unit tests (LLM_PROVIDER=fake).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import re
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.config import get_settings

log = logging.getLogger("app.llm")


class LLMUnavailableError(RuntimeError):
    """Ollama is not running, the model is missing, or the request timed out."""


class BaseLLM:
    name = "base"

    async def health(self) -> dict[str, Any]:
        raise NotImplementedError

    async def list_models(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    async def chat(self, messages: list[dict], *, model: str | None = None, temperature: float = 0.3,
                   max_tokens: int = 400, json_schema: dict | None = None) -> str:
        raise NotImplementedError

    def chat_stream(self, messages: list[dict], *, model: str | None = None, temperature: float = 0.3,
                    max_tokens: int = 400) -> AsyncIterator[str]:
        raise NotImplementedError

    async def embed(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


class _LoopLocalSemaphore:
    """asyncio primitives are bound to an event loop; keep one per loop."""

    def __init__(self, value: int):
        self.value = value
        self._sems: dict[int, asyncio.Semaphore] = {}

    def get(self) -> asyncio.Semaphore:
        loop_id = id(asyncio.get_running_loop())
        if loop_id not in self._sems:
            self._sems[loop_id] = asyncio.Semaphore(self.value)
        return self._sems[loop_id]


class OllamaLLM(BaseLLM):
    name = "ollama"

    def __init__(self) -> None:
        s = get_settings()
        self.base_url = s.ollama_base_url.rstrip("/")
        self.default_model = s.ollama_model
        self.embedding_model = s.embedding_model
        self.timeout = httpx.Timeout(s.llm_timeout_seconds, connect=s.llm_connect_timeout_seconds)
        self.num_ctx = s.llm_num_ctx
        self._sem = _LoopLocalSemaphore(max(1, s.llm_max_concurrency))
        self._health_cache: tuple[float, dict] | None = None

    def _client(self, timeout: httpx.Timeout | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.base_url, timeout=timeout or self.timeout)

    async def health(self) -> dict[str, Any]:
        if self._health_cache and time.monotonic() - self._health_cache[0] < 10:
            return self._health_cache[1]
        result: dict[str, Any] = {"provider": "ollama", "base_url": self.base_url, "model": self.default_model,
                                  "embedding_model": self.embedding_model}
        try:
            async with self._client(httpx.Timeout(3.0)) as c:
                r = await c.get("/api/tags")
                r.raise_for_status()
                names = {m["name"] for m in r.json().get("models", [])}
            norm = names | {n.split(":")[0] for n in names if n.endswith(":latest")}
            result.update(
                available=True,
                model_available=self.default_model in norm,
                embedding_available=self.embedding_model in norm or f"{self.embedding_model}:latest" in names,
                installed_models=sorted(names),
            )
            if not result["model_available"]:
                result["error"] = f"Model '{self.default_model}' is not pulled. Run: ollama pull {self.default_model}"
            elif not result["embedding_available"]:
                result["error"] = f"Embedding model missing. Run: ollama pull {self.embedding_model}"
        except Exception as exc:  # noqa: BLE001
            result.update(available=False, model_available=False, embedding_available=False,
                          error=f"Ollama is not reachable at {self.base_url} ({type(exc).__name__}). Start it with `ollama serve`.")
        self._health_cache = (time.monotonic(), result)
        return result

    async def list_models(self) -> list[dict[str, Any]]:
        try:
            async with self._client(httpx.Timeout(5.0)) as c:
                r = await c.get("/api/tags")
                r.raise_for_status()
                return [
                    {"name": m["name"], "size": m.get("size"), "family": m.get("details", {}).get("family"),
                     "parameter_size": m.get("details", {}).get("parameter_size"),
                     "quantization": m.get("details", {}).get("quantization_level"),
                     "capabilities": m.get("capabilities", []), "modified_at": m.get("modified_at")}
                    for m in r.json().get("models", [])
                ]
        except Exception as exc:  # noqa: BLE001
            raise LLMUnavailableError(f"Ollama unavailable: {exc}") from exc

    def _payload(self, messages, model, temperature, max_tokens, stream, json_schema=None) -> dict:
        body = {
            "model": model or self.default_model,
            "messages": messages,
            "stream": stream,
            "keep_alive": "15m",
            "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": self.num_ctx},
        }
        if json_schema is not None:
            body["format"] = json_schema
        return body

    async def chat(self, messages, *, model=None, temperature=0.3, max_tokens=400, json_schema=None) -> str:
        async with self._sem.get():
            try:
                async with self._client() as c:
                    r = await c.post("/api/chat", json=self._payload(messages, model, temperature, max_tokens,
                                                                      False, json_schema))
                    if r.status_code == 404:
                        raise LLMUnavailableError(f"Model '{model or self.default_model}' not found in Ollama.")
                    r.raise_for_status()
                    return r.json().get("message", {}).get("content", "")
            except LLMUnavailableError:
                raise
            except (httpx.HTTPError, ValueError) as exc:
                raise LLMUnavailableError(f"Ollama chat failed: {type(exc).__name__}: {exc}") from exc

    async def chat_stream(self, messages, *, model=None, temperature=0.3, max_tokens=400) -> AsyncIterator[str]:
        async with self._sem.get():
            try:
                async with self._client() as c:
                    async with c.stream("POST", "/api/chat",
                                        json=self._payload(messages, model, temperature, max_tokens, True)) as r:
                        if r.status_code == 404:
                            raise LLMUnavailableError(f"Model '{model or self.default_model}' not found in Ollama.")
                        r.raise_for_status()
                        async for line in r.aiter_lines():
                            if not line.strip():
                                continue
                            data = json.loads(line)
                            if data.get("error"):
                                raise LLMUnavailableError(data["error"])
                            piece = data.get("message", {}).get("content", "")
                            if piece:
                                yield piece
                            if data.get("done"):
                                break
            except LLMUnavailableError:
                raise
            except (httpx.HTTPError, ValueError) as exc:
                raise LLMUnavailableError(f"Ollama stream failed: {type(exc).__name__}: {exc}") from exc

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            async with self._client(httpx.Timeout(120.0, connect=3.0)) as c:
                r = await c.post("/api/embed", json={"model": self.embedding_model, "input": texts,
                                                      "keep_alive": "15m"})
                if r.status_code == 404:
                    raise LLMUnavailableError(f"Embedding model '{self.embedding_model}' not found.")
                r.raise_for_status()
                vectors = r.json().get("embeddings") or []
                if len(vectors) != len(texts):
                    raise LLMUnavailableError("Embedding count mismatch from Ollama")
                return vectors
        except LLMUnavailableError:
            raise
        except (httpx.HTTPError, ValueError) as exc:
            raise LLMUnavailableError(f"Ollama embeddings failed: {type(exc).__name__}: {exc}") from exc


class FakeLLM(BaseLLM):
    """Deterministic LLM for unit tests.

    * chat(): echoes the reference answer between <reference_answer> tags in the
      system prompt (so generation is grounded and predictable).
    * chat(json_schema=...): returns a fixed low-confidence classification.
    * embed(): hashed bag-of-words vectors, so lexical overlap => cosine similarity.
    """

    name = "fake"
    DIM = 256

    def __init__(self, available: bool = True, classification: dict | None = None):
        self.available = available
        self.classification = classification or {"intent": "general", "confidence": 0.5,
                                                 "sentiment": "neutral", "order_number": None}
        self.calls: list[dict] = []

    async def health(self):
        return {"provider": "fake", "available": self.available, "model_available": self.available,
                "embedding_available": self.available, "model": "fake", "embedding_model": "fake-embed"}

    async def list_models(self):
        if not self.available:
            raise LLMUnavailableError("fake unavailable")
        return [{"name": "fake", "size": 0, "family": "fake", "parameter_size": "0", "quantization": None,
                 "capabilities": ["completion"], "modified_at": None}]

    def _check(self):
        if not self.available:
            raise LLMUnavailableError("Fake LLM configured as unavailable")

    @staticmethod
    def _reference(messages) -> str:
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        found = re.findall(r"<reference_answer>\n(.*?)\n</reference_answer>", system, re.S)
        return found[-1].strip() if found and found[-1].strip() else "Thanks for reaching out! How can I help you today?"

    async def chat(self, messages, *, model=None, temperature=0.3, max_tokens=400, json_schema=None) -> str:
        self._check()
        self.calls.append({"type": "chat", "json": json_schema is not None})
        if json_schema is not None:
            return json.dumps(self.classification)
        return self._reference(messages)

    async def chat_stream(self, messages, *, model=None, temperature=0.3, max_tokens=400):
        self._check()
        self.calls.append({"type": "stream"})
        text = self._reference(messages)
        for i in range(0, len(text), 12):
            yield text[i:i + 12]
            await asyncio.sleep(0)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self._check()
        out = []
        for t in texts:
            vec = [0.0] * self.DIM
            body = re.sub(r"^(search_query|search_document):\s*", "", t.lower())
            for tok in re.findall(r"[a-z0-9]+", body):
                if len(tok) < 3:
                    continue
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                vec[h % self.DIM] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out


_llm: BaseLLM | None = None


def get_llm() -> BaseLLM:
    global _llm
    if _llm is None:
        _llm = FakeLLM() if get_settings().llm_provider == "fake" else OllamaLLM()
    return _llm


def set_llm(llm: BaseLLM | None) -> None:
    """Override the global LLM (tests)."""
    global _llm
    _llm = llm
