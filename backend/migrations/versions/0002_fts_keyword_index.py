"""SQLite FTS5 keyword index over document chunks (hybrid RAG keyword leg).

Revision ID: 0002_fts
Revises: c693a89d2cf7
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0002_fts"
down_revision: str | None = "c693a89d2cf7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        return  # PostgreSQL deployments would use a tsvector index instead.
    op.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS document_chunks_fts USING fts5("
        "content, content='document_chunks', content_rowid='id', tokenize='porter unicode61')"
    )
    op.execute(
        "CREATE TRIGGER IF NOT EXISTS document_chunks_ai AFTER INSERT ON document_chunks BEGIN "
        "INSERT INTO document_chunks_fts(rowid, content) VALUES (new.id, new.content); END"
    )
    op.execute(
        "CREATE TRIGGER IF NOT EXISTS document_chunks_ad AFTER DELETE ON document_chunks BEGIN "
        "INSERT INTO document_chunks_fts(document_chunks_fts, rowid, content) VALUES ('delete', old.id, old.content); END"
    )
    op.execute(
        "CREATE TRIGGER IF NOT EXISTS document_chunks_au AFTER UPDATE ON document_chunks BEGIN "
        "INSERT INTO document_chunks_fts(document_chunks_fts, rowid, content) VALUES ('delete', old.id, old.content); "
        "INSERT INTO document_chunks_fts(rowid, content) VALUES (new.id, new.content); END"
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "sqlite":
        return
    for trig in ("document_chunks_ai", "document_chunks_ad", "document_chunks_au"):
        op.execute(f"DROP TRIGGER IF EXISTS {trig}")
    op.execute("DROP TABLE IF EXISTS document_chunks_fts")
