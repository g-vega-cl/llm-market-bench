#!/usr/bin/env python3
"""Count a designer mock's violations against .agents/rules/design-spec.md.

Usage:
    python3 .agents/skills/qa/scripts/mock-audit.py <mock.html> [--contrast FG:BG ...]

Prints the counts an audit must quote, the type scale and fonts the mock uses,
the hexes that are not editorial warm-newsprint tokens, the table headers it
assumes, the fixture's row/type counts, and any requested contrast ratio
against WCAG AA (4.5:1) and AAA (7:1) thresholds.
No dependencies; safe to re-run on any prototype the user sends.
"""

import re
import sys

TOKENS = {
    "ground": "#fdfcf9",
    "parchment": "#faf6ee",
    "stone": "#f5f2eb",
    "surface": "#ffffff",
    "ink": "#1e1b2e",
    "muted": "#5c586e",
    "rule": "#e5e0d5",
    "pine": "#166534",
    "pine-tint": "#ecfdf5",
    "terracotta": "#b8371f",
    "terracotta-tint": "#fef2f2",
    "amber": "#92400e",
    "amber-tint": "#fffbeb",
    "info": "#2b5b84",
    "info-tint": "#eff6ff",
}

CHECKS = [
    ("viewport breakpoints", r"\b(?:sm|md|lg|xl|2xl):"),
    ("dark: variants", r"\bdark:"),
    ("gradients", r"\bbg-(?:gradient|linear|radial)(?:-|\b)|(?:linear|radial)-gradient\("),
    (
        "shadows / blur",
        r"\b(?:drop-shadow|backdrop-blur|shadow-(?:2xs|xs|sm|md|lg|xl|2xl|inner|none|\[))\b|\bshadow\b",
    ),
    ("retired voxel-* tokens", r"\bvoxel-[a-z-]+"),
    ("min-h-[px]", r"min-h-\[\d"),
    ("fixed px widths", r"\b(?:min-)?w-\[\d|\bw-(?:14|32|64)\b"),
    ("dvh / 100vh", r"\b(?:dvh|100vh)\b"),
    ("material-symbols", r"material-symbols"),
    ("inline style=", r'style="'),
    ("cdn <script src>", r'<script src="https?://'),
    ("banned font weights", r"\bfont-(?:light|extrabold|black)\b"),
    ("oversized text-5xl..7xl", r"\btext-(?:5xl|6xl|7xl)\b"),
    ("hover-state utilities", r"hover:"),
]


def lum(hex_):
    r, g, b = (int(hex_[i : i + 2], 16) / 255 for i in (1, 3, 5))

    def f(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)))
    return (lb + 0.05) / (la + 0.05)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2

    path = argv[0]
    pairs = []
    if "--contrast" in argv:
        pairs = [p for p in argv[argv.index("--contrast") + 1 :] if ":" in p]
    body = open(path, encoding="utf-8", errors="ignore").read()

    print(f"== {path} ({len(body):,} bytes) ==")
    for label, pat in CHECKS:
        print(f"  {label:24} {len(re.findall(pat, body)):>4}")

    sizes = sorted(
        {int(n) for n in re.findall(r"'[a-z-]+(?:-lg|-md|-sm)?': \['(\d+)px'", body)}
    )
    print(f"  {'type scale sizes':24} {sizes}  (spec 5-tier: 12/13/15/16/18/22/28/30-44)")

    fams = sorted(
        {
            m
            for m in re.findall(
                r"'(?:display|headline|title|body|label|mono)': \['\"([^\"]+)\"", body
            )
        }
    )
    print(f"  {'fonts':24} {fams}  (repo: Instrument Serif / Inter / JetBrains Mono)")

    headers = [
        h.strip()
        for h in re.findall(r"<th[^>]*>(?:\s|<span[^>]*>)*([A-Za-z][^<]{0,30})<", body)
    ]
    print(f"  {'table headers':24} {headers}")
    print(f"  {'numeric columns':24} {len(headers)}")

    ranks = re.findall(r"rank:\s*(\d+)", body)
    types = re.findall(r"type:\s*'([A-Za-z_]+)'", body)
    if ranks or types:
        counts = {t: types.count(t) for t in sorted(set(types))}
        print(f"  {'fixture rows / types':24} {len(ranks)} rows {counts}")

    non_tokens = {}
    for h in re.findall(r"#[0-9A-Fa-f]{6}", body):
        if h.lower() not in {v.lower() for v in TOKENS.values()}:
            non_tokens[h.lower()] = non_tokens.get(h.lower(), 0) + 1
    top = sorted(non_tokens.items(), key=lambda kv: -kv[1])[:12]
    print(f"  non-token hexes: {len(non_tokens)} distinct; most used {top}")

    if pairs:
        print("== contrast (AA >= 4.5:1, AAA >= 7:1) ==")
        for pair in pairs:
            fg, _, bg = pair.partition(":")
            try:
                value = ratio(fg, bg)
            except (ValueError, IndexError):
                print(f"  {pair:28} unparseable")
                continue
            verdict = "AAA" if value >= 7 else ("AA" if value >= 4.5 else "FAIL")
            print(f"  {fg} on {bg}   {value:5.2f}  {verdict}")

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
