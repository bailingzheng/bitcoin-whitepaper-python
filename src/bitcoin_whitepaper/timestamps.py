"""Section 3: timestamped batches verified against a published tip hash."""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass

from .merkle import _is_hash, _validate_records, merkle_root

ZERO_HASH = "0" * 64


def _hash_payload(payload: dict[str, object]) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class TimestampHeader:
    previous_hash: str
    timestamp: int
    content_hash: str

    def __post_init__(self) -> None:
        if not _is_hash(self.previous_hash) or not _is_hash(self.content_hash):
            raise ValueError("header hashes must be lowercase SHA-256 hex digests")
        if type(self.timestamp) is not int or self.timestamp < 0:
            raise ValueError("timestamp must be a nonnegative integer")

    @property
    def block_hash(self) -> str:
        return _hash_payload(
            {
                "purpose": "bitcoin-whitepaper/timestamp-header/v2",
                "previous_hash": self.previous_hash,
                "timestamp": self.timestamp,
                "content_hash": self.content_hash,
            }
        )


@dataclass(frozen=True)
class TimestampBlock:
    header: TimestampHeader
    record_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.header, TimestampHeader):
            raise ValueError("header must be a TimestampHeader")
        _validate_records(self.record_ids)

    @property
    def block_hash(self) -> str:
        return self.header.block_hash


def create_timestamp_block(
    previous: TimestampBlock | None,
    record_ids: tuple[str, ...],
    *,
    timestamp: int,
) -> TimestampBlock:
    """Commit to a batch and its predecessor without validating ownership."""
    _validate_records(record_ids)
    header = TimestampHeader(
        previous.block_hash if previous is not None else ZERO_HASH,
        timestamp,
        merkle_root(record_ids),
    )
    return TimestampBlock(header, record_ids)


def verify_timestamp_chain(
    blocks: Iterable[TimestampBlock], *, expected_tip: str
) -> bool:
    """Check a complete history against an external tip, not a clock or consensus."""
    if not _is_hash(expected_tip):
        return False
    previous_hash = ZERO_HASH
    found_block = False
    for block in blocks:
        if block.header.previous_hash != previous_hash:
            return False
        if block.header.content_hash != merkle_root(block.record_ids):
            return False
        previous_hash = block.block_hash
        found_block = True
    return found_block and previous_hash == expected_tip
