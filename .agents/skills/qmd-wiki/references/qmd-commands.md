# QMD command reference

| Command | Purpose | Needs model? | Notes |
|---|---|---|---|
| `qmd search "keywords"` | Fast BM25 keyword search | No | First choice for quick hits. Works immediately.
| `qmd query "question"` | Hybrid + reranking | Yes | Best relevance; loads the embedder, reranker and 1.7B query-expansion model.
| `qmd vsearch "semantic query"` | Vector similarity | Yes | Semantic search; needs the embedding model.
| `qmd get "entities/page.md"` | Read full document | No | Requires `.md` extension; full qmd://wiki/... URI also works.
| `qmd multi-get "concepts/*.md"` | Batch retrieve by glob | No | Good for reading several related pages at once.
| `qmd update` | Re-scan wiki collection | No | Run after creating/modifying wiki pages.
| `qmd embed` | Regenerate embeddings | Yes | Run after `qmd update` so semantic search stays current.

Prefix every invocation with the Node version pin:

```sh
export NVM_DIR="$HOME/.nvm" && . "$NVM_DIR/nvm.sh" && nvm use 24
```

## Scoping to one collection

`~/.config/qmd/index.yml` defines the collections (`wiki`, `git-history`, `knowledge-db`).
An unfiltered `search`/`query`/`vsearch` ranks across all of them; `-c <name>` restricts the
result set, which is the reliable way to stop newsletter or git-history chunks outranking the
page you asked for:

```sh
qmd search -c knowledge-db "preload carousel images"
qmd query  -c knowledge-db "how should carousel images be preloaded while scrolling"
qmd collection list        # confirm a collection exists before blaming ranking
```

Result lines are `qmd://<collection>/<path>:<line> #<colour>`, so a hit in
`qmd://knowledge-db/greatfrontend/…` is the mirrored article corpus, not the wiki.

## Model footprint (the only RAM cost QMD has)

QMD 2.x caches three GGUF files in `~/.cache/qmd/models/` (~2.3 GB total on disk):

| File | Size | Loaded by |
|---|---|---|
| `hf_ggml-org_embeddinggemma-300M-Q8_0.gguf` | ~334 MB | `qmd embed`, `qmd vsearch` |
| `hf_ggml-org_qwen3-reranker-0.6b-q8_0.gguf` | ~639 MB | `qmd query` reranking |
| `hf_tobil_qmd-query-expansion-1.7B-q4_k_m.gguf` | ~1.28 GB | `qmd query` expansion |

- These weights plus node-llama-cpp are the whole inference story: there is no Ollama tier and no
  env var or config key that redirects embedding/rerank/expansion to an HTTP LLM. Do not add one.
- **Low-RAM hosts:** `search`, `get`, `multi-get`, `update` and `ls` never load a model, so BM25
  retrieval stays fully functional with zero model RAM. Keep `qmd embed` best-effort — the
  pre-commit hook and `verify.sh` already downgrade GPU OOM to a warning, and BM25 stays current
  because `qmd update` ran first.
- Swap the embedder only when the corpus needs it (e.g. CJK) via
  `QMD_EMBED_MODEL="hf:Qwen/Qwen3-Embedding-0.6B-GGUF/Qwen3-Embedding-0.6B-Q8_0.gguf"`, then run
  `qmd embed -f` — vectors are not cross-compatible between models.
- The cache is disposable: deleting `~/.cache/qmd/models/` costs a re-download, nothing else.
