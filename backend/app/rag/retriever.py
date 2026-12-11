"""Hybrid retrieval: Chroma cosine similarity + SQLite FTS5 (BM25), fused with reciprocal-rank fusion."""
from __future__ import annotations

import asyncio
import re
from dataclasses import asdict, dataclass, field

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.agents.llm import LLMUnavailableError, get_llm
from app.models import DocumentChunk, KnowledgeDocument
from app.rag import vector_store
from app.services import settings_service
from app.utils.security_text import neutralize_untrusted

STOPWORDS = set("""a an the is are was were be been to of and or in on for with my your our i me you we it this that do does
did how what where when why who whom which can could would should will shall may might please hi hello hey thanks thank
about from at by as have has had not no yes if so but get got any there their them they he she his her its am im i'm want
need know tell much many some just also into than then very more most own same too only out up down off over under again
further once here all both each few other such nor let us via per""".split())


RELATIVE_CUTOFF = 0.12


@dataclass
class Hit:
    chunk_id: int
    document_id: int
    title: str
    page: int | None
    section: str | None
    content: str
    score: float
    semantic_score: float | None = None
    keyword_coverage: float | None = None
    sources: list[str] = field(default_factory=list)

    def citation(self) -> dict:
        return {"document_id": self.document_id, "chunk_id": self.chunk_id, "title": self.title,
                "page": self.page, "section": self.section, "score": round(self.score, 3),
                "snippet": self.content[:280]}

    def to_dict(self) -> dict:
        return asdict(self)


def query_terms(q: str) -> list[str]:
    terms = [t for t in re.findall(r"[a-z0-9]+", q.lower()) if len(t) >= 3 and t not in STOPWORDS]
    return list(dict.fromkeys(terms))[:12]


def _coverage(terms: list[str], content: str) -> float:
    if not terms:
        return 0.0
    low = content.lower()
    return sum(1 for t in terms if t[: max(4, len(t) - 2)] in low) / len(terms)


def keyword_search(db: Session, q: str, limit: int) -> list[tuple[int, float]]:
    terms = query_terms(q)
    if not terms or db.bind.dialect.name != "sqlite":
        return []
    match = " OR ".join(f'"{t}"' for t in terms)
    rows = db.execute(
        text("SELECT rowid, bm25(document_chunks_fts) AS rank FROM document_chunks_fts "
             "WHERE document_chunks_fts MATCH :q ORDER BY rank LIMIT :n"),
        {"q": match, "n": limit},
    ).all()
    return [(int(r[0]), float(r[1])) for r in rows]


async def search(db: Session, query: str, *, k: int | None = None, threshold: float | None = None,
                 hybrid: bool | None = None, published_only: bool = True) -> tuple[list[Hit], dict]:
    cfg = settings_service.get_all(db)
    k = k or int(cfg["rag.top_k"])
    k = max(1, min(k, 8))  # hard cap protects the local model's context window
    threshold = float(cfg["rag.relevance_threshold"]) if threshold is None else threshold
    hybrid = bool(cfg["rag.hybrid_search"]) if hybrid is None else hybrid
    stats: dict = {"mode": "hybrid" if hybrid else "semantic", "semantic_candidates": 0, "keyword_candidates": 0}
    query = query.strip()[:1000]
    terms = query_terms(query)

    semantic: dict[int, float] = {}
    try:
        vec = (await get_llm().embed([f"search_query: {query}"]))[0]
        for r in await asyncio.to_thread(vector_store.query, vec, k * 3):
            cid = int(r["metadata"].get("chunk_id", 0))
            semantic[cid] = 1.0 - float(r["distance"])
        stats["semantic_candidates"] = len(semantic)
    except LLMUnavailableError as exc:
        stats["embedding_error"] = str(exc)
        stats["mode"] = "keyword"
        hybrid = True  # fall back to keyword search when embeddings are unavailable

    keyword: dict[int, int] = {}
    if hybrid:
        for rank, (cid, _bm25) in enumerate(keyword_search(db, query, k * 3)):
            keyword[cid] = rank
        stats["keyword_candidates"] = len(keyword)

    ids = set(semantic) | set(keyword)
    if not ids:
        stats.update(hits=0, top_score=0.0)
        return [], stats

    stmt = (select(DocumentChunk, KnowledgeDocument).join(KnowledgeDocument)
            .where(DocumentChunk.id.in_(ids), KnowledgeDocument.status.in_(["indexed", "partial"])))
    if published_only:
        stmt = stmt.where(KnowledgeDocument.is_published.is_(True))
    rows = db.execute(stmt).all()

    sem_rank = {cid: i for i, (cid, _) in enumerate(sorted(semantic.items(), key=lambda x: -x[1]))}
    hits: list[Hit] = []
    for chunk, doc in rows:
        sem = semantic.get(chunk.id)
        cov = _coverage(terms, chunk.content + " " + doc.title + " " + (chunk.section or ""))
        sem_ok = sem is not None and sem >= threshold
        kw_ok = chunk.id in keyword and cov >= 0.5 and (len(terms) == 1 or cov * len(terms) >= 2)
        if not (sem_ok or kw_ok):
            continue
        rrf = 0.0
        if chunk.id in sem_rank:
            rrf += 1.0 / (60 + sem_rank[chunk.id])
        if chunk.id in keyword:
            rrf += 1.0 / (60 + keyword[chunk.id])
        # Keyword-only matches score below strong semantic matches; they mainly matter when embeddings are down.
        relevance = max(sem if sem_ok else 0.0, (0.25 + 0.35 * cov) if kw_ok else 0.0)
        if sem_ok and kw_ok:
            relevance = min(1.0, relevance + 0.05)
        hits.append(Hit(
            chunk_id=chunk.id, document_id=doc.id, title=doc.title, page=chunk.page_number, section=chunk.section,
            content=neutralize_untrusted(chunk.content), score=relevance, semantic_score=sem, keyword_coverage=cov,
            sources=[s for s, ok in (("semantic", sem_ok), ("keyword", kw_ok)) if ok],
        ))
        hits[-1]._rrf = rrf  # type: ignore[attr-defined]
    hits.sort(key=lambda h: (-(getattr(h, "_rrf", 0.0)), -h.score))
    hits = sorted(hits[:k], key=lambda h: -h.score)
    if hits:  # relative cut-off: drop weak secondary matches so citations stay relevant
        hits = [h for h in hits if h.score >= hits[0].score - RELATIVE_CUTOFF]
    stats.update(hits=len(hits), top_score=round(hits[0].score, 3) if hits else 0.0)
    return hits, stats
