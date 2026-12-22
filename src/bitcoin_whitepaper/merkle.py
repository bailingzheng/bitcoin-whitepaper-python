"""Section 7: ordered Merkle commitments and compact inclusion proofs."""

import hashlib
import re
from dataclasses import dataclass


def _is_hash(value: str) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _validate_records(record_ids: tuple[str, ...]) -> None:
    if not isinstance(record_ids, tuple) or not record_ids:
        raise ValueError("record_ids must be a nonempty immutable tuple")
    if not all(_is_hash(record_id) for record_id in record_ids):
        raise ValueError("record IDs must be lowercase SHA-256 hex digests")


def _leaf(record_id: str) -> str:
    return hashlib.sha256(b"\x00" + bytes.fromhex(record_id)).hexdigest()


def _pair(left: str, right: str) -> str:
    return hashlib.sha256(
        b"\x01" + bytes.fromhex(left) + bytes.fromhex(right)
    ).hexdigest()


def _root(top: str, record_count: int) -> str:
    return hashlib.sha256(
        b"\x02" + str(record_count).encode("ascii") + b":" + bytes.fromhex(top)
    ).hexdigest()


def _next_level(level: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(
        _pair(level[i], level[min(i + 1, len(level) - 1)])
        for i in range(0, len(level), 2)
    )


@dataclass(frozen=True)
class MerkleProof:
    leaf_index: int
    record_count: int
    siblings: tuple[str, ...]

    def __post_init__(self) -> None:
        if type(self.record_count) is not int or self.record_count <= 0:
            raise ValueError("record_count must be a positive integer")
        if type(self.leaf_index) is not int or not 0 <= self.leaf_index < self.record_count:
            raise ValueError("leaf_index must be an integer within the batch")
        if not isinstance(self.siblings, tuple) or not all(
            _is_hash(sibling) for sibling in self.siblings
        ):
            raise ValueError("siblings must be an immutable tuple of SHA-256 hex digests")


def merkle_root(record_ids: tuple[str, ...]) -> str:
    """Commit to the ordered IDs and their count using tagged SHA-256 hashes."""
    _validate_records(record_ids)
    level = tuple(_leaf(record_id) for record_id in record_ids)
    while len(level) != 1:
        level = _next_level(level)
    return _root(level[0], len(record_ids))


def create_merkle_proof(record_ids: tuple[str, ...], leaf_index: int) -> MerkleProof:
    """Retain one sibling per level, duplicating a final unpaired hash."""
    _validate_records(record_ids)
    if type(leaf_index) is not int or not 0 <= leaf_index < len(record_ids):
        raise ValueError("leaf_index must be an integer within the batch")
    level = tuple(_leaf(record_id) for record_id in record_ids)
    index = leaf_index
    siblings: list[str] = []
    while len(level) > 1:
        siblings.append(level[min(index ^ 1, len(level) - 1)])
        level = _next_level(level)
        index //= 2
    return MerkleProof(leaf_index, len(record_ids), tuple(siblings))


def verify_merkle_proof(
    record_id: str, proof: MerkleProof, *, expected_root: str
) -> bool:
    """Check inclusion only; the caller supplies a separately trusted commitment."""
    if not _is_hash(record_id) or not _is_hash(expected_root):
        return False
    if not isinstance(proof, MerkleProof):
        return False
    if len(proof.siblings) != (proof.record_count - 1).bit_length():
        return False
    current = _leaf(record_id)
    index, width = proof.leaf_index, proof.record_count
    for sibling in proof.siblings:
        if index == width - 1 and width % 2 and sibling != current:
            return False
        current = _pair(sibling, current) if index % 2 else _pair(current, sibling)
        index //= 2
        width = (width + 1) // 2
    return _root(current, proof.record_count) == expected_root
