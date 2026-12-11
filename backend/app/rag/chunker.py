"""Structure-aware chunking (~700 tokens, ~100 token overlap by default).

Token counts are estimated at ~4 characters per token, which is close enough for
both qwen2.5 and nomic-embed-text and avoids shipping a tokenizer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

CHARS_PER_TOKEN = 4


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


@dataclass
class Chunk:
    index: int
    page: int | None
    section: str | None
    content: str
    token_count: int


_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")


def _split_long(paragraph: str, max_chars: int) -> list[str]:
    if len(paragraph) <= max_chars:
        return [paragraph]
    sentences = re.split(r"(?<=[.!?])\s+", paragraph)
    out, buf = [], ""
    for s in sentences:
        while len(s) > max_chars:  # pathological long sentence
            out.append(s[:max_chars])
            s = s[max_chars:]
        if len(buf) + len(s) + 1 > max_chars and buf:
            out.append(buf)
            buf = s
        else:
            buf = f"{buf} {s}".strip()
    if buf:
        out.append(buf)
    return out


def _tail(text: str, overlap_chars: int) -> str:
    if overlap_chars <= 0 or not text:
        return ""
    tail = text[-overlap_chars:]
    cut = re.search(r"(?<=[.!?\n])\s+", tail)
    return tail[cut.end():] if cut and cut.end() < len(tail) - 20 else tail


def chunk_pages(pages: list[tuple[int | None, str]], chunk_tokens: int = 700, overlap_tokens: int = 100) -> list[Chunk]:
    max_chars = chunk_tokens * CHARS_PER_TOKEN
    overlap_chars = min(overlap_tokens * CHARS_PER_TOKEN, max_chars // 2)
    chunks: list[Chunk] = []
    section: str | None = None

    for page, text in pages:
        buf, buf_section = "", section
        for para in re.split(r"\n\s*\n", text):
            para = para.strip()
            if not para:
                continue
            first_line = para.splitlines()[0]
            h = _HEADING.match(first_line)
            if h:
                section = h.group(1).strip()[:200]
            for piece in _split_long(para, max_chars):
                if buf and len(buf) + len(piece) + 2 > max_chars:
                    chunks.append(Chunk(len(chunks), page, buf_section, buf.strip(), estimate_tokens(buf)))
                    overlap = _tail(buf, overlap_chars)
                    buf = f"{overlap}\n\n{piece}".strip() if overlap else piece
                    buf_section = section
                else:
                    if not buf:
                        buf_section = section
                    buf = f"{buf}\n\n{piece}".strip()
        if buf.strip():
            chunks.append(Chunk(len(chunks), page, buf_section, buf.strip(), estimate_tokens(buf)))
    return chunks
