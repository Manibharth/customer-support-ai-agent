#!/usr/bin/env python3
"""Seed demo data. Usage: backend/.venv/bin/python scripts/seed.py [--skip-knowledge]"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.seed import main  # noqa: E402

if __name__ == "__main__":
    asyncio.run(main(skip_knowledge="--skip-knowledge" in sys.argv))
