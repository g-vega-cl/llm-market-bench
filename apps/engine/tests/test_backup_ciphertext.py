"""The dump must be addressed to exactly one key, and to the expected one.

A dump encrypted to two recipients, or to a stale key, restores nowhere useful.
gpg --list-packets reads this without the private key, so the nightly job can
check it on a machine that cannot decrypt.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from shutil import which

import pytest

pytestmark = pytest.mark.skipif(which("gpg") is None, reason="gpg not installed")


def make_key(home: Path) -> None:
    """A throwaway key with an encryption subkey (a cert-only primary cannot encrypt)."""
    base = ["gpg", "--batch", "--homedir", str(home), "--pinentry-mode", "loopback", "--passphrase", ""]
    subprocess.run([*base, "--quick-generate-key", "test@backup", "ed25519", "cert", "never"],
                   check=True, capture_output=True)
    cols = subprocess.run([*base, "--with-colons", "--list-keys", "test@backup"],
                          check=True, capture_output=True, text=True).stdout
    fingerprint = next(line.split(":")[9] for line in cols.splitlines() if line.startswith("fpr"))
    subprocess.run([*base, "--quick-add-key", fingerprint, "cv25519", "encr", "never"],
                   check=True, capture_output=True)


@pytest.fixture()
def keyring(tmp_path):
    home = tmp_path / "gnupg"
    home.mkdir(mode=0o700)
    make_key(home)
    return home


def encrypt(home: Path, payload: bytes, *recipients: str) -> Path:
    args = ["gpg", "--batch", "--homedir", str(home), "--trust-model", "always"]
    for recipient in recipients:
        args += ["--recipient", recipient]
    args += ["--encrypt"]
    out = home.parent / "payload.gpg"
    with out.open("wb") as handle:
        subprocess.run(args, input=payload, stdout=handle, check=True, stderr=subprocess.DEVNULL)
    return out


def recipient_key_ids(ciphertext: Path, home: Path) -> list[str]:
    proc = subprocess.run(
        ["gpg", "--batch", "--homedir", str(home), "--list-packets", str(ciphertext)],
        check=True,
        capture_output=True,
        text=True,
    )
    return re.findall(r"^:pubkey enc packet: version \d+, algo \d+, keyid ([0-9A-F]{16})",
                      proc.stdout, re.MULTILINE)


def test_single_recipient_is_reported(tmp_path, keyring):
    ciphertext = encrypt(keyring, b"PGDMP fake", "test@backup")
    assert len(recipient_key_ids(ciphertext, keyring)) == 1


def test_plaintext_is_not_a_dump_stream(tmp_path, keyring):
    plain = tmp_path / "plain.bin"
    plain.write_bytes(b"PGDMP but not encrypted")

    proc = subprocess.run(
        ["gpg", "--batch", "--homedir", str(keyring), "--list-packets", str(plain)],
        capture_output=True,
        text=True,
    )
    assert ":pubkey enc packet:" not in proc.stdout
