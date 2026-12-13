"""Export sealed manifests, .ots proofs, README, and verify_ledger.py for the orphan `ledger` branch."""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ENGINE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = ENGINE_ROOT.parents[1]
if str(ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(ENGINE_ROOT))


def _render_readme(seals: list[dict[str, Any]]) -> str:
    address = next((str(s.get("anchor_address")) for s in seals if s.get("anchor_address")), "TBD")
    rows = []
    for seal in sorted(seals, key=lambda s: str(s.get("session_date") or ""), reverse=True)[:30]:
        sdate = str(seal.get("session_date") or "")
        tx = str(seal.get("base_tx_hash") or "")
        status = str(seal.get("ots_status") or "PENDING_BTC")
        height = seal.get("btc_block_height")
        btc_col = f"BTC #{height}" if height else status
        root = str(seal.get("merkle_root") or "")[:16]
        tx_link = f"[`{tx[:12]}...`](https://basescan.org/tx/{tx})" if tx else "pending"
        rows.append(f"| `{sdate}` | `{root}...` | {tx_link} | `{btc_col}` |")

    table = "\n".join(rows) if rows else "| _(no seals yet)_ | - | - | - |"
    return (
        "# Benchify On-Chain Trade Ledger\n\n"
        "Immutable proof archive for Benchify's public benchmark cohort (active LLM and `sys-*` portfolios).\n\n"
        f"- **Dedicated Base Anchor Address (Chain ID 8453):** `{address}` "
        f"([Basescan](https://basescan.org/address/{address}))\n"
        "- **Live commits:** 0-value EOA self-transfers with readable UTF-8 JSON calldata and gapless EVM nonces.\n"
        "- **Daily seals:** Chained SHA-256 Merkle roots anchored on Base and stamped into Bitcoin via OpenTimestamps.\n\n"
        "## Independent verification (zero dependencies)\n\n"
        "```bash\n"
        "python3 verify_ledger.py \\\n"
        "  --manifest daily/2026/2026-12-14.json \\\n"
        "  --ots daily/2026/2026-12-14.json.ots \\\n"
        "  --base-tx <BASE_TX_HASH> \\\n"
        f"  --anchor-address {address} \\\n"
        "  --check-btc\n"
        "```\n\n"
        "## Latest seals\n\n"
        "| Session | Merkle root | Base tx | Bitcoin OTS |\n"
        "| :--- | :--- | :--- | :--- |\n"
        f"{table}\n"
    )


def export_seals_to_dir(seals: list[dict[str, Any]], output_dir: Path) -> list[Path]:
    """Write README.md, verify_ledger.py, genesis.*, and daily/YYYY/YYYY-MM-DD.* to output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    readme_path = output_dir / "README.md"
    readme_path.write_text(_render_readme(seals), encoding="utf-8")
    written.append(readme_path)

    verifier_src = Path(__file__).resolve().parent / "verify_ledger.py"
    verifier_dst = output_dir / "verify_ledger.py"
    shutil.copyfile(verifier_src, verifier_dst)
    written.append(verifier_dst)

    for seal in seals:
        sdate = str(seal.get("session_date") or "").strip()
        if not sdate:
            continue
        manifest = seal.get("manifest_json")
        if manifest is None:
            continue
        if sdate == "genesis":
            manifest_path = output_dir / "genesis.json"
            ots_path = output_dir / "genesis.json.ots"
        else:
            year = sdate[:4]
            day_dir = output_dir / "daily" / year
            day_dir.mkdir(parents=True, exist_ok=True)
            manifest_path = day_dir / f"{sdate}.json"
            ots_path = day_dir / f"{sdate}.json.ots"

        manifest_path.write_text(
            json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
        written.append(manifest_path)

        b64 = seal.get("ots_proof_b64")
        if b64:
            ots_path.write_bytes(base64.b64decode(b64))
            written.append(ots_path)
    return written


def _clean_git_env() -> dict[str, str]:
    drop = {
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_OBJECT_DIRECTORY",
        "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    }
    return {k: v for k, v in os.environ.items() if k not in drop}


def _git(repo_dir: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        check=check,
        text=True,
        capture_output=True,
        env=_clean_git_env(),
    )


def push_seals_to_branch(seals: list[dict[str, Any]], *, remote: str = "origin", branch: str = "ledger") -> str | None:
    """Commit exported seals onto the orphan `ledger` branch and push without touching `main`."""
    with tempfile.TemporaryDirectory(prefix="benchify-ledger-") as tmp:
        wt_dir = Path(tmp) / "wt"
        remote_exists = (
            _git(REPO_ROOT, "ls-remote", "--exit-code", "--heads", remote, branch, check=False).returncode == 0
        )
        try:
            if remote_exists:
                _git(REPO_ROOT, "fetch", remote, branch)
                _git(REPO_ROOT, "worktree", "add", "--detach", str(wt_dir), f"{remote}/{branch}")
                _git(wt_dir, "checkout", "-B", branch)
            else:
                _git(REPO_ROOT, "worktree", "add", "--orphan", "-b", branch, str(wt_dir))

            export_seals_to_dir(seals, wt_dir)
            _git(wt_dir, "add", "-A")
            if _git(wt_dir, "diff", "--cached", "--quiet", check=False).returncode == 0:
                return None
            _git(wt_dir, "commit", "-m", f"chore(ledger): sync {len(seals)} seal(s) [skip ci]")
            sha = _git(wt_dir, "rev-parse", "HEAD").stdout.strip()
            _git(wt_dir, "push", remote, branch)
            return sha
        finally:
            if wt_dir.exists():
                _git(REPO_ROOT, "worktree", "remove", "--force", str(wt_dir), check=False)
            _git(REPO_ROOT, "worktree", "prune", check=False)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export daily_ledger_seals to a directory or push orphan ledger branch."
    )
    parser.add_argument("--out", type=Path, help="Target directory for exported proof files")
    parser.add_argument(
        "--push", action="store_true", help="Commit and push exported proofs to the orphan ledger branch"
    )
    parser.add_argument("--remote", default="origin", help="Git remote to push when --push is set (default: origin)")
    parser.add_argument("--branch", default="ledger", help="Target branch name (default: ledger)")
    args = parser.parse_args()

    if not args.out and not args.push:
        parser.error("Specify --out <dir> and/or --push")

    from core.db import get_db_client

    sb = get_db_client()
    rows = sb.table("daily_ledger_seals").select("*").order("sealed_at", desc=False).execute().data or []
    if args.out:
        written = export_seals_to_dir(rows, args.out)
        print(f"Exported {len(rows)} seal(s) ({len(written)} files) to {args.out}")
    if args.push:
        sha = push_seals_to_branch(rows, remote=args.remote, branch=args.branch)
        print(f"Pushed {args.branch} commit {sha}" if sha else f"No changes to push to {args.branch}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
