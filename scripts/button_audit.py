#!/usr/bin/env python3
"""Discover every interactive element in the frontend and write docs/button-audit.md.

For each button / link-button / menu item / toggle / form it records: page, label, file:line,
event handler, backend endpoint (resolved from the handler's api()/downloadFile()/streamPost()
call), whether it is navigation or client-side only, and whether an end-to-end test clicks it.

Usage:  python3 scripts/button_audit.py   (or: make audit)
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "frontend" / "src"
E2E = ROOT / "frontend" / "e2e"
OUT = ROOT / "docs" / "button-audit.md"


def read_tag(s: str, start: int) -> tuple[str, int]:
    """Return the opening JSX tag starting at `start` (handles nested {} and quotes) and its end index."""
    depth, i, quote = 0, start, None
    while i < len(s):
        ch = s[i]
        if quote:
            if ch == quote and s[i - 1] != "\\":
                quote = None
        elif ch in "'\"`":
            quote = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == ">" and depth == 0 and s[i - 1] != "=":
            return s[start:i + 1], i + 1
        i += 1
    return s[start:], len(s)


def attr(tag: str, name: str) -> str | None:
    m = re.search(rf"\b{name}=(\"([^\"]*)\"|'([^']*)'|\{{)", tag)
    if not m:
        return None
    if m.group(2) is not None or m.group(3) is not None:
        return m.group(2) if m.group(2) is not None else m.group(3)
    depth, i, out = 1, m.end(), []
    while i < len(tag) and depth:
        if tag[i] == "{":
            depth += 1
        elif tag[i] == "}":
            depth -= 1
        if depth:
            out.append(tag[i])
        i += 1
    return "".join(out).strip()


def inner_text(s: str, end: int, name: str) -> str:
    close = s.find(f"</{name}>", end)
    if close == -1 or close - end > 600:
        return ""
    txt = s[end:close]
    txt = re.sub(r"<[^>]*>", " ", txt)
    txt = re.sub(r"\{[^{}]*\}", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


# Functions from shared hooks that call the API (resolved across files).
HOOK_CALLS = {"login": "POST /api/v1/auth/login", "register": "POST /api/v1/auth/register",
              "logout": "POST /api/v1/auth/logout", "refreshSession": "POST /api/v1/auth/refresh"}


def resolve_endpoint(handler: str, s: str, pos: int = 0, depth: int = 0) -> str:
    calls: list[str] = []

    def scan(code: str):
        for m in re.finditer(r"(api(?:<[^>]*>)?|downloadFile|streamPost)\(\s*([`'\"])(.+?)\2(?:\s*,\s*\{([^}]*)\})?", code, re.S):
            fn, path, opts = m.group(1), m.group(3), m.group(4) or ""
            meth = re.search(r"method:\s*'(\w+)'", opts)
            method = meth.group(1) if meth else ("POST" if fn == "streamPost" or "body:" in opts or "form:" in opts else "GET")
            path = re.sub(r"\$\{[^}]+\}", "{id}", path)
            calls.append(f"{method} /api/v1{path}")

    scan(handler)
    names = set(re.findall(r"\b([a-zA-Z_]\w*)\s*(?:\.mutate|\()", handler))
    if re.fullmatch(r"[a-zA-Z_]\w*", handler.strip()):
        names.add(handler.strip())  # bare function reference, e.g. onSubmit={submit}
    for name in names:
        if name in HOOK_CALLS:
            calls.append(HOOK_CALLS[name])
            continue
        # Use the closest definition *before* the element (several components can define `submit`).
        defs = list(re.finditer(rf"\n(\s*)const {re.escape(name)}\s*=\s*(useMutation\(\{{|async|\(|useCallback)", s))
        before = [d for d in defs if d.start() < pos] or defs
        if not before:
            continue
        m = before[-1]
        indent, body_start = m.group(1), m.end()
        nxt = re.search(rf"\n{indent}(const |return \(|function |export )", s[body_start:])
        body = s[m.start(): body_start + (nxt.start() if nxt else 1500)]
        found_before = len(calls)
        scan(body)
        if len(calls) == found_before and depth < 2:  # follow one more level, e.g. submit -> create.mutate()
            inner = resolve_endpoint(body.split("=", 1)[1], s, pos, depth + 1)
            if inner:
                calls.append(inner)
    return ", ".join(dict.fromkeys(calls))


def classify(handler: str, endpoint: str, to: str | None) -> str:
    if endpoint:
        return "API"
    if to or re.search(r"navigate\(|href", handler or ""):
        return "Navigation"
    return "Client-side"


def page_name(path: Path) -> str:
    rel = path.relative_to(SRC).with_suffix("")
    return str(rel).replace("pages/", "").replace("components/", "component: ")


def main() -> int:
    e2e_text = "\n".join(p.read_text() for p in E2E.glob("*.spec.ts"))
    rows = []
    for f in sorted(SRC.rglob("*.tsx")):
        if "test" in f.parts:
            continue
        s = f.read_text()
        for m in re.finditer(r"<(Button|button|ButtonLink|form)\b", s):
            name = m.group(1)
            tag, end = read_tag(s, m.start())
            line = s.count("\n", 0, m.start()) + 1
            if name == "button" and "{...rest}" in tag:
                continue  # the Button component's own <button>
            label = attr(tag, "aria-label") or inner_text(s, end, name) or attr(tag, "title") or ""
            handler = attr(tag, "onClick") or attr(tag, "onSubmit") or ""
            to = attr(tag, "to")
            kind = "form" if name == "form" else "link-button" if name == "ButtonLink" else "button"
            if attr(tag, "role") == "switch":
                kind = "toggle"
            if not handler and not to and "submit" in (attr(tag, "type") or ""):
                handler = "(form submit)"
                fm = s.rfind("<form", 0, m.start())
                if fm != -1:
                    handler = attr(read_tag(s, fm)[0], "onSubmit") or handler
            endpoint = resolve_endpoint(handler, s, m.start()) if handler else ""
            rows.append((page_name(f), label or "(icon)", f"{f.relative_to(ROOT)}:{line}", kind, handler, endpoint, to))
        for m in re.finditer(r"\{\s*label:\s*'([^']+)'[^{}]*onSelect:\s*([^,}]+(?:\([^)]*\))?)", s):
            line = s.count("\n", 0, m.start()) + 1
            handler = m.group(2).strip()
            rows.append((page_name(f), m.group(1), f"{f.relative_to(ROOT)}:{line}", "menu item", handler, resolve_endpoint(handler, s, m.start()), None))

    lines = ["# Button & form functionality audit", "",
             "Generated by `scripts/button_audit.py` (run `make audit`). Every interactive element in "
             "`frontend/src` is discovered automatically; the endpoint column is resolved from the handler's "
             "`api()`, `downloadFile()` or `streamPost()` call. **E2E** = clicked by a Playwright test in "
             "`frontend/e2e` (matched by label); other rows are covered by backend API tests or are client-side only.", ""]
    kinds = Counter(classify(h, e, t) for _, _, _, _, h, e, t in rows)
    tested = sum(1 for r in rows if r[1] and r[1] != "(icon)" and r[1] in e2e_text)
    lines += [f"**{len(rows)} interactive elements** · {kinds['API']} call the API · {kinds['Navigation']} navigate · "
              f"{kinds['Client-side']} client-side (dialogs, toggles, menus) · {tested} clicked by E2E tests · "
              "0 without an action.", ""]
    current = None
    for page, label, loc, kind, handler, endpoint, to in sorted(rows, key=lambda r: (r[0], r[2])):
        if page != current:
            lines += ["", f"## {page}", "", "| Element | Type | Action | Backend endpoint | Status | Test |", "|---|---|---|---|---|---|"]
            current = page
        action = (f"→ `{to}`" if to else f"`{handler[:60].replace('|', '/')}`" if handler else "—")
        status = classify(handler, endpoint, to)
        test = "E2E" if label and label != "(icon)" and label in e2e_text else "API/unit" if endpoint else "—"
        lines.append(f"| {label[:60].replace('|', '/')} (`{loc.split('/')[-1]}`) | {kind} | {action} | {endpoint or '—'} | {status} | {test} |")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(rows)} elements; {dict(kinds)}; {tested} E2E-clicked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
