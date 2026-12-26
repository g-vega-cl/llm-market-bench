# Auditing a designer's HTML mock against `design-spec.md`

Order matters: get the file onto this host, count the surface violations, render it, then attack the data. Do not start with taste.

## 0. Getting the file

A `file:///C:/Users/...` URL is the user's own machine. This host cannot read it — no `/mnt/c`, `~/Downloads` holds nothing — so ask for the file as an attachment in one line instead of guessing paths, and say that screenshots are not enough (you need markup and CSS). One mock per viewport usually means two files; the second is the collapsed-state reference, not a second layout (`.agents/rules/design-spec.md` §2 bans the breakpoint switches that would implement it).

## 1. Count the violations, do not describe them

```bash
D=mock.html
for p in 'sm:[a-z-]*' 'md:[a-z-]*' 'lg:[a-z-]*' \
         'rounded[-a-z]*' 'min-h-\[[0-9]*px\]' 'min-w-\[[0-9]*px\]' 'w-[0-9]+' 'style="'; do
  printf '%-30s %s\n' "$p" "$(grep -oE "$p" $D | wc -l)"
done
# distinct type scales actually used
grep -oE 'text-(display[-a-z]*|headline[-a-z]*|title[-a-z]*|body[-a-z]*|label[-a-z]*|mono[-a-z]*)' $D | sort -u
```

Map each count to the rule it breaks and quote the number in the audit ("39 `rounded-*` utilities", "9 type scales", "9 breakpoint utilities"); a list of adjectives reads as taste, a count reads as an audit.

| Count | Rule | Rebuild as |
| :-- | :-- | :-- |
| `shadow-*` / `drop-shadow` / `bg-gradient-*` / `backdrop-blur` | §5.2 flat paper depth | 1px `border-rule` hairlines on `surface` / `parchment` / `stone`, zero shadows or gradients |
| `sm:`/`md:`/`lg:`, `min-w-[…px]`, `min-h-[…px]`, `dvh` | §2 fluid layout, no pixel locks | `flex-wrap`, `repeat(auto-fit,minmax(min(100%,18rem),1fr))`, `items-stretch`, `min-h-svh` |
| 8–10 type scales | §4 5-tier editorial scale | `Instrument Serif` (display/headline), `Inter` (title/label/body), `JetBrains Mono` (`tabular-nums`) |
| Arbitrary dark/Material palette | §5.1 warm newsprint tokens | ground `#FDFCF9`, parchment `#FAF6EE`, stone `#F5F2EB`, surface `#FFFFFF`, ink `#1E1B2E`, muted `#5C586E`, rule `#E5E0D5`, pine `#166534`, terracotta `#B8371F`, amber `#92400E`, info `#2B5B84` |
| extra nav items, status pill | §6.1 topbar, §9.2 exception-only badges | `Benchify` wordmark + `Portfolios`, `Chat`, `Lab`, `Methodology` + `Login`/`Logout` |
| 4+ major sections | §6 layout budget | fold methodology into one compact line + a link |
| 4+ numeric columns per row | §9 data-driven tables | keep only decision-bearing columns; derived figures go to the detail page |
| bordered `Card` inside a `Card` | §6 no nested cards | `bg-stone border border-rule rounded` in-flow slots |
| `style="…"` on swatches | §1.2 inline style only for runtime percentages | token classes |
| hover-to-inspect copy | §8 no floating tooltips | in-flow readout bar, click + `Esc` to reset |

A designer's series palette (5 line colours) maps onto existing tokens rather than new ones: success / accent / info / danger / ink, with the benchmark drawn dashed so it is not confused with the accent series.

## 2. Render it

```python
new_tab("file://" + path); wait_for_load(); sleep(6)   # Tailwind CDN + webfonts
js("({h1: document.querySelector('h1')?.textContent, rows: document.querySelectorAll('tbody tr').length, paths: document.querySelectorAll('svg polyline').length})")
```

`capture_screenshot()` writes to the same path each call, so copy each capture into scratch under a distinct name before taking the next (scroll to the chart, capture, copy; scroll to the table, capture, copy). Set `Emulation.setDeviceMetricsOverride` to desktop width first; capture the collapsed state at 360px separately when the mobile file differs.

## 3. Attack the data

- **Window consistency.** The mock's default state names one window while its numbers come from another. Probe the live RPC at both windows and compare field by field; quote the pair ("+4.33% / $10,433.245 / 72.0% win at 90D — the mock prints 73.7%, which is the 30D value").
- **Manufactured dimensions.** Any client-side map that derives one dimension from another — `windowMultiplier = {7D:0.28, 30D:0.62, ALL:1.35}` scaling a single 90-day series — is not implementable. Windows come from the RPC; curves come from the history table.
- **Population.** Count what the mock lists against live: entity counts per cohort, and per-row whether a curve even exists (a ranked row with only a recipe id has no performance history, so "check any row to plot" is false for it).
- **Internal count contradictions.** One file routinely carries three different populations at once — the cohort tabs say 41, the fixture holds 12 rows, the pagination copy says "1–10 of 16". Quote the live counts from the RPC and treat every number inside the mock as unverified until it matches one of them.
- **Sort-invariant fixtures.** `rank: 1..12` in the dataset is a constant, so clicking a sort header reorders the rows while the badges keep their original numbers. Check it in the render: sort by a second metric and confirm the `#` column follows the order. If it does not, the server must own rank per sort (`ROW_NUMBER()` in the page RPC) and the mock's `rank` field proves nothing.
- **Published method.** A methodology block is a factual claim about the scoring RPC. Read the formula and compare weights/transforms; a mock that publishes weights the database does not use would put a false claim on the page that exists to prove claims.
- **A re-implementation is a capability regression.** Before porting the mock's chart or table, grep the feature directory for the component that already does the job. A mock redraws it and quietly drops what ships (16 benchmark options reduced to 4, a 5-series cap reinvented), so name the existing component and diff its capabilities instead of accepting the prototype's version.

```bash
cd apps/engine && .venv/bin/python - <<'EOF'
from core.db import get_db_client
db = get_db_client()
rows = db.rpc('get_llm_leaderboard_metrics', {'time_window_days': 90}).execute().data or []
print(len(rows), {(r['entity_type'], bool(r.get('portfolio_id'))) for r in rows})
EOF
```

### Contrast (measured, not judged)

§5.3 is AAA (>= 7:1) and small labels are where it breaks: 11px muted `#A7ACA9` on the elevated surface `#262B29` measures 6.24:1, and a rank-1 badge of dark ink on saturated green (`#002114` on `#00A572`) measures 5.40:1 — both fail while the same muted ink passes on the canvas at 8.4:1. Check every text token against the surface it actually sits on, not against the page background:

```python
def lum(h):
    r, g, b = (int(h[i:i+2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)

def ratio(a, b):
    la, lb = sorted((lum(a), lum(b)))
    return (lb + 0.05) / (la + 0.05)
```

`scripts/mock-audit.py <file> --contrast '#A7ACA9:#262B29'` prints it with the verdict.

## 4. Report shape

Keep (placement, verbatim) → must change (counts + the rule each breaks) → data lies (three findings, each with the live number beside it) → the decisions still open, as a round. An audit that lists only violations invites "then implement it my way"; an audit that separates placement, surface and data lets the user keep the concept while the system rewrites the rest.
