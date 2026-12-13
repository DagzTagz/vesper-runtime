# Authorized use only: defensive research, authorized testing, and education.
# See RESPONSIBLE_USE.md. This header is a statement of intent, not a license change.
"""Document signatures. This is the only module that reads or writes key bytes.

Canonical bytes are UTF-8 JSON with sort_keys=True, separators=(",", ":"),
and allow_nan=False. The digest is SHA-256 of those bytes.

ECDSA P-256 (secp256r1), when the `cryptography` package imports:
  sign the 32-byte digest with ECDSA over a prehashed SHA-256 digest
  (OpenSSL, constant time), DER-encoded, hex.
  kid is the first 16 hex characters of SHA-256 over the uncompressed
  public point (0x04 || X || Y). Truncation is an identifier, not a proof.
  The signature is the proof.

HMAC-SHA256 fallback, only when `cryptography` does not import AND the operator set
VESPER_INSECURE_ALLOW_HMAC_FALLBACK=1:
  HMAC over the canonical bytes (the bytes, not the raw digest alone).
  The key file is identity/hmac.key. public.json stores the kid only.
  An HMAC key is a shared secret: whoever can verify a fork can also forge
  one. Without the opt-in, vesper refuses to create an HMAC key and refuses
  to sign with an existing one. Verifying existing HMAC forks still works.

The backend moved from python-ecdsa to `cryptography` because python-ecdsa has
a timing side channel on P-256 signing (DB-001) that upstream will not fix.
Key files, public points, kid values and signatures are byte-compatible with
what python-ecdsa wrote: the private key is an SEC1 "EC PRIVATE KEY" PEM, the
public point is 0x04 || X || Y, and signatures are DER. fixtures/ecdsa-compat.json
holds a key and signatures made with python-ecdsa and tests/test_ecdsa_compat.py
checks them.

Key files are opened with O_NOFOLLOW. Mode is checked with fstat on that
same descriptor. A mode other than 0600 is refused and is not repaired.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

from vesper.errors import CryptoError, IOPermissionError, ValidationError
from vesper.paths import (
    ECDSA_KEY_FILENAME,
    HMAC_KEY_FILENAME,
    PUBLIC_FILENAME,
    assert_mode,
    create_private_dir,
)

_BACKEND: dict[str, Any] | None | bool = None

# Loudly named on purpose. "1" is the only value that opts in.
INSECURE_HMAC_ENV = "VESPER_INSECURE_ALLOW_HMAC_FALLBACK"

MISSING_ECDSA_MESSAGE = (
    "the `cryptography` package is not installed, so vesper cannot create an ECDSA "
    "signing key. Install it: pip install 'cryptography>=50.0.0'. vesper no longer "
    "falls back to an HMAC key on its own, because an HMAC key is a shared "
    "secret: anyone who can verify a fork with it can also forge one. To accept "
    f"that anyway, set {INSECURE_HMAC_ENV}=1."
)
HMAC_SIGN_REFUSED_MESSAGE = (
    "this workspace has an HMAC key (identity/hmac.key), a shared secret: anyone "
    "who can read it can forge forks. vesper now refuses to sign with it. "
    "Existing forks still verify. To move to ECDSA, install `cryptography` and start a "
    "new workspace with `vesper init` (see docs/forks.md, 'Moving off an HMAC "
    f"key'). To keep signing with this key anyway, set {INSECURE_HMAC_ENV}=1."
)
INSECURE_WARNING = (
    "vesper: WARNING: using an HMAC shared-secret key because "
    f"{INSECURE_HMAC_ENV}=1. Anyone who can verify these forks can forge them."
)


def hmac_fallback_allowed() -> bool:
    """True only when the operator explicitly opted in to HMAC keys."""
    return os.environ.get(INSECURE_HMAC_ENV) == "1"


def require_signing_backend() -> None:
    """Raise CryptoError before anything is written when no safe key type is available."""
    if not ecdsa_available() and not hmac_fallback_allowed():
        raise CryptoError(MISSING_ECDSA_MESSAGE)


def require_can_sign(identity: Identity) -> None:
    """Raise CryptoError for an HMAC identity unless the operator opted in."""
    if isinstance(identity, HmacIdentity):
        if not hmac_fallback_allowed():
            raise CryptoError(HMAC_SIGN_REFUSED_MESSAGE)
        print(INSECURE_WARNING, file=sys.stderr)


def ecdsa_available() -> bool:
    """True when the `cryptography` package imported, so ECDSA P-256 can be used."""
    return _load_backend() is not None


def _load_backend() -> dict[str, Any] | None:
    global _BACKEND
    if _BACKEND is False:
        return None
    if isinstance(_BACKEND, dict):
        return _BACKEND
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import Prehashed
    except ImportError:
        _BACKEND = False
        return None
    _BACKEND = {
        "ec": ec,
        "serialization": serialization,
        "InvalidSignature": InvalidSignature,
        # ECDSA over a digest that vesper already computed. The signature is DER.
        "algorithm": ec.ECDSA(Prehashed(hashes.SHA256())),
    }
    return _BACKEND


# Older name, kept so code and tests that patched or called it still work.
_load_ecdsa = _load_backend


def canonical_bytes(obj: object) -> bytes:
    """UTF-8 canonical JSON. Rejects NaN and Infinity."""
    try:
        text = json.dumps(
            obj,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValidationError("value is not canonical JSON") from exc
    return text.encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_digest(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


@dataclass(frozen=True)
class EcdsaIdentity:
    """ECDSA P-256 identity. The private key stays on this object."""

    kid: str
    public_key_hex: str
    public_doc: dict[str, Any]
    _key: object = field(repr=False)
    algo: ClassVar[str] = "ecdsa-p256"

    def verify_canonical(self, body: dict[str, Any], signature_hex: str) -> None:
        verify_signature(
            algo=self.algo,
            body=body,
            signature_hex=signature_hex,
            public_key_hex=self.public_key_hex,
            hmac_key=None,
        )

    def sign_canonical(self, body: dict[str, Any]) -> str:
        backend = _load_backend()
        if backend is None:
            raise CryptoError("ECDSA backend is not available")
        signature = self._key.sign(  # type: ignore[attr-defined]
            sha256_digest(canonical_bytes(body)),
            backend["algorithm"],
        )
        return signature.hex()


@dataclass(frozen=True)
class HmacIdentity:
    """HMAC-SHA256 fallback identity. It has no public point."""

    kid: str
    public_doc: dict[str, Any]
    _key: bytes = field(repr=False)
    algo: ClassVar[str] = "hmac-sha256"
    public_key_hex: ClassVar[None] = None

    def verify_canonical(self, body: dict[str, Any], signature_hex: str) -> None:
        verify_signature(
            algo=self.algo,
            body=body,
            signature_hex=signature_hex,
            public_key_hex=None,
            hmac_key=self._key,
        )

    def sign_canonical(self, body: dict[str, Any]) -> str:
        # Defense in depth: callers check require_can_sign first.
        if not hmac_fallback_allowed():
            raise CryptoError(HMAC_SIGN_REFUSED_MESSAGE)
        return hmac.new(self._key, canonical_bytes(body), hashlib.sha256).hexdigest()


# A loaded identity is exactly one of these. The algorithm is the type, so an
# ECDSA identity without a key, or one holding both keys, cannot be built.
Identity = EcdsaIdentity | HmacIdentity


def _kid_from_uncompressed(point: bytes) -> str:
    return sha256_hex(point)[:16]


def _public_doc_is_clean(doc: dict[str, Any]) -> None:
    blob = json.dumps(doc, sort_keys=True)
    if "BEGIN" in blob or "PRIVATE" in blob or "-----" in blob:
        raise CryptoError("public identity file contains secret-shaped text")


def _read_regular_nofollow(path: Path, limit: int) -> bytes:
    """Read a regular file without following a symlink."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as exc:
        raise IOPermissionError("cannot open identity file") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise IOPermissionError("identity file is not a regular file")
        if info.st_size > limit:
            raise IOPermissionError("identity file is too large")
        return os.read(fd, info.st_size)
    finally:
        os.close(fd)


