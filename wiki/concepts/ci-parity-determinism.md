---
tags: [ci, testing, determinism, time, lint, github-actions, flaky-tests]
category: concept
---

# CI Parity & Host-State Determinism

A suite that is green locally and red on the runner is a statement about the **host**, not about the code being equivalent. Hosted runners boot fresh, run UTC, carry no user config, and install dependencies from scratch; a workstation is the opposite in all four respects. This page records the divergence classes that actually bit this repo and the fixes that hold on every host.

## Boot-Relative Clock Sentinels

`time.monotonic()` and `time.perf_counter()` are seconds since an arbitrary origin — on Linux, since boot. An "unset" sentinel of `0.0` is therefore not neutral: it describes a cache that was written **at boot**, which reads as fresh to any TTL larger than the host's uptime.

`trading/community_signal.py` carried exactly that:

```python
_cache: tuple[float, list[dict[str, Any]]] = (0.0, [])   # "never fetched"

if time.monotonic() - cached_at < COMMUNITY_CACHE_TTL_SECONDS:   # 300s
    return cached
```

On a workstation up for hours the sentinel is stale, the first call fetches, and every test passes. On a GitHub runner booted ~12 seconds earlier, `12.0 - 0.0 < 300` holds, so `recent_community_claims()` returned the empty sentinel without ever calling the reader — `trading/test_community_signal.py::test_community_claim_cache_queries_once_per_ttl` failed with `assert [] == [{'headline': 'gamma flip at 585'}]`, while the same suite passed in a container, in a clean `git archive` checkout, at every worker count, and under Python 3.12 with a fresh install.

The production consequence was real and invisible to CI-only reasoning: **a freshly booted host served no community signal for the first five minutes of a trading session**, which is precisely the window after a deploy.

### Fix

Make "never fetched" a distinct state rather than a timestamp:

```python
_cache: tuple[float | None, list[dict[str, Any]]] = (None, [])

if cached_at is not None and time.monotonic() - cached_at < COMMUNITY_CACHE_TTL_SECONDS:
    return cached
```

`None` cannot be confused with any clock reading. Seeding with `time.monotonic()` at import is the inferior alternative: it still has to answer "has the first call happened", and it turns module import time into cache content.

### Regression test

The test must simulate a fresh boot **without** patching the stdlib, because `time.monotonic` is shared process-wide and the asyncio event loop reads it for scheduling:

```python
class _FreshBootClock:
    @staticmethod
    def monotonic() -> float:
        return 12.0

with (
    patch("trading.community_signal.get_recent_community_claims", new=fetch),
    patch("trading.community_signal.time", new=_FreshBootClock),   # the module's own name
):
    claims = await recent_community_claims(MagicMock())
```

Rebinding `pkg.mod.time` replaces only the lookup inside that module. Prove the test is red against the pre-fix source (`git checkout HEAD~1 -- <file>`, run, restore) before accepting it — a regression test that only ever ran against the fix documents nothing.

### Same family

- `datetime.now()` naive values compared across hosts in different zones; use an explicit ET/UTC helper.
- On-disk timestamps written with a fixed UTC offset, then compared after a DST boundary.
- TTLs seeded from process start rather than first use.
- `date.today()` evaluated in the container's zone (usually UTC) while the feature means the Eastern calendar day.

## Unpinned Linters Drift the Gate

`requirements.txt` carried a bare `ruff`, so CI installed the current release (0.17.6) while the committed venv and the pre-commit hook kept an older one (0.15.13). Ruff 0.17 extends `SIM102` to `elif` bodies and flagged the SELL guardrail in `execution/reg_t_validation.py` — a file nobody had touched — turning the engine lane red on an otherwise empty diff.

Pinning `ruff==0.15.13` restores parity between three actors that must agree: the pre-commit hook, `verify.sh`, and CI. Prefer the pin over restructuring protected trading logic to satisfy a linter upgrade; upgrade the pin deliberately, with the refactor, in its own change.

Runtime SDKs drift the same way and fail harder. Workflow installs ran `pip install -r apps/engine/requirements.txt`, so `openai` floated to 3.74.1, whose transport is `httpx2` and accepts only numeric, `None`, tuple or `httpx2.Timeout` timeouts; the committed venv stayed on openai 2.32.0 with httpx 0.28.1. The future-forces sentinel died constructing `AsyncOpenAI(timeout=httpx.Timeout(180.0))` in `apps/engine/analytics/future_forces.py`. Pass bare numeric timeouts to SDK clients; installs across `.github/workflows/*`, `docker/archive/Dockerfile.trader`, and the README now use the pinned closure in `apps/engine/requirements.lock`, and `apps/engine/tests/test_requirements_lock.py` fails if a direct manifest requirement is missing from the lock or a workflow installs the manifest instead.

## Reading a Red Job Without Repo Admin

`gh run view --log-failed` on a private repo returns `HTTP 403: Must have admin rights`. Step conclusions still arrive via `gh run view <run_id> --json jobs`, and the run page shows **annotations** to anyone, but pytest's failure list is only an annotation if the job prints it as one.

```yaml
- name: Run engine tests with coverage floor (70%)
  run: |
    set -o pipefail
    python3 -m pytest -n auto --cov=. --cov-config=.coveragerc --cov-fail-under=70 2>&1 | tee pytest-output.log
- name: Summarise engine failures
  if: failure()
  run: |
    grep -E "^(FAILED|ERROR)" pytest-output.log | head -n 20 | while IFS= read -r line; do
      echo "::error title=pytest::${line}"
    done
```

`$GITHUB_STEP_SUMMARY` looks like the natural channel and is the wrong one: it renders inside the same authenticated log view. `::error` lines surface in the run page's annotation block, which needs no admin.

Two traps when adding such a step:

- Do **not** add `|| true`. A pipeline does not inherit `pipefail` unless it is set, so `grep ... | head` already reports `head`'s status. `tests/test_wiki_graph_and_fast_hooks.py` asserts that `|| true` appears nowhere below the Red-Line guard step, so a defensive fallback turns a red test green-to-red for a new reason.
- `.github/workflows/` is a Red-Line path: the pre-commit hook refuses the commit without `ALLOW_REDLINE_EDIT=1`.

## Triage Checklist

1. Compare the run history first: a job red across many pushes is one deterministic environmental failure, not flakiness.
2. Reproduce from `git archive HEAD` (tracked files only), with the CI interpreter and worker count.
3. Ask what differs in **host state**: uptime, clock origin, timezone, locale, CPU count, network egress, injected env vars.
4. Grep for boot-relative clocks (`monotonic`, `perf_counter`, `uptime`) and floating sentinels before blaming parallelism.
5. Fix the sentinel, not the runner; add a regression test that fails on the pre-fix source without mutating stdlib state.

## Related

- [[concepts/test-latency-guards]] — hermetic test policy, zero artificial sleep, latency regression suite
- [[concepts/test-coverage]] — the 70% engine / 40% web floors the engine step enforces
- [[concepts/project-linting]] — pre-commit scoping and the CI workflow steps
- [[entities/ruff-linter]] — selected rules, line length, McCabe threshold
- [[entities/biome-linter]] — warn-level downgrades behind the web lint gate
- [[entities/verify-skill]] — the local runner that mirrors these steps
