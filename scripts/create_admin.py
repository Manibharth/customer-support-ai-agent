#!/usr/bin/env python3
"""Interactively create an administrator account (password is typed, never stored in files)."""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from pydantic import ValidationError  # noqa: E402

from app.database.init_db import upgrade_db  # noqa: E402
from app.database.session import SessionLocal  # noqa: E402
from app.schemas.auth import RegisterRequest  # noqa: E402
from app.services import auth_service  # noqa: E402


def main() -> int:
    upgrade_db()
    email = input("Admin e-mail: ").strip()
    name = input("Full name: ").strip()
    pw = getpass.getpass("Password (10+ chars, 3 character classes): ")
    if pw != getpass.getpass("Repeat password: "):
        print("Passwords do not match.")
        return 1
    try:
        RegisterRequest(email=email, password=pw, full_name=name)
    except ValidationError as exc:
        for e in exc.errors():
            print(f"- {e['loc'][-1]}: {e['msg']}")
        return 1
    db = SessionLocal()
    try:
        user = auth_service.create_user(db, email=email, password=pw, full_name=name, role="admin")
        db.commit()
        print(f"Administrator {user.email} created (id {user.id}).")
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"Could not create admin: {getattr(exc, 'message', exc)}")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
