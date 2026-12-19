"""Library-backed secp256k1 ownership signatures for Section 2."""

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


class Wallet:
    """One ephemeral signing key; only the compressed public key is exported."""

    def __init__(self) -> None:
        self._key = ec.generate_private_key(ec.SECP256K1())

    @property
    def public_key(self) -> bytes:
        return self._key.public_key().public_bytes(
            serialization.Encoding.X962,
            serialization.PublicFormat.CompressedPoint,
        )

    def sign(self, message: bytes) -> bytes:
        return self._key.sign(message, ec.ECDSA(hashes.SHA256()))


def _load_public_key(public_key: bytes) -> ec.EllipticCurvePublicKey:
    if (
        not isinstance(public_key, bytes)
        or len(public_key) != 33
        or public_key[0] not in (2, 3)
    ):
        raise ValueError("expected a compressed secp256k1 public key")
    return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256K1(), public_key)


def is_valid_public_key(public_key: bytes) -> bool:
    try:
        _load_public_key(public_key)
    except ValueError:
        return False
    return True


def verify(public_key: bytes, signature: bytes, message: bytes) -> bool:
    """Return False for an invalid signature or malformed public data."""
    try:
        _load_public_key(public_key).verify(
            signature, message, ec.ECDSA(hashes.SHA256())
        )
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True
