"""Human-friendly unique reference numbers (ORD-, TCK-, RFD-, INV-, CUS-)."""
from __future__ import annotations

import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session


def unique_reference(db: Session, model, column: str, prefix: str, digits: int = 6) -> str:
    col = getattr(model, column)
    for _ in range(20):
        candidate = f"{prefix}-{secrets.randbelow(9 * 10 ** (digits - 1)) + 10 ** (digits - 1)}"
        if db.scalar(select(col).where(col == candidate)) is None:
            return candidate
    raise RuntimeError(f"could not allocate a unique {prefix} reference")
