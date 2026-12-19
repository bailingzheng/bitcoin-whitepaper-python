"""Section 2: signed ownership history, without a global spent-coin view."""

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace

from .crypto import Wallet, is_valid_public_key, verify


def _encode(payload: dict[str, str]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


@dataclass(frozen=True)
class OwnershipAnchor:
    """An externally supplied initial owner, not proof of valid coin issuance."""

    coin_reference: str
    owner_key: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.coin_reference, str) or not self.coin_reference:
            raise ValueError("coin_reference must be a nonempty string")
        if not isinstance(self.owner_key, bytes):
            raise ValueError("owner_key must be immutable bytes")

    @property
    def record_id(self) -> str:
        payload = {
            "purpose": "bitcoin-whitepaper/ownership-anchor/v1",
            "coin_reference": self.coin_reference,
            "owner_key": self.owner_key.hex(),
        }
        return hashlib.sha256(_encode(payload)).hexdigest()


@dataclass(frozen=True)
class Transfer:
    """A signed reference to a previous record and the next owner's public key."""

    previous_id: str
    owner_key: bytes
    signature: bytes

    def __post_init__(self) -> None:
        if not isinstance(self.previous_id, str) or not re.fullmatch(
            r"[0-9a-f]{64}", self.previous_id
        ):
            raise ValueError("previous_id must be a lowercase SHA-256 hex digest")
        if not isinstance(self.owner_key, bytes):
            raise ValueError("owner_key must be immutable bytes")
        if not isinstance(self.signature, bytes):
            raise ValueError("signature must be immutable bytes")

    def _payload(self) -> dict[str, str]:
        return {
            "purpose": "bitcoin-whitepaper/ownership-transfer/v1",
            "previous_id": self.previous_id,
            "owner_key": self.owner_key.hex(),
        }

    def signing_message(self) -> bytes:
        return _encode(self._payload())

    @property
    def record_id(self) -> str:
        payload = self._payload()
        payload["signature"] = self.signature.hex()
        return hashlib.sha256(_encode(payload)).hexdigest()


def create_transfer(
    previous: OwnershipAnchor | Transfer, recipient: bytes, wallet: Wallet
) -> Transfer:
    """Sign one step from an anchor or an already verified transfer."""
    if wallet.public_key != previous.owner_key:
        raise ValueError("the signing wallet must own the previous record")
    if not is_valid_public_key(recipient):
        raise ValueError("recipient must be a compressed secp256k1 public key")
    unsigned = Transfer(previous.record_id, recipient, b"")
    return replace(unsigned, signature=wallet.sign(unsigned.signing_message()))


def verify_transfer(previous: OwnershipAnchor | Transfer, transfer: Transfer) -> bool:
    """Verify a single step; the previous record must already be trusted."""
    return (
        transfer.previous_id == previous.record_id
        and is_valid_public_key(transfer.owner_key)
        and verify(previous.owner_key, transfer.signature, transfer.signing_message())
    )


def verify_chain(anchor: OwnershipAnchor, transfers: Iterable[Transfer]) -> bool:
    """Check authorization in order, not issuance or absence of another history."""
    if not is_valid_public_key(anchor.owner_key):
        return False
    previous: OwnershipAnchor | Transfer = anchor
    for transfer in transfers:
        if not verify_transfer(previous, transfer):
            return False
        previous = transfer
    return True