def _read_secret(path: Path) -> bytes:
    """Read a regular file whose permission bits are exactly 0600."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as exc:
        raise IOPermissionError("cannot open key file") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise IOPermissionError("key is not a regular file")
        if stat.S_IMODE(info.st_mode) != 0o600:
            raise IOPermissionError("refusing key that is not mode 0600")
        if info.st_size <= 0 or info.st_size > 16384:
            raise IOPermissionError("key file size is not usable")
        return os.read(fd, info.st_size)
    finally:
        os.close(fd)


def _write_secret(path: Path, data: bytes) -> None:
    """Create a new 0600 file. Do not overwrite. Do not follow a symlink."""
    if path.exists() or path.is_symlink():
        raise IOPermissionError("refusing to overwrite a key file")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except OSError as exc:
        raise IOPermissionError("cannot create key file") from exc
    try:
        os.write(fd, data)
        os.fchmod(fd, 0o600)
        info = os.fstat(fd)
        if stat.S_IMODE(info.st_mode) != 0o600:
            raise IOPermissionError("key mode is not 0600 after write")
    except Exception:
        os.close(fd)
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    else:
        os.close(fd)
    # Re-open and fstat so a mode change after the write is not ignored.
    _read_secret(path)


def _write_public(path: Path, doc: dict[str, Any]) -> None:
    _public_doc_is_clean(doc)
    text = json.dumps(doc, sort_keys=True, indent=2) + "\n"
    if path.exists() or path.is_symlink():
        raise IOPermissionError("refusing to overwrite public identity")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    except OSError as exc:
        raise IOPermissionError("cannot create public identity") from exc
    try:
        os.write(fd, text.encode("utf-8"))
        os.fchmod(fd, 0o644)
    finally:
        os.close(fd)


def _uncompressed_point(backend: dict[str, Any], public_key: object) -> bytes:
    """0x04 || X || Y, 65 bytes. python-ecdsa's to_string() is X || Y without the 0x04."""
    ser = backend["serialization"]
    return public_key.public_bytes(  # type: ignore[attr-defined]
        ser.Encoding.X962, ser.PublicFormat.UncompressedPoint
    )


