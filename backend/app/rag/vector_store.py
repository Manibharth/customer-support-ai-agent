"""Persistent ChromaDB wrapper. Embeddings are always supplied by us (Ollama nomic-embed-text)."""
from __future__ import annotations

import threading
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.core.config import get_settings

_lock = threading.Lock()
_clients: dict[str, Any] = {}


def _client():
    path = str(get_settings().chroma_path)
    with _lock:
        if path not in _clients:
            get_settings().chroma_path.mkdir(parents=True, exist_ok=True)
            _clients[path] = chromadb.PersistentClient(
                path=path, settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True)
            )
        return _clients[path]


def collection():
    return _client().get_or_create_collection(
        get_settings().chroma_collection, metadata={"hnsw:space": "cosine"}, embedding_function=None
    )


def upsert(ids: list[str], embeddings: list[list[float]], documents: list[str], metadatas: list[dict]) -> None:
    if ids:
        collection().upsert(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)


def query(embedding: list[float], k: int, where: dict | None = None) -> list[dict]:
    col = collection()
    count = col.count()
    if count == 0:
        return []
    res = col.query(query_embeddings=[embedding], n_results=min(k, count), where=where,
                    include=["distances", "documents", "metadatas"])
    out = []
    for i, cid in enumerate(res["ids"][0]):
        out.append({"id": cid, "distance": res["distances"][0][i], "document": res["documents"][0][i],
                    "metadata": res["metadatas"][0][i]})
    return out


def delete_document(document_id: int) -> None:
    col = collection()
    if col.count():
        col.delete(where={"document_id": document_id})


def count() -> int:
    try:
        return collection().count()
    except Exception:  # noqa: BLE001
        return -1


def reset_clients() -> None:
    with _lock:
        _clients.clear()
