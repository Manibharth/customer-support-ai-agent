#!/usr/bin/env python3
"""Generate the website colour themes from the "Premium Website Colour Combos" guide.

Each of the 10 combos becomes a light + dark theme expressed as CSS custom properties
that drive Tailwind's `indigo` (accent), `slate` (neutrals/text) and `navy` (dark
surfaces) scales, so every component re-themes without class changes.

Rules applied from the guide:
  * 60/30/10: background = slate-50 (light) / navy-950 (dark), text = slate-900,
    accent = indigo-600 used only for clickable things, support colour = slate-200 / navy-800.
  * Softer darks and off-whites instead of pure black on pure white.
  * One button colour with the guide's button-text colour (white or #111111).
  * WCAG AA: every text/background pair the UI uses is checked (>= 4.5:1). Where a guide
    colour is too light/dark for small text (e.g. gold links), only the *text* variant is
    nudged; the button colour itself stays exactly as in the guide.

Usage:  python3 scripts/generate_palettes.py      (writes frontend/src/styles/palettes.css + palettes.ts)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_CSS = ROOT / "frontend" / "src" / "styles" / "palettes.css"
OUT_TS = ROOT / "frontend" / "src" / "styles" / "palettes.ts"
DEFAULT = "dark-tech-violet"

# fmt: off
PALETTES = [
    # id, name, combo, feel, guide swatches (by share), light inputs, dark inputs, accent (button), button text
    dict(id="midnight-gold", name="Midnight Gold", combo="01", feel="Luxurious",
         swatches=["#0B0B0F", "#F5F1E8", "#C9A24A", "#2A2A33"],
         light=dict(bg="#F5F1E8", text="#1C1C22"), dark=dict(bg="#0B0B0F", surface="#1C1C24", text="#F5F1E8"),
         accent="#C9A24A", on="#111111"),
    dict(id="ivory-espresso", name="Ivory & Espresso", combo="02", feel="Warm",
         swatches=["#FAF7F2", "#3B2A20", "#9C7650", "#E9E1D6"],
         light=dict(bg="#FAF7F2", text="#3B2A20", support="#E9E1D6"), dark=None,
         accent="#9C7650", on="#111111"),
    dict(id="monochrome-noir", name="Monochrome Noir", combo="03", feel="Minimal",
         swatches=["#FFFFFF", "#111111", "#6B6B6B", "#E5E5E5"],
         light=dict(bg="#FAFAFA", text="#111111", support="#E5E5E5", muted="#6B6B6B"),
         dark=dict(bg="#0A0A0A", surface="#161616", text="#F2F2F2"),
         accent="#111111", on="#FFFFFF", tint="#6B6B6B", dark_accent="#EDEDED", dark_on="#111111"),
    dict(id="navy-champagne", name="Navy & Champagne", combo="04", feel="Trustworthy",
         swatches=["#F7F5F0", "#0E1A2B", "#B8955E", "#5B6B82"],
         light=dict(bg="#F7F5F0", text="#0E1A2B", muted="#5B6B82"), dark=None,
         accent="#B8955E", on="#111111"),
    dict(id="emerald-brass", name="Emerald & Brass", combo="05", feel="Heritage",
         swatches=["#0F3D2E", "#F3EEE3", "#C9A46A", "#1C5A45"],
         light=dict(bg="#F3EEE3", text="#0F3D2E"), dark=dict(bg="#0C3125", surface="#0F3D2E", text="#F3EEE3"),
         accent="#C9A46A", on="#111111"),
    dict(id="sage-sand", name="Sage & Sand", combo="06", feel="Calm",
         swatches=["#F4F1EA", "#2F3A2F", "#5E7A5B", "#D9CBB3"],
         light=dict(bg="#F4F1EA", text="#2F3A2F", support="#E3DACB"), dark=None,
         accent="#5E7A5B", on="#FFFFFF"),
    dict(id="blush-charcoal", name="Blush & Charcoal", combo="07", feel="Soft",
         swatches=["#FBF5F2", "#2B2B2E", "#D8A7A0", "#EADBD5"],
         light=dict(bg="#FBF5F2", text="#2B2B2E", support="#EADBD5"), dark=None,
         accent="#2B2B2E", on="#FFFFFF", tint="#D8A7A0", dark_accent="#D8A7A0", dark_on="#111111"),
    dict(id="dark-tech-violet", name="Dark Tech & Violet", combo="08", feel="Futuristic",
         swatches=["#0A0A12", "#E6E6F0", "#7457FF", "#1A1A2E"],
         light=dict(bg="#F5F5F9", text="#1A1A2E", support="#E6E6F0"), dark=dict(bg="#0A0A12", surface="#1A1A2E", text="#E6E6F0"),
         accent="#7457FF", on="#FFFFFF"),
    dict(id="burgundy-cream", name="Burgundy & Cream", combo="09", feel="Bold",
         swatches=["#F6F0E6", "#5A1E2B", "#A8823F", "#2B1B1E"],
         light=dict(bg="#F6F0E6", text="#5A1E2B"), dark=dict(bg="#1B1013", surface="#2B1B1E", text="#F6F0E6"),
         accent="#A8823F", on="#111111"),
    dict(id="slate-terracotta", name="Slate & Terracotta", combo="10", feel="Modern",
         swatches=["#F2EFEA", "#2E3440", "#B9572F", "#A9A39A"],
         light=dict(bg="#F2EFEA", text="#2E3440", support="#DCD7CF"), dark=None,
         accent="#B9572F", on="#FFFFFF"),
]
# fmt: on

WHITE, BLACK = "#FFFFFF", "#000000"


# --- colour math (sRGB <-> OKLab, WCAG contrast) -----------------------------------------------------
def _hex(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _to_hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c))):02X}" for c in rgb)


def _lin(c: float) -> float:
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _delin(c: float) -> float:
    v = 12.92 * c if c <= 0.0031308 else 1.055 * (max(c, 0) ** (1 / 2.4)) - 0.055
    return max(0.0, min(1.0, v)) * 255


def _oklab(h: str):
    r, g, b = (_lin(c) for c in _hex(h))
    l_ = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m_ = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
            1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
            0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_)


def _from_oklab(L, a, b) -> str:
    l_, m_, s_ = L + 0.3963377774 * a + 0.2158037573 * b, L - 0.1055613458 * a - 0.0638541728 * b, L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    r = 4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    bb = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    return _to_hex((_delin(r), _delin(g), _delin(bb)))


def mix(c1: str, c2: str, t: float) -> str:
    """t = share of c2 (0 => c1, 1 => c2), interpolated in OKLab."""
    a, b = _oklab(c1), _oklab(c2)
    return _from_oklab(*(x + (y - x) * t for x, y in zip(a, b, strict=True)))


def lum(h: str) -> float:
    r, g, b = (_lin(c) for c in _hex(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = sorted((lum(a), lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def ensure(color: str, against: list[str], target: float, toward: str) -> str:
    """Nudge `color` toward `toward` until it reaches `target` contrast against every background."""
    for _ in range(60):
        if min(contrast(color, bg) for bg in against) >= target:
            return color
        color = mix(color, toward, 0.05)
    return color


# --- theme derivation --------------------------------------------------------------------------------
def build(p: dict) -> tuple[dict, dict, list[str]]:
    lt = dict(p["light"])
    bg, text = lt["bg"], lt["text"]
    support = lt.get("support") or mix(bg, text, 0.10)
    accent, on = p["accent"], p["on"]
    tint = p.get("tint") or accent

    # Dark surfaces (navy scale): guide colours when given, otherwise derived from the text colour.
    if p.get("dark"):
        d_bg, d_surface, d_text = p["dark"]["bg"], p["dark"]["surface"], p["dark"]["text"]
    elif lum(text) < 0.025:
        d_surface, d_bg, d_text = text, mix(text, BLACK, 0.4), bg
    else:
        d_surface, d_bg, d_text = mix(text, BLACK, 0.42), mix(text, BLACK, 0.66), bg

    slate = {
        50: bg,
        100: mix(bg, support, 0.5),
        200: support,
        900: text,
        950: mix(text, BLACK, 0.3),
    }
    muted = lt.get("muted") or mix(text, bg, 0.42)
    slate[500] = ensure(muted, [WHITE, bg], 5.5, BLACK)
    slate[400] = ensure(mix(slate[500], bg, 0.25), [WHITE, bg], 4.5, BLACK)
    slate[300] = mix(support, slate[400], 0.45)
    slate[600] = mix(slate[500], text, 0.4)
    slate[700] = mix(slate[500], text, 0.7)
    slate[800] = mix(slate[500], text, 0.88)

    navy = {950: d_bg, 900: d_surface}
    for step, t in ((800, 0.09), (700, 0.17), (600, 0.27), (500, 0.38)):
        navy[step] = mix(d_surface, d_text, t)
    navy[400] = ensure(mix(d_surface, d_text, 0.5), [d_surface], 4.6, d_text)
    navy[300] = ensure(mix(d_surface, d_text, 0.66), [d_surface], 5.5, d_text)
    navy[200] = ensure(mix(d_surface, d_text, 0.8), [d_surface], 7.0, d_text)
    navy[100] = mix(d_surface, d_text, 0.9)
    navy[50] = mix(d_surface, d_text, 0.96)

    def hover(a: str, on_c: str) -> str:
        light_text = lum(on_c) > 0.5
        h = mix(a, BLACK if light_text else WHITE, 0.12)
        return ensure(h, [h], 0, BLACK) if contrast(h, on_c) >= 4.5 else a

    indigo = {
        50: mix(mix(tint, WHITE, 0.92), bg, 0.3),
        100: mix(tint, WHITE, 0.84),
        200: mix(tint, WHITE, 0.68),
        600: accent,
        500: hover(accent, on),
    }
    # Link/text variant on light surfaces (white cards + page background + accent tints).
    indigo[700] = ensure(accent if tint == accent else mix(accent, tint, 0.0), [WHITE, bg, indigo[50]], 4.6, BLACK)
    indigo[800] = mix(indigo[700], BLACK, 0.2)
    indigo[900] = mix(indigo[700], BLACK, 0.38)
    indigo[950] = mix(indigo[700], BLACK, 0.55)
    # Light accent for dark surfaces (dark-mode links/badges): must read on navy-900/950/800.
    dark_accent = p.get("dark_accent") or accent
    indigo[300] = ensure(mix(dark_accent if p.get("dark_accent") else tint, WHITE, 0.25), [d_surface, d_bg, navy[800]], 4.6, WHITE)
    indigo[400] = mix(indigo[300], indigo[600], 0.5)

    light = {**{f"slate-{k}": v for k, v in slate.items()}, **{f"navy-{k}": v for k, v in navy.items()},
             **{f"indigo-{k}": v for k, v in indigo.items()}, "on-accent": on}

    # Dark-mode overrides: readable mid-tone neutrals on dark surfaces; dark buttons/links.
    dark = {}
    for step, t, target in ((400, 0.48, 4.6), (500, 0.42, 4.6), (600, 0.3, 5.5), (700, 0.18, 7.0)):
        dark[f"slate-{step}"] = ensure(mix(d_text, d_surface, t), [d_surface, navy[800]], target, d_text)
    d_on = p.get("dark_on") or on
    dark["indigo-600"] = dark_accent
    dark["indigo-500"] = hover(dark_accent, d_on)
    dark["indigo-700"] = indigo[300]
    dark["on-accent"] = d_on

    # --- verification report ---
    checks = [
        ("light text on page", text, bg, 7.0), ("light secondary on white", slate[500], WHITE, 4.5),
        ("light secondary on page", slate[500], bg, 4.5), ("light subtle text on white", slate[400], WHITE, 4.5),
        ("light link on white", indigo[700], WHITE, 4.5), ("light link on page", indigo[700], bg, 4.5),
        ("badge text on tint", indigo[700], indigo[50], 4.5), ("button text", on, accent, 4.5),
        ("button hover text", on, indigo[500], 4.5),
        ("sidebar text", navy[200], d_surface, 4.5), ("sidebar labels", navy[400], d_surface, 4.5),
        ("dark text on page", d_text, d_bg, 7.0), ("dark text on card", d_text, d_surface, 7.0),
        ("dark secondary on card", dark["slate-400"], d_surface, 4.5), ("dark link on card", indigo[300], d_surface, 4.5),
        ("dark link on page", indigo[300], d_bg, 4.5), ("dark button text", d_on, dark_accent, 4.5),
        ("dark button hover text", d_on, dark["indigo-500"], 4.5),
    ]
    failures = [f"{name}: {fg} on {bg_} = {contrast(fg, bg_):.2f} < {req}" for name, fg, bg_, req in checks
                if contrast(fg, bg_) < req]
    return light, dark, failures


def css_block(selector: str, values: dict) -> str:
    body = "\n".join(f"  --brand-{k}: {v};" for k, v in values.items())
    return f"{selector} {{\n{body}\n}}\n"


def main() -> int:
    css = ["/* GENERATED by scripts/generate_palettes.py from the 'Premium Website Colour Combos' guide. Do not edit by hand. */\n"]
    meta = []
    all_failures = []
    for p in PALETTES:
        light, dark, failures = build(p)
        all_failures += [f"[{p['id']}] {f}" for f in failures]
        light_sel = f':root[data-brand="{p["id"]}"]'
        dark_sel = f':root[data-brand="{p["id"]}"].dark'
        if p["id"] == DEFAULT:
            light_sel = f":root, {light_sel}"
            dark_sel = f":root.dark, {dark_sel}"
        css.append(f"/* {p['combo']} · {p['name']} ({p['feel']}) */\n")
        css.append(css_block(light_sel, light))
        css.append(css_block(dark_sel, dark))
        meta.append({"id": p["id"], "name": p["name"], "combo": p["combo"], "feel": p["feel"], "swatches": p["swatches"]})
    OUT_CSS.parent.mkdir(parents=True, exist_ok=True)
    OUT_CSS.write_text("\n".join(css))
    OUT_TS.write_text(
        "// GENERATED by scripts/generate_palettes.py. Do not edit by hand.\n"
        "export interface BrandPalette { id: string; name: string; combo: string; feel: string; swatches: string[] }\n"
        f"export const DEFAULT_PALETTE = '{DEFAULT}'\n"
        f"export const PALETTES: BrandPalette[] = {json.dumps(meta, indent=2)}\n"
    )
    print(f"Wrote {len(PALETTES)} palettes -> {OUT_CSS.relative_to(ROOT)}, {OUT_TS.relative_to(ROOT)}")
    if all_failures:
        print("CONTRAST FAILURES:\n  " + "\n  ".join(all_failures))
        return 1
    print("All text/button pairs meet WCAG AA (>= 4.5:1) in light and dark mode.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
