"""Document ingestion: validate → extract → clean → chunk → embed (Ollama) → ChromaDB + SQLite FTS."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import uuid
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents.llm import LLMUnavailableError, get_llm
from app.core.config import get_settings
from app.core.errors import AppError, ConflictError
from app.core.security import utcnow
from app.database.session import SessionLocal
from app.models import DocumentChunk, KnowledgeDocument
from app.rag import vector_store
from app.rag.chunker import chunk_pages
from app.rag.extract import SUPPORTED_TYPES, ExtractionError, extract_text, validate_content
from app.services import settings_service

log = logging.getLogger("app.rag.ingest")
EMBED_BATCH = 16


def file_type_for(filename: str) -> str:
    ext = Path(filename).suffix.lower().lstrip(".")
    return "md" if ext == "markdown" else ext


def safe_title(filename: str) -> str:
    stem = Path(filename).stem
    return re.sub(r"[_\-]+", " ", stem).strip().title()[:200] or "Untitled document"


def store_upload(db: Session, *, filename: str, data: bytes, uploaded_by: int | None, title: str | None = None,
                 category: str = "general", is_published: bool = True) -> KnowledgeDocument:
    s = get_settings()
    filename = Path(filename or "document").name[:255]
    ftype = file_type_for(filename)
    if ftype not in SUPPORTED_TYPES:
        raise AppError(f"Unsupported file type '.{ftype}'. Allowed: PDF, TXT, MD, CSV, DOCX.", code="unsupported_type")
    if not data:
        raise AppError("The uploaded file is empty.", code="empty_file")
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise AppError(f"File exceeds the {s.max_upload_mb} MB limit.", status_code=413, code="file_too_large")
    try:
        validate_content(data, ftype)
    except ExtractionError as exc:
        raise AppError(str(exc), code="invalid_file") from exc
    digest = hashlib.sha256(data).hexdigest()
    dup = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.sha256 == digest))
    if dup:
        raise ConflictError(f"Duplicate document: identical content already uploaded as '{dup.title}'.",
                            code="duplicate_document", details={"document_id": dup.id})
    stored = f"kb_{uuid.uuid4().hex}.{ftype}"
    s.upload_path.mkdir(parents=True, exist_ok=True)
    (s.upload_path / stored).write_bytes(data)
    doc = KnowledgeDocument(
        title=(title or safe_title(filename))[:200], filename=filename, stored_name=stored, file_type=ftype,
        size_bytes=len(data), sha256=digest, category=category[:60] or "general", status="pending",
        is_published=is_published, uploaded_by_id=uploaded_by,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


async def ingest_document(document_id: int) -> dict:
    """Idempotent (re)index of one document. Safe to call from a background task."""
    db = SessionLocal()
    try:
        doc = db.get(KnowledgeDocument, document_id)
        if doc is None:
            return {"status": "missing"}
        doc.status, doc.error = "processing", None
        db.commit()
        path = get_settings().upload_path / doc.stored_name
        cfg = settings_service.get_all(db)
        try:
            pages = await asyncio.to_thread(extract_text, path, doc.file_type)
            chunks = chunk_pages(pages, int(cfg["rag.chunk_size_tokens"]), int(cfg["rag.chunk_overlap_tokens"]))
            if not chunks:
                raise ExtractionError("No extractable text was found in this document.")
        except (ExtractionError, OSError) as exc:
            doc.status, doc.error, doc.chunk_count = "failed", str(exc)[:1000], 0
            db.commit()
            return {"status": "failed", "error": str(exc)}

        await asyncio.to_thread(vector_store.delete_document, doc.id)
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
        rows = [DocumentChunk(document_id=doc.id, chunk_index=c.index, page_number=c.page, section=c.section,
                              content=c.content, token_count=c.token_count) for c in chunks]
        db.add_all(rows)
        db.commit()

        embedded, error = 0, None
        llm = get_llm()
        try:
            for start in range(0, len(rows), EMBED_BATCH):
                batch = rows[start:start + EMBED_BATCH]
                texts = [f"search_document: {doc.title}\n{(r.section or '')}\n{r.content}" for r in batch]
                vectors = await llm.embed(texts)
                ids = [f"chunk-{r.id}" for r in batch]
                metas = [{"document_id": doc.id, "chunk_id": r.id, "chunk_index": r.chunk_index,
                          "page": r.page_number or -1, "title": doc.title, "section": r.section or ""} for r in batch]
                await asyncio.to_thread(vector_store.upsert, ids, vectors, [r.content for r in batch], metas)
                for r, cid in zip(batch, ids, strict=True):
                    r.embedding_id, r.embedded = cid, True
                embedded += len(batch)
                db.commit()
        except LLMUnavailableError as exc:
            error = f"Embeddings unavailable ({exc}). Keyword search still works; reindex when Ollama is running."
            log.warning("embedding failed for document %s: %s", doc.id, exc)

        doc.chunk_count = len(rows)
        doc.page_count = len({p for p, _ in pages if p is not None}) or None
        doc.status = "indexed" if embedded == len(rows) else "partial"
        doc.error = error
        doc.last_indexed_at = utcnow()
        db.commit()
        return {"status": doc.status, "chunks": len(rows), "embedded": embedded}
    except Exception as exc:  # noqa: BLE001
        log.exception("ingestion crashed for document %s", document_id)
        db.rollback()
        doc = db.get(KnowledgeDocument, document_id)
        if doc:
            doc.status, doc.error = "failed", f"Unexpected error: {exc}"[:1000]
            db.commit()
        return {"status": "failed", "error": str(exc)}
    finally:
        db.close()


def delete_document(db: Session, doc: KnowledgeDocument) -> None:
    vector_store.delete_document(doc.id)
    path = get_settings().upload_path / doc.stored_name
    db.delete(doc)
    db.commit()
    try:
        path.unlink(missing_ok=True)
    except OSError:  # pragma: no cover
        log.warning("could not delete file %s", path)
