"""Signed ownership records, integer amounts, and block reward records."""

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace

from .crypto import Wallet, is_valid_public_key, verify


BLOCK_SUBSIDY = 50


def _encode(payload: Mapping[str, object]) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()


def _validate_amount(amount: int, *, allow_zero: bool = False) -> None:
    minimum = 0 if allow_zero else 1
    if type(amount) is not int or amount < minimum:
        raise ValueError(f"amount must be an integer of at least {minimum}")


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


@dataclass(frozen=True)
class OutPoint:
    """Identify one independently spendable output by creating record and index."""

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


UnspentOutput = Coinbase | TransactionOutput


def create_transaction(
    inputs: tuple[OutPoint, ...],
    outputs: tuple[TransactionOutput, ...],
    wallets: tuple[Wallet, ...],
    *,
    unspent: Mapping[OutPoint, UnspentOutput],
) -> Transaction:
    """Sign each input with its wallet's key matching the referenced owner.

    Missing references and wallets lacking the required key raise ValueError.
    The caller supplies the output view; nodes still establish availability,
    ownership, and value against their selected history. Include change in
    outputs explicitly; any unallocated input value becomes the fee.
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
    if not isinstance(unspent, Mapping):
        raise ValueError("unspent must map output references to trusted outputs")
    signing_keys: list[bytes] = []
    for reference in inputs:
        previous = unspent.get(reference)
        if previous is None:
            raise ValueError("input reference is missing from the supplied output view")
        signing_keys.append(previous.owner_key)
    return replace(
        unsigned,
        inputs=tuple(
            replace(
                item,
                signature=wallet.sign(
                    unsigned.signing_message(index), public_key=public_key
                ),
            )
            for index, (item, wallet, public_key) in enumerate(
                zip(unsigned.inputs, wallets, signing_keys)
            )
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
