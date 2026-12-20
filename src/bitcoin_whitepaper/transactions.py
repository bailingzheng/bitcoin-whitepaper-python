"""Signed ownership records, integer amounts, and block reward records."""

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, replace

from .crypto import Wallet, is_valid_public_key, verify


DEFAULT_ANCHOR_AMOUNT = 100
BLOCK_SUBSIDY = 50


def _encode(payload: dict[str, str | int]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def _validate_amount(amount: int, *, allow_zero: bool = False) -> None:
    minimum = 0 if allow_zero else 1
    if type(amount) is not int or amount < minimum:
        raise ValueError(f"amount must be an integer of at least {minimum}")


@dataclass(frozen=True)
class OwnershipAnchor:
    """An externally supplied initial owner, not proof of valid coin issuance."""

    coin_reference: str
    owner_key: bytes
    amount: int = DEFAULT_ANCHOR_AMOUNT

    def __post_init__(self) -> None:
        if not isinstance(self.coin_reference, str) or not self.coin_reference:
            raise ValueError("coin_reference must be a nonempty string")
        if not isinstance(self.owner_key, bytes):
            raise ValueError("owner_key must be immutable bytes")
        _validate_amount(self.amount)

    @property
    def record_id(self) -> str:
        payload = {
            "purpose": "bitcoin-whitepaper/ownership-anchor/v2",
            "coin_reference": self.coin_reference,
            "owner_key": self.owner_key.hex(),
            "amount": self.amount,
        }
        return hashlib.sha256(_encode(payload)).hexdigest()


@dataclass(frozen=True)
class Transfer:
    """A sender-authorized spend with one recipient and an integer amount."""

    previous_id: str
    owner_key: bytes
    signature: bytes
    amount: int

    def __post_init__(self) -> None:
        if not isinstance(self.previous_id, str) or not re.fullmatch(
            r"[0-9a-f]{64}", self.previous_id
        ):
            raise ValueError("previous_id must be a lowercase SHA-256 hex digest")
        if not isinstance(self.owner_key, bytes):
            raise ValueError("owner_key must be immutable bytes")
        if not isinstance(self.signature, bytes):
            raise ValueError("signature must be immutable bytes")
        _validate_amount(self.amount)

    def _payload(self) -> dict[str, str | int]:
        return {
            "purpose": "bitcoin-whitepaper/ownership-transfer/v2",
            "previous_id": self.previous_id,
            "owner_key": self.owner_key.hex(),
            "amount": self.amount,
        }

    def signing_message(self) -> bytes:
        return _encode(self._payload())

    @property
    def record_id(self) -> str:
        payload = self._payload()
        payload["signature"] = self.signature.hex()
        return hashlib.sha256(_encode(payload)).hexdigest()


@dataclass(frozen=True)
class Coinbase:
    """A reward authorized by a block's issuance rules, without a signature."""

    height: int
    previous_hash: str
    owner_key: bytes
    amount: int

    def __post_init__(self) -> None:
        if type(self.height) is not int or self.height < 1:
            raise ValueError("height must be a positive integer")
        if not isinstance(self.previous_hash, str) or not re.fullmatch(
            r"[0-9a-f]{64}", self.previous_hash
        ):
            raise ValueError("previous_hash must be a lowercase SHA-256 hex digest")
        if not isinstance(self.owner_key, bytes):
            raise ValueError("owner_key must be immutable bytes")
        _validate_amount(self.amount, allow_zero=True)

    @property
    def record_id(self) -> str:
        payload = {
            "purpose": "bitcoin-whitepaper/coinbase/v1",
            "height": self.height,
            "previous_hash": self.previous_hash,
            "owner_key": self.owner_key.hex(),
            "amount": self.amount,
        }
        return hashlib.sha256(_encode(payload)).hexdigest()


OwnershipRecord = OwnershipAnchor | Transfer | Coinbase


def create_transfer(
    previous: OwnershipRecord, recipient: bytes, wallet: Wallet, *, fee: int = 0
) -> Transfer:
    """Send the entire input amount minus a fee to one recipient."""
    if wallet.public_key != previous.owner_key:
        raise ValueError("the signing wallet must own the previous record")
    if not is_valid_public_key(recipient):
        raise ValueError("recipient must be a compressed secp256k1 public key")
    if type(fee) is not int or not 0 <= fee < previous.amount:
        raise ValueError("fee must be a nonnegative integer smaller than the input amount")
    unsigned = Transfer(previous.record_id, recipient, b"", previous.amount - fee)
    return replace(unsigned, signature=wallet.sign(unsigned.signing_message()))


def verify_transfer(previous: OwnershipRecord, transfer: Transfer) -> bool:
    """Verify a single step; the previous record must already be trusted."""
    return (
        transfer.previous_id == previous.record_id
        and transfer.amount <= previous.amount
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
