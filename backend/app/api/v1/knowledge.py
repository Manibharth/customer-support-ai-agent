"""Knowledge base: upload/ingest (admin), list, search (everyone), reindex, delete, public articles."""
from __future__ import annotations

import asyncio
import hashlib
import re

from fastapi import APIRouter, BackgroundTasks, File, Form, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.api.deps import DB, AdminUser, CurrentUser, Pagination, is_staff
from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.models import DocumentChunk, KnowledgeDocument
from app.rag import ingest, retriever, vector_store
from app.schemas.common import Page
from app.services.audit import agent_log, audit

router = APIRouter(prefix="/knowledge", tags=["Knowledge Base"])


def doc_to_dict(d: KnowledgeDocument) -> dict:
    return {"id": d.id, "title": d.title, "filename": d.filename, "file_type": d.file_type, "size_bytes": d.size_bytes,
            "category": d.category, "status": d.status, "error": d.error, "chunk_count": d.chunk_count,
            "page_count": d.page_count, "is_published": d.is_published,
            "last_indexed_at": d.last_indexed_at.isoformat() if d.last_indexed_at else None,
            "created_at": d.created_at.isoformat() if d.created_at else None}


@router.post("/upload", status_code=202, summary="Upload a document (PDF, TXT, MD, CSV, DOCX) and index it")
async def upload(background: BackgroundTasks, user: AdminUser, db: DB, file: UploadFile = File(...),
                 title: str | None = Form(None, max_length=200), category: str = Form("general", max_length=60),
                 is_published: bool = Form(True)) -> dict:
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    doc = ingest.store_upload(db, filename=file.filename or "document", data=data, uploaded_by=user.id, title=title,
                              category=category, is_published=is_published)
    background.add_task(ingest.ingest_document, doc.id)
    audit(db, "knowledge.upload", actor_id=user.id, actor_role=user.role_name, resource_type="document",
          resource_id=doc.id, details={"filename": doc.filename, "size": doc.size_bytes})
    return doc_to_dict(doc)


@router.get("/documents", response_model=Page[dict], summary="List knowledge documents")
def list_documents(user: CurrentUser, db: DB, pg: Pagination, q: str | None = Query(None, max_length=200),
                   status: str | None = None, category: str | None = None) -> Page[dict]:
    stmt = select(KnowledgeDocument)
    if not is_staff(user):
        stmt = stmt.where(KnowledgeDocument.is_published.is_(True), KnowledgeDocument.status.in_(("indexed", "partial")))
    if q:
        stmt = stmt.where(or_(KnowledgeDocument.title.ilike(f"%{q}%"), KnowledgeDocument.filename.ilike(f"%{q}%")))
    if status:
        stmt = stmt.where(KnowledgeDocument.status == status)
    if category:
        stmt = stmt.where(KnowledgeDocument.category == category)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(KnowledgeDocument.created_at.desc()).offset(pg.offset).limit(pg.page_size)).all()
    return Page.build([doc_to_dict(d) for d in rows], total, pg.page, pg.page_size)


@router.get("/documents/{document_id}", summary="Document with its text (article view)")
def get_document(document_id: int, user: CurrentUser, db: DB) -> dict:
    d = db.get(KnowledgeDocument, document_id)
    if d is None or (not is_staff(user) and not d.is_published):
        raise NotFoundError("Document not found.")
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == d.id).order_by(DocumentChunk.chunk_index)).all()
    out = doc_to_dict(d)
    out["chunks"] = [{"index": c.chunk_index, "page": c.page_number, "section": c.section, "content": c.content,
                      "token_count": c.token_count, "embedded": c.embedded} for c in chunks]
    return out


class DocumentUpdate(BaseModel):
    title: str | None = Field(None, min_length=2, max_length=200)
    category: str | None = Field(None, max_length=60)
    is_published: bool | None = None


@router.patch("/documents/{document_id}", summary="Edit title/category/publication (admin)")
def update_document(document_id: int, body: DocumentUpdate, user: AdminUser, db: DB) -> dict:
    d = db.get(KnowledgeDocument, document_id)
    if d is None:
        raise NotFoundError("Document not found.")
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(d, k, v)
    db.commit()
    audit(db, "knowledge.update", actor_id=user.id, actor_role=user.role_name, resource_type="document", resource_id=d.id)
    return doc_to_dict(d)


