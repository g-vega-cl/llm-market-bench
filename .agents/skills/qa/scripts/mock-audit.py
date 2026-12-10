#!/usr/bin/env python3
"""Count a designer mock's violations against .agents/rules/design-spec.md.

Usage:
    python3 scripts/mock-audit.py <mock.html> [--contrast FG:BG ...]

Prints the counts an audit must quote, the type scale and fonts the mock uses,
the hexes that are not voxel tokens, the table headers it assumes, the fixture's
row/type counts, and any requested contrast ratio against the AAA threshold.
No dependencies; safe to re-run on any prototype the user sends.
"""

import re
import sys

TOKENS = {
    "canvas": "#141c18",
    "surface": "#1d2822",
    "elevated": "#26362e",
    "trough": "#101713",
    "ink": "#f2ead3",
    "muted": "#9eb0a3",
    "accent": "#f0a830",
    "success": "#68d391",
    "danger": "#e56b55",
    "info": "#7ab89e",
}

CHECKS = [
    ("viewport breakpoints", r"\b(?:sm|md|lg|xl|2xl):"),
    ("rounded-none", r"rounded-none"),
    ("any rounded-*", r"rounded(?!-none)"),
    ("voxel- token classes", r"(?:bg|text|border)-voxel"),
    ("min-h-[px]", r"min-h-\[\d"),
    ("fixed px widths", r"\b(?:min-)?w-\[\d|\bw-(?:14|32|64)\b"),
    ("dvh / 100vh", r"\b(?:dvh|100vh)\b"),
    ("material-symbols", r"material-symbols"),
    ("inline style=", r'style="'),
    ("cdn <script src>", r'<script src="https?://'),
    ("font-medium / semibold", r"font-(?:medium|semibold)"),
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
    print(f"  {'type scale sizes':24} {sizes}  (spec allows 18/14/12 only)")

    fams = sorted(
        {
            m
            for m in re.findall(
                r"'(?:display|headline|title|body|label|mono)': \['\"([^\"]+)\"", body
            )
        }
    )
    print(f"  {'fonts':24} {fams}  (repo: Space Grotesk / system-ui / JetBrains Mono)")

    headers = [
        h.strip()
        for h in re.findall(r"<th[^>]*>(?:\s|<span[^>]*>)*([A-Za-z][^<]{0,30})<", body)
    ]
    print(f"  {'table headers':24} {headers}")
    print(f"  {'numeric columns':24} {len(headers)}  (spec allows 3 stats per row)")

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
        print("== contrast (AAA >= 7:1) ==")
        for pair in pairs:
            fg, _, bg = pair.partition(":")
            try:
                value = ratio(fg, bg)
            except (ValueError, IndexError):
                print(f"  {pair:28} unparseable")
                continue
            print(f"  {fg} on {bg}   {value:5.2f}  {'PASS' if value >= 7 else 'FAIL'}")

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
