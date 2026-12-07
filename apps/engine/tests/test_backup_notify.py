"""notify() must never post ops traffic to the product's public trade feed.

The backup jobs alerted through ``TELEGRAM_TRADE_*`` — the same bot and chat the
trade feed publishes to — so a nightly "backup ok - …166MB" landed in a public
channel as if it were a product event. These cases pin the separation: credentials
come from ``TELEGRAM_OPS_*`` only, an env file holding just the trade keys sends
nothing, a failed send is reported as undelivered (so the watchdog does not stamp
its dedupe window over an alert that never left), and the provider message id is
kept because that is the only handle that can delete a misrouted post.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from shutil import which

import pytest

ROOT = Path(__file__).resolve().parents[3]
LIB = ROOT / "scripts" / "lib" / "backup_common.sh"

pytestmark = pytest.mark.skipif(which("jq") is None, reason="jq not installed")

TRADE_ENV = "TELEGRAM_TRADE_BOT_TOKEN=999:TRADE_TOKEN\nTELEGRAM_TRADE_CHAT_ID=-100tradechat\n"
OPS_ENV = "TELEGRAM_OPS_BOT_TOKEN=111:OPS_TOKEN\nTELEGRAM_OPS_CHAT_ID=4242\n"


@pytest.fixture()
def curl_stub(tmp_path):
    """A `curl` first on PATH that records its argv and answers like the Bot API."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv = tmp_path / "curl-argv"
    stub = bin_dir / "curl"
    stub.write_text(
        f'#!/bin/sh\nprintf "%s\\n" "$@" > "{argv}"\nprintf "%s" "${{STUB_RESPONSE-}}"\nexit "${{STUB_EXIT:-0}}"\n'
    )
    stub.chmod(0o755)
    return {"bin": bin_dir, "argv": argv}


def run_notify(tmp_path, curl_stub, *, ops_env: str | None, engine_env: str = "", extra_env=None):
    env_file = tmp_path / "engine.env"
    env_file.write_text(engine_env)
    env = {
        "PATH": f"{curl_stub['bin']}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "ENV_FILE": str(env_file),
        "OPS_ENV_FILE": str(ops_env if ops_env is not None else tmp_path / "absent.env"),
    }
    env.update(extra_env or {})
    return subprocess.run(
        ["bash", "-c", f'source "{LIB}"; notify "backup ok - test.object 166MB"'],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def write_ops(tmp_path, body: str = OPS_ENV) -> Path:
    path = tmp_path / "ops.env"
    path.write_text(body)
    return path


def test_trade_credentials_alone_send_nothing(tmp_path, curl_stub):
    """The regression itself: an env file holding only the feed's keys is not a channel."""
    proc = run_notify(tmp_path, curl_stub, ops_env=None, engine_env=TRADE_ENV)

    assert proc.returncode != 0
    assert not curl_stub["argv"].exists(), "notify posted with only TELEGRAM_TRADE_* configured"
    assert "no TELEGRAM_OPS_*" in proc.stderr


def test_ops_credentials_win_even_when_trade_keys_are_present(tmp_path, curl_stub):
    proc = run_notify(
        tmp_path,
        curl_stub,
        ops_env=str(write_ops(tmp_path)),
        engine_env=TRADE_ENV,
        extra_env={"STUB_RESPONSE": '{"ok":true,"result":{"message_id":7}}'},
    )

    assert proc.returncode == 0, proc.stderr
    sent = curl_stub["argv"].read_text()
    assert "111:OPS_TOKEN" in sent
    assert "chat_id=4242" in sent
    assert "999:TRADE_TOKEN" not in sent, "the trade token must never carry an ops message"
    assert "100tradechat" not in sent


def test_failed_send_is_reported_as_undelivered(tmp_path, curl_stub):
    proc = run_notify(
        tmp_path,
        curl_stub,
        ops_env=str(write_ops(tmp_path)),
        extra_env={"STUB_EXIT": "22"},
    )

    assert proc.returncode != 0, "a 4xx must not look like a delivered alert"
    assert "telegram send failed" in proc.stderr


def test_message_id_is_kept_for_deletion(tmp_path, curl_stub):
    proc = run_notify(
        tmp_path,
        curl_stub,
        ops_env=str(write_ops(tmp_path)),
        extra_env={"STUB_RESPONSE": '{"ok":true,"result":{"message_id":4242}}'},
    )

    assert proc.returncode == 0, proc.stderr
    assert "message_id=4242" in proc.stderr


def test_body_goes_through_data_urlencode(tmp_path, curl_stub):
    """The watchdog body is multi-line; `--data` would send the raw newline and fail."""
    proc = run_notify(
        tmp_path,
        curl_stub,
        ops_env=str(write_ops(tmp_path)),
        extra_env={"STUB_RESPONSE": '{"ok":true,"result":{"message_id":8}}'},
    )

    assert proc.returncode == 0, proc.stderr
    argv = curl_stub["argv"].read_text().splitlines()
    body = "text=backup ok - test.object 166MB"
    assert body in argv
    assert argv[argv.index(body) - 1] == "--data-urlencode", "text must be URL-encoded by curl"


def test_no_call_site_aborts_when_the_alert_does_not_leave():
    """`notify` returns non-zero on a dropped alert; a bare call under `set -euo pipefail`
    turns a missing ops credential into a failed unit that skips its documented exit code."""
    offenders = []
    for script in sorted((ROOT / "scripts").glob("*.sh")):
        for number, line in enumerate(script.read_text().splitlines(), 1):
            if "notify " not in line or line.lstrip().startswith("#"):
                continue
            stripped = line.strip()
            if stripped.startswith("if notify ") or "|| true" in line or "|| log" in line:
                continue
            offenders.append(f"{script.name}:{number}: {stripped}")

    assert offenders == [], "unguarded notify call sites: " + "; ".join(offenders)
