"""Signed ownership records, integer amounts, and block reward records."""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace

from .crypto import Wallet, is_valid_public_key, verify


DEFAULT_ANCHOR_AMOUNT = 100
BLOCK_SUBSIDY = 50


def _encode(payload: Mapping[str, object]) -> bytes:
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


@dataclass(frozen=True)
class OutPoint:
    """Identify one output; legacy ownership records use output index zero."""

    record_id: str
    output_index: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.record_id, str) or not re.fullmatch(
            r"[0-9a-f]{64}", self.record_id
        ):
            raise ValueError("record_id must be a lowercase SHA-256 hex digest")
        if type(self.output_index) is not int or self.output_index < 0:
            raise ValueError("output_index must be a nonnegative integer")


@dataclass(frozen=True)
class TransactionInput:
    previous_output: OutPoint
    signature: bytes = b""

    def __post_init__(self) -> None:
        if not isinstance(self.previous_output, OutPoint):
            raise ValueError("previous_output must be an OutPoint")
        if not isinstance(self.signature, bytes):
            raise ValueError("signature must be immutable bytes")


@dataclass(frozen=True)
class TransactionOutput:
    owner_key: bytes
    amount: int

    def __post_init__(self) -> None:
        if not isinstance(self.owner_key, bytes):
            raise ValueError("owner_key must be immutable bytes")
        _validate_amount(self.amount)


@dataclass(frozen=True)
class Transaction:
    """Spend named outputs and explicitly create recipients and change."""

    inputs: tuple[TransactionInput, ...]
    outputs: tuple[TransactionOutput, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.inputs, tuple) or not self.inputs or not all(
            isinstance(item, TransactionInput) for item in self.inputs
        ):
            raise ValueError("inputs must be a nonempty tuple of TransactionInput records")
        if not isinstance(self.outputs, tuple) or not self.outputs or not all(
            isinstance(item, TransactionOutput) for item in self.outputs
        ):
            raise ValueError("outputs must be a nonempty tuple of TransactionOutput records")
        if len({item.previous_output for item in self.inputs}) != len(self.inputs):
            raise ValueError("inputs must reference distinct outputs")

    def _payload(self) -> dict[str, object]:
        return {
            "purpose": "bitcoin-whitepaper/transaction/v1",
            "inputs": [
                {
                    "record_id": item.previous_output.record_id,
                    "output_index": item.previous_output.output_index,
                }
                for item in self.inputs
            ],
            "outputs": [
                {"owner_key": output.owner_key.hex(), "amount": output.amount}
                for output in self.outputs
            ],
        }

    def signing_message(self, input_index: int) -> bytes:
        if type(input_index) is not int or not 0 <= input_index < len(self.inputs):
            raise ValueError("input_index must identify an existing input")
        payload = self._payload()
        payload["input_index"] = input_index
        return _encode(payload)

    @property
    def record_id(self) -> str:
        payload = self._payload()
        payload["signatures"] = [item.signature.hex() for item in self.inputs]
        return hashlib.sha256(_encode(payload)).hexdigest()


Spend = Transfer | Transaction
UnspentOutput = OwnershipRecord | TransactionOutput


def create_transaction(
    inputs: tuple[OutPoint, ...],
    outputs: tuple[TransactionOutput, ...],
    wallets: tuple[Wallet, ...],
) -> Transaction:
    """Sign each input; ownership and value require an unspent-output view to check.

    Outputs include any change explicitly. Any unallocated input value is a fee.
    """
    if not isinstance(inputs, tuple) or not all(
        isinstance(item, OutPoint) for item in inputs
    ):
        raise ValueError("inputs must be an immutable tuple of OutPoint records")
    unsigned = Transaction(tuple(TransactionInput(item) for item in inputs), outputs)
    if (
        not isinstance(wallets, tuple)
        or len(wallets) != len(inputs)
        or not all(isinstance(wallet, Wallet) for wallet in wallets)
    ):
        raise ValueError("supply one signing Wallet per input in an immutable tuple")
    if not all(is_valid_public_key(output.owner_key) for output in outputs):
        raise ValueError("outputs must have valid compressed secp256k1 public keys")
    return replace(
        unsigned,
        inputs=tuple(
            replace(item, signature=wallet.sign(unsigned.signing_message(index)))
            for index, (item, wallet) in enumerate(zip(unsigned.inputs, wallets))
        ),
    )


def verify_transaction(
    transaction: Transaction, unspent: Mapping[OutPoint, UnspentOutput]
) -> bool:
    """Check authorization and value against trusted outputs without mutating them."""
    if not isinstance(transaction, Transaction) or not all(
        is_valid_public_key(output.owner_key) for output in transaction.outputs
    ):
        return False
    total_input = 0
    for index, item in enumerate(transaction.inputs):
        previous = unspent.get(item.previous_output)
        if previous is None or not verify(
            previous.owner_key, item.signature, transaction.signing_message(index)
        ):
            return False
        total_input += previous.amount
    return sum(output.amount for output in transaction.outputs) <= total_input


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
