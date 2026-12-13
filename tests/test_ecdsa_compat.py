"""The cryptography backend must read what python-ecdsa wrote.

fixtures/ecdsa-compat.json was made once with python-ecdsa 0.19.2. It is a test
key only. These tests do not import `ecdsa`, so the runtime and the suite do not
depend on it. The last test checks the other direction when `ecdsa` happens to
be installed, and is skipped otherwise.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from vesper import crypto
from vesper.crypto import (
    EcdsaIdentity,
    canonical_bytes,
    generate_identity,
    load_identity,
    public_kid_matches,
    verify_signature,
)
from vesper.errors import CryptoError

FIXTURE = json.loads(
    (Path(__file__).resolve().parent.parent / "fixtures" / "ecdsa-compat.json").read_text(
        encoding="utf-8"
    )
)


def _legacy_identity_dir(tmp_path: Path) -> Path:
    """An identity directory laid out exactly as vesper 0.2.0 wrote it."""
    ident = tmp_path / "identity"
    ident.mkdir(mode=0o700)
    os.chmod(ident, 0o700)
    key = ident / "edcsa-p256.priv"
    key.write_text(FIXTURE["private_key_pem_sec1"], encoding="utf-8")
    os.chmod(key, 0o600)
    public = {
        "algo": "ecdsa-p256",
        "curve": "secp256r1",
        "kid": FIXTURE["kid"],
        "public_key_hex": FIXTURE["public_key_hex"],
    }
    pub = ident / "public.json"
    pub.write_text(json.dumps(public, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    os.chmod(pub, 0o644)
    return ident


def test_fixture_public_point_layout() -> None:
    # python-ecdsa to_string() is raw X || Y (64 bytes). vesper stores 0x04 first.
    raw = bytes.fromhex(FIXTURE["ecdsa_to_string_hex"])
    assert len(raw) == 64
    assert FIXTURE["public_key_hex"] == ("04" + raw.hex())
    assert FIXTURE["kid"] == hashlib.sha256(bytes.fromhex(FIXTURE["public_key_hex"])).hexdigest()[:16]
    assert public_kid_matches(FIXTURE["public_key_hex"], FIXTURE["kid"])


def test_old_sec1_pem_loads_with_same_public_point_and_kid(tmp_path: Path) -> None:
    assert FIXTURE["private_key_pem_sec1"].startswith("-----BEGIN EC PRIVATE KEY-----")
    loaded = load_identity(_legacy_identity_dir(tmp_path))
    assert isinstance(loaded, EcdsaIdentity)
    assert loaded.kid == FIXTURE["kid"]
    assert loaded.public_key_hex == FIXTURE["public_key_hex"]


@pytest.mark.parametrize("index", range(len(FIXTURE["signatures"])))
def test_old_signatures_verify(index: int) -> None:
    item = FIXTURE["signatures"][index]
    verify_signature(
        algo="ecdsa-p256",
        body=item["body"],
        signature_hex=item["signature_hex"],
        public_key_hex=FIXTURE["public_key_hex"],
        hmac_key=None,
    )


def test_old_signatures_fail_when_body_or_signature_changes() -> None:
    item = FIXTURE["signatures"][0]
    with pytest.raises(CryptoError, match="bad_signature"):
        verify_signature(
            algo="ecdsa-p256",
            body={**item["body"], "n": 999},
            signature_hex=item["signature_hex"],
            public_key_hex=FIXTURE["public_key_hex"],
            hmac_key=None,
        )
    sig = bytearray(bytes.fromhex(item["signature_hex"]))
    sig[-1] ^= 0x01
    with pytest.raises(CryptoError, match="bad_signature"):
        verify_signature(
            algo="ecdsa-p256",
            body=item["body"],
            signature_hex=bytes(sig).hex(),
            public_key_hex=FIXTURE["public_key_hex"],
            hmac_key=None,
        )


def test_old_key_signs_and_old_and_new_signatures_both_verify(tmp_path: Path) -> None:
    loaded = load_identity(_legacy_identity_dir(tmp_path))
    body = {"kind": "new-signature-by-old-key", "n": 1}
    signature = loaded.sign_canonical(body)
    loaded.verify_canonical(body, signature)
    # Signatures are randomized, so two signatures of one body differ and both verify.
    again = loaded.sign_canonical(body)
    assert again != signature
    loaded.verify_canonical(body, again)
    old = FIXTURE["signatures"][1]
    loaded.verify_canonical(old["body"], old["signature_hex"])


def test_new_key_uses_the_old_file_and_point_formats(tmp_path: Path) -> None:
    made = generate_identity(tmp_path / "identity")
    pem = (tmp_path / "identity" / "edcsa-p256.priv").read_text(encoding="utf-8")
    assert pem.startswith("-----BEGIN EC PRIVATE KEY-----\n")
    assert pem.rstrip().endswith("-----END EC PRIVATE KEY-----")
    assert len(made.public_key_hex) == 130 and made.public_key_hex.startswith("04")
    assert made.kid == hashlib.sha256(bytes.fromhex(made.public_key_hex)).hexdigest()[:16]
    signature = bytes.fromhex(made.sign_canonical({"a": 1}))
    assert signature[0] == 0x30  # DER SEQUENCE, as before
    assert load_identity(tmp_path / "identity").kid == made.kid


def test_wrong_curve_is_refused(tmp_path: Path) -> None:
    backend = crypto._load_backend()
    assert backend is not None
    ec, ser = backend["ec"], backend["serialization"]
    key = ec.generate_private_key(ec.SECP384R1())
    ident = tmp_path / "identity"
    ident.mkdir(mode=0o700)
    os.chmod(ident, 0o700)
    path = ident / "edcsa-p256.priv"
    path.write_bytes(
        key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.TraditionalOpenSSL, ser.NoEncryption())
    )
    os.chmod(path, 0o600)
    (ident / "public.json").write_text(
        json.dumps({"algo": "ecdsa-p256", "curve": "secp256r1", "kid": "x", "public_key_hex": "04"}),
        encoding="utf-8",
    )
    with pytest.raises(CryptoError, match="P-256"):
        load_identity(ident)


def test_non_ec_key_and_garbage_are_refused() -> None:
    with pytest.raises(CryptoError, match="could not be parsed"):
        crypto._parse_ecdsa_private(b"not a pem")
    backend = crypto._load_backend()
    assert backend is not None
    from cryptography.hazmat.primitives.asymmetric import ed25519

    pem = ed25519.Ed25519PrivateKey.generate().private_bytes(
        backend["serialization"].Encoding.PEM,
        backend["serialization"].PrivateFormat.PKCS8,
        backend["serialization"].NoEncryption(),
    )
    with pytest.raises(CryptoError, match="not an elliptic curve key"):
        crypto._parse_ecdsa_private(pem)


def test_public_point_not_on_curve_is_bad_signature() -> None:
    item = FIXTURE["signatures"][0]
    off_curve = "04" + "11" * 64
    with pytest.raises(CryptoError, match="bad_signature"):
        verify_signature(
            algo="ecdsa-p256",
            body=item["body"],
            signature_hex=item["signature_hex"],
            public_key_hex=off_curve,
            hmac_key=None,
        )


def test_new_signatures_and_keys_verify_under_python_ecdsa(tmp_path: Path) -> None:
    old = pytest.importorskip("ecdsa")
    from ecdsa.util import sigdecode_der

    made = generate_identity(tmp_path / "identity")
    pem = (tmp_path / "identity" / "edcsa-p256.priv").read_bytes()
    signing = old.SigningKey.from_pem(pem)
    assert signing.curve == old.NIST256p
    assert b"\x04" + signing.get_verifying_key().to_string() == bytes.fromhex(made.public_key_hex)
    body = {"kind": "new-to-old", "n": 1}
    digest = hashlib.sha256(canonical_bytes(body)).digest()
    verifying = old.VerifyingKey.from_string(bytes.fromhex(made.public_key_hex)[1:], curve=old.NIST256p)
    assert verifying.verify_digest(
        bytes.fromhex(made.sign_canonical(body)), digest, sigdecode=sigdecode_der
    )
