"""Timestamp headers nested within mined headers."""

import hashlib
import json
from dataclasses import dataclass

from .merkle import _is_hash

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
