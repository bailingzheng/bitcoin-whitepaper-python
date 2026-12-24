"""Library-backed ownership signatures and in-memory wallet keys."""

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


class Wallet:
    """One participant's in-memory key pairs, indexed by compressed public key."""

    def __init__(self) -> None:
        self._keys: dict[bytes, ec.EllipticCurvePrivateKey] = {}

    def new_receiving_key(self) -> bytes:
        """Retain a fresh key pair and return its public key for receiving or change."""
        key = ec.generate_private_key(ec.SECP256K1())
        public_key = key.public_key().public_bytes(
            serialization.Encoding.X962,
            serialization.PublicFormat.CompressedPoint,
        )
        self._keys[public_key] = key
        return public_key

    def sign(self, message: bytes, *, public_key: bytes) -> bytes:
        """Sign with the retained key identified by public_key; reject unknown keys."""
        if not isinstance(public_key, bytes) or public_key not in self._keys:
            raise ValueError("wallet does not control the requested public key")
        return self._keys[public_key].sign(message, ec.ECDSA(hashes.SHA256()))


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
