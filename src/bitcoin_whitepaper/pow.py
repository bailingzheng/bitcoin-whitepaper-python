"""Section 4: ordinary bounded nonce mining and fixed-target verification."""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass, replace

from .merkle import _is_hash, merkle_root
from .timestamps import (
    ZERO_HASH,
    TimestampBlock,
    TimestampHeader,
    create_timestamp_block,
)


MAX_TARGET = (1 << 256) - 1
DEMO_TARGET = (1 << 248) - 1


def _validate_target(target: int) -> None:
    if type(target) is not int or not 1 <= target <= MAX_TARGET:
        raise ValueError("target must be an integer from 1 through 2**256 - 1")


@dataclass(frozen=True)
class WorkHeader:
    timestamp_header: TimestampHeader
    nonce: int
    target: int

    def __post_init__(self) -> None:
        if not isinstance(self.timestamp_header, TimestampHeader):
            raise ValueError("timestamp_header must be a TimestampHeader")
        if type(self.nonce) is not int or self.nonce < 0:
            raise ValueError("nonce must be a nonnegative integer")
        _validate_target(self.target)

    @property
    def block_hash(self) -> str:
        payload = {
            "purpose": "bitcoin-whitepaper/proof-of-work/v1",
            "timestamp_header_hash": self.timestamp_header.block_hash,
            "nonce": self.nonce,
            "target": self.target,
        }
        encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class WorkBlock:
    header: WorkHeader
    record_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.header, WorkHeader):
            raise ValueError("header must be a WorkHeader")
        TimestampBlock(self.header.timestamp_header, self.record_ids)

    @property
    def block_hash(self) -> str:
        return self.header.block_hash


def verify_work(header: WorkHeader, *, expected_target: int = DEMO_TARGET) -> bool:
    """Check the declared target and hash against the verifier's requirement."""
    _validate_target(expected_target)
    return (
        header.target == expected_target
        and int(header.block_hash, 16) <= expected_target
    )


def mine_block(
    previous: WorkBlock | None,
    record_ids: tuple[str, ...],
    *,
    timestamp: int,
    target: int = DEMO_TARGET,
    max_attempts: int = 100_000,
) -> WorkBlock:
    """Try nonces 0 through max_attempts - 1 without changing the target."""
    _validate_target(target)
    if type(max_attempts) is not int or max_attempts <= 0:
        raise ValueError("max_attempts must be a positive integer")
    batch = create_timestamp_block(None, record_ids, timestamp=timestamp)
    timestamp_header = replace(
        batch.header,
        previous_hash=previous.block_hash if previous is not None else ZERO_HASH,
    )
    for nonce in range(max_attempts):
        header = WorkHeader(timestamp_header, nonce, target)
        if verify_work(header, expected_target=target):
            return WorkBlock(header, record_ids)
    raise RuntimeError(f"no proof of work found in {max_attempts} attempts")


def verify_header_chain(
    headers: Iterable[WorkHeader],
    *,
    expected_tip: str,
    expected_target: int = DEMO_TARGET,
) -> bool:
    """Verify links and fixed-target work against an external tip, without bodies."""
    _validate_target(expected_target)
    if not _is_hash(expected_tip):
        return False
    previous_hash = ZERO_HASH
    found_header = False
    for header in headers:
        if not isinstance(header, WorkHeader):
            return False
        if header.timestamp_header.previous_hash != previous_hash:
            return False
        if not verify_work(header, expected_target=expected_target):
            return False
        previous_hash = header.block_hash
        found_header = True
    return found_header and previous_hash == expected_tip


def verify_mined_chain(
    blocks: Iterable[WorkBlock],
    *,
    expected_tip: str,
    expected_target: int = DEMO_TARGET,
) -> bool:
    """Verify content, links, work, and the external tip; do not select a history."""
    _validate_target(expected_target)
    if not _is_hash(expected_tip):
        return False
    headers: list[WorkHeader] = []
    for block in blocks:
        if not isinstance(block, WorkBlock):
            return False
        if block.header.timestamp_header.content_hash != merkle_root(block.record_ids):
            return False
        headers.append(block.header)
    return verify_header_chain(
        headers, expected_tip=expected_tip, expected_target=expected_target
    )
