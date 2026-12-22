"""Section 8: payment inclusion and confirmations using retained headers."""

from collections.abc import Iterable

from .merkle import MerkleProof, verify_merkle_proof
from .pow import DEMO_TARGET, WorkHeader, verify_header_chain


def payment_confirmations(
    record_id: str,
    proof: MerkleProof,
    headers: Iterable[WorkHeader],
    *,
    block_hash: str,
    expected_tip: str,
    expected_target: int = DEMO_TARGET,
) -> int:
    """Count inclusion through the supplied tip; return zero on failed verification.

    The caller supplies a separately retained or trusted tip. This checks neither
    transaction validity nor whether the record remains unspent, and does not
    select a network history. Invalid target settings raise ValueError.
    """
    history = tuple(headers)
    if not verify_header_chain(
        history, expected_tip=expected_tip, expected_target=expected_target
    ):
        return 0
    for index, header in enumerate(history):
        if header.block_hash == block_hash:
            if verify_merkle_proof(
                record_id, proof,
                expected_root=header.timestamp_header.content_hash,
            ):
                return len(history) - index
            return 0
    return 0
