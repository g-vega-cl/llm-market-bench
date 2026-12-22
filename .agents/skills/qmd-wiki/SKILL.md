---
name: qmd-wiki
description: Search project wiki and knowledge-db via QMD before tasks.
version: 1.0.0
author: llm-market-bench
license: MIT
metadata:
  hermes:
    tags: [wiki, qmd, search, knowledge-db, memory]
    related_skills: [pipeline-freshness-triage]
---

# QMD Wiki Search

## When to Use

Search this repo's QMD-indexed `wiki`, `git-history`, `knowledge-db`, and `specs` collections before answering project questions, planning changes, or editing code (`AGENTS.md` Search First rule).

## Procedure

1. **Query via QMD MCP first** (configured in `.mcp.json` and `.pi/mcp.json`, and globally in `~/.gemini/config/mcp_config.json`):
   - Call `mcp__qmd__query` with `searches: [{ "type": "lex", "query": "..." }]`, `collections: ["wiki", "git-history", "knowledge-db", "specs"]`, and a clear `intent`.
   - Use `lex` (BM25) first; add `vec` or `hyde` only if lexical search misses.
2. **Read full pages, not snippets**:
   - Fetch full documents via `mcp__qmd__get` or `mcp__qmd__multi_get` (or `read_file` on `wiki/<path>.md`).
3. **Shell fallback under Node 24** (source `nvm` in the same shell call):
   ```sh
   export NVM_DIR="$HOME/.nvm" && . "$NVM_DIR/nvm.sh" && nvm use 24
   qmd search "keywords" -c wiki -n 10
   qmd get "entities/engine.md"
   ```
4. **Reverse code-to-wiki lookup**:
   - `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py --affected-by apps/free_llm_proxy/router.py`
   - Fallback catalog: `wiki/index.md` or `./apps/engine/.venv/bin/python3 apps/engine/wiki_lint.py --topic-map`.
5. **After editing wiki pages**: run `cd apps/engine && ./.venv/bin/python3 wiki_lint.py`, then `TERM=xterm qmd update && TERM=xterm qmd embed` from the main checkout (worktree edits stay invisible until landed).

## Core Rules

- **Verify before claiming "live".** A wiki page describes intent, not deployment state. Prove UI wiring, applied schema, and live producer rows before stating something is visible.
- **Read runtime constants, not wiki prose**, for cadence, quotas, or schedules.
- **QMD uses local GGUF via `node-llama-cpp`**, never Ollama; check `.nvmrc` (Node 24 ABI) on `NODE_MODULE_VERSION` errors.
- **Filter multi-collection searches** (`-c wiki` or `grep '^qmd://wiki/'`). For `knowledge-db` newsletter/article hits, never hand-edit files (re-synced by `pnpm knowledge:sync`).
- **Triage-inbox entries** are `[UNVERIFIED]` observations, not tasks; split compound clauses and delete lines only after fixes land.

## References (load on demand)

- `references/qmd-commands.md` — QMD command matrix (`search` vs `query` vs `vsearch`), GGUF sizes, and low-RAM BM25 paths.
- `references/verifying-feature-claims.md` — three-layer check (UI wiring, schema, producer) and stale-doc audit commands.
- `references/triage-inbox-disposition.md` — claim-class probes, risk grouping, and delete-not-strike rules.
- `references/wiki-maintenance.md` — full archived `wiki-research` rules and edge-case pitfalls (merged from Hermes local skills).
