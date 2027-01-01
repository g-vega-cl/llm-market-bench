---
name: ci-parity-triage
description: Triage GitHub Actions CI failures that pass locally. Invoke with /ci-parity-triage.
disable-model-invocation: true
---

# CI Parity Triage

Diagnose red remote jobs that pass locally by isolating environment, lockfile, clock, and clean-checkout differences before editing code.

## Core Rules

1. **Separate pre-existing from new first**: `gh run list -w <workflow>.yml --limit 12 --json createdAt,conclusion,headSha`. If the parent commit already failed the same step, report that first with the run count.
2. **Identify the failing step**: `gh run view <run_id> --json jobs --jq '.jobs[] | {name, conclusion, steps: [.steps[] | select(.conclusion=="failure") | .name]}'`.
3. **Work around `--log-failed` 403s**: Without repo admin, `--log-failed` returns HTTP 403. Read step conclusions and annotations from `gh run view <run_id>`, and never invent a traceback. In workflows, emit `::error title=pytest::${line}` from `tee`d output without `|| true` below the Red-Line guard step.
4. **Reproduce from a clean archive**: Untracked caches, `.env`, and local artifacts hide bugs. Extract `git archive HEAD` into a temp directory, assert `apps/engine/.env` is absent, and run the failing command with the engine venv interpreter.
5. **Match runner environment**: Compare Python version (CI pins 3.12), worker counts (`-n 4` locally; never unbounded `-n auto`), and env vars. Check whether CI installs `requirements.lock` or unpinned `requirements.txt`.
6. **Check host-state assumptions**: `time.monotonic()` starts near 0 on freshly booted CI VMs, UTC clocks differ from local ET, and naive `datetime.now()` diverges across zones. Fix sentinels (`None` instead of `0.0`) and inject clocks instead of patching stdlib `time.monotonic`.
7. **Greening one step is not greening CI**: Run every downstream step of the failing job in CI order (lint -> format -> typecheck -> tests -> build) before claiming CI is fixed.
8. **Detect flakes honestly**: A red run followed by a green run on identical bytes is transient. Report the failing run, clearing run, clean-archive result, and suspect test repeated at CI worker count.
9. **Verify generated files**: If a tracked codegen file (`routeTree.gen.ts`, `database-types.ts`) fails in CI, regenerate it via the real build/script rather than hand-editing.
10. **Verify scheduled workflow fixes by dispatch**: After pushing, dispatch `gh workflow run <file>.yml --ref main ...`, watch the matching `headSha`, and verify the fixed code path ran.

## Divergence Checklist (in order)

1. **Clock semantics**: `time.monotonic()` 0-sentinels, naive `datetime.now()`, fixed UTC offsets across DST.
2. **Local-only artifacts**: `.env`, caches, SQLite files, untracked fixtures (caught by `git archive`).
3. **Interpreter / dependency drift**: Diff `pip list` against CI installs; check `ruff --version` parity; pass numeric `timeout=180.0` (not `httpx.Timeout`) to LLM SDK clients.
4. **Install-site drift**: Keep `.github/workflows/ci.yml`, Dockerfiles, README, and `requirements.lock` aligned (`references/dependency-lock-remediation.md`).
5. **Parallelism**: Shared-state races under xdist/vitest workers.
6. **Env vars & patch targets**: Verify mocks patch the module that actually reads the symbol, not an unrelated module masked by `.env`.
7. **Dual module identities**: Engine code must import relative to `apps/engine` (never `from apps.engine.`).

## Workflow

1. Identify failing job/step and classify pre-existing vs regression (rules 1–3).
2. Reproduce from a clean `git archive` checkout matching CI's interpreter/steps.
3. Classify the divergence using the checklist above.
4. Add a deterministic local reproduction test that fails before the fix, apply the minimal fix, and run scoped `./.agents/skills/verify/scripts/verify.sh --engine` or `--web`.
5. After landing, verify CI badge or `gh run view` (cache-bust badge SVG if API rate-limited).

## References

- `references/lint-gate-triage.md` — pnpm/Biome/typecheck/build severity rules and regenerating route trees.
- `references/dependency-lock-remediation.md` — auditing and regenerating `requirements.lock` and adding drift guards.