class SearchBody(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    top_k: int | None = Field(None, ge=1, le=8)


@router.post("/search", summary="Hybrid semantic + keyword search")
async def search(body: SearchBody, user: CurrentUser, db: DB) -> dict:
    hits, stats = await retriever.search(db, body.query, k=body.top_k, published_only=not is_staff(user))
    agent_log(agent_name="faq", step="kb_search_api", tool_name="search_knowledge_base", user_id=user.id,
              output_summary={"hits": len(hits), "top_score": stats.get("top_score")})
    return {"query": body.query, "results": [dict(h.citation(), content=h.content) for h in hits], "stats": stats}


class ReindexBody(BaseModel):
    document_id: int | None = Field(None, description="Reindex a single document; omit for all")


@router.post("/reindex", status_code=202, summary="Re-extract, re-chunk and re-embed documents (admin)")
async def reindex(body: ReindexBody, background: BackgroundTasks, user: AdminUser, db: DB) -> dict:
    if body.document_id is not None:
        if db.get(KnowledgeDocument, body.document_id) is None:
            raise NotFoundError("Document not found.")
        ids = [body.document_id]
    else:
        ids = list(db.scalars(select(KnowledgeDocument.id)))

    async def run_all(doc_ids: list[int]) -> None:
        for i in doc_ids:  # sequential: keeps embedding load on the M1 reasonable
            await ingest.ingest_document(i)
            await asyncio.sleep(0)

    for i in ids:
        doc = db.get(KnowledgeDocument, i)
        doc.status = "pending"
    db.commit()
    background.add_task(run_all, ids)
    audit(db, "knowledge.reindex", actor_id=user.id, actor_role=user.role_name, details={"documents": ids})
    return {"queued": ids}


@router.delete("/documents/{document_id}", status_code=204, summary="Delete a document and its vectors (admin)")
def delete(document_id: int, user: AdminUser, db: DB, confirm: bool = Query(False)):
    d = db.get(KnowledgeDocument, document_id)
    if d is None:
        raise NotFoundError("Document not found.")
    if not confirm:
        raise AppError("Add ?confirm=true to permanently delete this document.", code="confirmation_required")
    title = d.title
    ingest.delete_document(db, d)
    audit(db, "knowledge.delete", actor_id=user.id, actor_role=user.role_name, resource_type="document",
          resource_id=document_id, details={"title": title})


@router.get("/stats", summary="Index statistics (staff)")
def stats(user: CurrentUser, db: DB) -> dict:
    if not is_staff(user):
        raise NotFoundError("Not found.")
    by_status = dict(db.execute(select(KnowledgeDocument.status, func.count()).group_by(KnowledgeDocument.status)).all())
    return {"documents": sum(by_status.values()), "by_status": by_status,
            "chunks": db.scalar(select(func.count(DocumentChunk.id))) or 0,
            "embedded_chunks": db.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.embedded.is_(True))) or 0,
            "vectors": vector_store.count()}


# --- Write and edit articles directly in the app ------------------------------------------------------
class ArticleCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    content: str = Field(min_length=20, max_length=200_000, description="Markdown")
    category: str = Field("general", max_length=60)
    is_published: bool = True


class ContentUpdate(BaseModel):
    content: str = Field(min_length=20, max_length=200_000)
    title: str | None = Field(None, min_length=3, max_length=200)


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60] or "article"


@router.post("/articles", status_code=202, summary="Write a new Markdown article and index it (admin)")
async def create_article(body: ArticleCreate, background: BackgroundTasks, user: AdminUser, db: DB) -> dict:
    content = body.content.strip()
    if not content.lstrip().startswith("#"):
        content = f"# {body.title.strip()}\n\n{content}"
    doc = ingest.store_upload(db, filename=f"{_slug(body.title)}.md", data=content.encode("utf-8"), uploaded_by=user.id,
                              title=body.title.strip(), category=body.category or "general", is_published=body.is_published)
    background.add_task(ingest.ingest_document, doc.id)
    audit(db, "knowledge.article_create", actor_id=user.id, actor_role=user.role_name, resource_type="document",
          resource_id=doc.id, details={"title": doc.title})
    return doc_to_dict(doc)


@router.put("/documents/{document_id}/content", status_code=202, summary="Edit a Markdown/TXT document's text and reindex (admin)")
async def update_content(document_id: int, body: ContentUpdate, background: BackgroundTasks, user: AdminUser, db: DB) -> dict:
    d = db.get(KnowledgeDocument, document_id)
    if d is None:
        raise NotFoundError("Document not found.")
    if d.file_type not in ("md", "txt"):
        raise AppError("Only Markdown and text documents can be edited in the browser. Re-upload other formats.",
                       code="not_editable")
    data = body.content.strip().encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    dup = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.sha256 == digest, KnowledgeDocument.id != d.id))
    if dup:
        raise AppError(f"Another document ('{dup.title}') already has exactly this content.", status_code=409,
                       code="duplicate_document")
    (get_settings().upload_path / d.stored_name).write_bytes(data)
    d.sha256, d.size_bytes, d.status, d.error = digest, len(data), "pending", None
    if body.title:
        d.title = body.title.strip()
    db.commit()
    background.add_task(ingest.ingest_document, d.id)
    audit(db, "knowledge.content_update", actor_id=user.id, actor_role=user.role_name, resource_type="document",
          resource_id=d.id, details={"bytes": len(data)})
    return doc_to_dict(d)


@router.get("/documents/{document_id}/raw", summary="Original text of a Markdown/TXT document, for editing (admin)")
def raw_content(document_id: int, user: AdminUser, db: DB) -> dict:
    d = db.get(KnowledgeDocument, document_id)
    if d is None:
        raise NotFoundError("Document not found.")
    if d.file_type not in ("md", "txt"):
        raise AppError("Only Markdown and text documents can be edited in the browser.", code="not_editable")
    path = get_settings().upload_path / d.stored_name
    return {"id": d.id, "title": d.title, "file_type": d.file_type, "content": path.read_text(encoding="utf-8", errors="replace")}