def _parse_ecdsa_private(pem: bytes) -> tuple[object, str, str]:
    backend = _load_backend()
    if backend is None:
        raise CryptoError("ECDSA backend is not available")
    ec = backend["ec"]
    try:
        key = backend["serialization"].load_pem_private_key(pem, password=None)
    except Exception as exc:
        raise CryptoError("key file could not be parsed") from exc
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise CryptoError("key is not an elliptic curve key")
    if not isinstance(key.curve, ec.SECP256R1):
        raise CryptoError("key curve is not P-256")
    uncompressed = _uncompressed_point(backend, key.public_key())
    kid = _kid_from_uncompressed(uncompressed)
    return key, kid, uncompressed.hex()


def _public_key_kid(public_key_hex: str) -> str:
    try:
        raw = bytes.fromhex(public_key_hex)
    except ValueError as exc:
        raise CryptoError("public key hex is malformed") from exc
    if len(raw) != 65 or raw[0] != 0x04:
        raise CryptoError("public key is not an uncompressed P-256 point")
    return _kid_from_uncompressed(raw)


def generate_identity(identity_dir: Path) -> Identity:
    """Create identity_dir at 0700 and a new key at 0600.

    ECDSA when `cryptography` imports. Otherwise HMAC only with the explicit
    VESPER_INSECURE_ALLOW_HMAC_FALLBACK=1 opt-in; without it, raise before
    anything is created.
    """
    require_signing_backend()
    create_private_dir(identity_dir)
    if ecdsa_available():
        backend = _load_backend()
        assert backend is not None
        key = backend["ec"].generate_private_key(backend["ec"].SECP256R1())
        ser = backend["serialization"]
        # SEC1 "EC PRIVATE KEY", the same PEM layout python-ecdsa wrote.
        pem = key.private_bytes(
            ser.Encoding.PEM, ser.PrivateFormat.TraditionalOpenSSL, ser.NoEncryption()
        )
        _write_secret(identity_dir / ECDSA_KEY_FILENAME, pem)
        uncompressed = _uncompressed_point(backend, key.public_key())
        kid = _kid_from_uncompressed(uncompressed)
        public = {
            "algo": "ecdsa-p256",
            "curve": "secp256r1",
            "kid": kid,
            "public_key_hex": uncompressed.hex(),
        }
        _write_public(identity_dir / PUBLIC_FILENAME, public)
        return EcdsaIdentity(kid, uncompressed.hex(), public, key)

    print(INSECURE_WARNING, file=sys.stderr)
    key_bytes = os.urandom(32)
    _write_secret(identity_dir / HMAC_KEY_FILENAME, key_bytes)
    kid = sha256_hex(key_bytes)[:16]
    public = {"algo": "hmac-sha256", "hmac_kid": kid, "kid": kid}
    _write_public(identity_dir / PUBLIC_FILENAME, public)
    return HmacIdentity(kid, public, key_bytes)


