"""Text extraction for PDF, TXT, Markdown, CSV and DOCX. Returns (page_number|None, text) pairs."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

SUPPORTED_TYPES = {"pdf", "txt", "md", "markdown", "csv", "docx"}

# Magic-byte checks so a renamed executable cannot slip through as ".pdf".
_MAGIC = {"pdf": b"%PDF", "docx": b"PK\x03\x04"}


class ExtractionError(ValueError):
    pass


def validate_content(data: bytes, file_type: str) -> None:
    if file_type in _MAGIC and not data.startswith(_MAGIC[file_type]):
        raise ExtractionError(f"File content does not look like a valid .{file_type} file")
    if file_type in {"txt", "md", "markdown", "csv"}:
        if b"\x00" in data[:4096]:
            raise ExtractionError("Text file contains binary data")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            try:
                data.decode("latin-1")
            except UnicodeDecodeError as exc:  # pragma: no cover
                raise ExtractionError("Text file is not valid UTF-8/Latin-1") from exc


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # de-hyphenate PDF line breaks
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_text(path: Path, file_type: str) -> list[tuple[int | None, str]]:
    file_type = file_type.lower()
    data = path.read_bytes()
    if file_type == "pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(data))
            pages = [(i + 1, clean_text(p.extract_text() or "")) for i, p in enumerate(reader.pages)]
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError(f"Could not read PDF: {exc}") from exc
        return [(n, t) for n, t in pages if t]
    if file_type == "docx":
        import docx

        try:
            d = docx.Document(io.BytesIO(data))
        except Exception as exc:  # noqa: BLE001
            raise ExtractionError(f"Could not read DOCX: {exc}") from exc
        parts = []
        for para in d.paragraphs:
            if not para.text.strip():
                continue
            style = (para.style.name or "").lower() if para.style is not None else ""
            parts.append(("## " + para.text) if style.startswith("heading") else para.text)
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return [(None, clean_text("\n\n".join(parts)))]
    if file_type == "csv":
        text = _decode(data)
        reader = csv.reader(io.StringIO(text))
        rows = list(reader)
        if not rows:
            return []
        header, lines = rows[0], []
        for row in rows[1:]:
            pairs = [f"{h.strip()}: {v.strip()}" for h, v in zip(header, row, strict=False) if v.strip()]
            if pairs:
                lines.append("; ".join(pairs))
        return [(None, clean_text("\n".join(lines)))]
    if file_type in {"txt", "md", "markdown"}:
        return [(None, clean_text(_decode(data)))]
    raise ExtractionError(f"Unsupported file type: {file_type}")