def refuse_insecure_key(path: Path) -> None:
    """Read a key file. A mode other than 0600 raises and does not repair it."""
    _read_secret(path)


def load_identity(identity_dir: Path) -> Identity:
    """Load a key. Refuse a directory that is not 0700 or a key that is not 0600."""
    assert_mode(identity_dir, 0o700, directory=True)
    public_path = identity_dir / PUBLIC_FILENAME
    if public_path.is_symlink() or not public_path.is_file():
        raise IOPermissionError("public identity file is missing")
    try:
        public = json.loads(_read_regular_nofollow(public_path, 65536).decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CryptoError("public identity file is not JSON") from exc
    if not isinstance(public, dict):
        raise CryptoError("public identity file is not an object")
    _public_doc_is_clean(public)
    algo = public.get("algo")
    ecdsa_path = identity_dir / ECDSA_KEY_FILENAME
    hmac_path = identity_dir / HMAC_KEY_FILENAME
    if ecdsa_path.exists() and hmac_path.exists():
        raise IOPermissionError("identity directory has two key files")
    if algo == "ecdsa-p256":
        pem = _read_secret(ecdsa_path)
        key, kid, public_hex = _parse_ecdsa_private(pem)
        if public.get("kid") != kid or public.get("public_key_hex") != public_hex:
            raise CryptoError("public identity does not match the key file")
        if _public_key_kid(public_hex) != kid:
            raise CryptoError("kid does not match the public key")
        return EcdsaIdentity(kid, public_hex, public, key)
    if algo == "hmac-sha256":
        raw = _read_secret(hmac_path)
        kid = sha256_hex(raw)[:16]
        if public.get("kid") != kid or public.get("hmac_kid") != kid:
            raise CryptoError("public identity does not match the key file")
        return HmacIdentity(kid, public, raw)
    raise CryptoError("unknown identity algorithm")


def public_kid_matches(public_key_hex: str, kid: str) -> bool:
    """True when kid is the documented truncation of SHA-256(uncompressed point)."""
    try:
        derived = _public_key_kid(public_key_hex)
    except CryptoError:
        return False
    if len(derived) != len(kid):
        return False
    return hmac.compare_digest(derived, kid)


def verify_signature(
    *,
    algo: str,
    body: dict[str, Any],
    signature_hex: str,
    public_key_hex: str | None,
    hmac_key: bytes | None,
) -> None:
    """Raise CryptoError('bad_signature') when the signature does not match."""
    raw = canonical_bytes(body)
    try:
        signature = bytes.fromhex(signature_hex)
    except ValueError as exc:
        raise CryptoError("bad_signature") from exc
    if algo == "ecdsa-p256":
        if not public_key_hex:
            raise CryptoError("public key is missing")
        _public_key_kid(public_key_hex)
        backend = _load_backend()
        if backend is None:
            raise CryptoError("ECDSA backend is not available")
        point = bytes.fromhex(public_key_hex)
        try:
            # from_encoded_point also checks that the point is on the curve.
            verifying = backend["ec"].EllipticCurvePublicKey.from_encoded_point(
                backend["ec"].SECP256R1(), point
            )
            verifying.verify(signature, sha256_digest(raw), backend["algorithm"])
        except backend["InvalidSignature"] as exc:
            raise CryptoError("bad_signature") from exc
        except Exception as exc:
            raise CryptoError("bad_signature") from exc
        return
    if algo == "hmac-sha256":
        if hmac_key is None:
            raise CryptoError("HMAC key is not loaded")
        expected = hmac.new(hmac_key, raw, hashlib.sha256).digest()
        if not hmac.compare_digest(expected, signature):
            raise CryptoError("bad_signature")
        return
    raise CryptoError("unknown signature algorithm")
