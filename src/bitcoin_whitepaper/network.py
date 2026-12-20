"""Section 5: explicitly delivered messages between independent local nodes."""

from collections.abc import Iterable
from dataclasses import dataclass

from .crypto import is_valid_public_key
from .pow import DEMO_TARGET, MAX_TARGET, WorkBlock, mine_block, verify_mined_chain
from .timestamps import ZERO_HASH
from .transactions import OwnershipAnchor, Transfer, verify_transfer


@dataclass(frozen=True)
class NetworkBlock:
    work: WorkBlock
    transfers: tuple[Transfer, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.work, WorkBlock):
            raise ValueError("work must be a WorkBlock")
        if not isinstance(self.transfers, tuple) or not all(
            isinstance(transfer, Transfer) for transfer in self.transfers
        ):
            raise ValueError("transfers must be an immutable tuple of Transfer records")

    @property
    def block_hash(self) -> str:
        return self.work.block_hash


def _apply(
    unspent: dict[str, OwnershipAnchor | Transfer], transfer: Transfer
) -> bool:
    previous = unspent.get(transfer.previous_id)
    if previous is None or not verify_transfer(previous, transfer):
        return False
    del unspent[transfer.previous_id]
    unspent[transfer.record_id] = transfer
    return True


class Node:
    """A fixed-target peer with trusted anchors and first-seen ties.

    Blocks with unknown parents are rejected; use synchronize to replay parents.
    All state is local, and delivery occurs only when a caller requests it.
    """

    def __init__(
        self, anchors: Iterable[OwnershipAnchor], *, target: int = DEMO_TARGET
    ) -> None:
        if type(target) is not int or not 1 <= target <= MAX_TARGET:
            raise ValueError("target must be an integer from 1 through 2**256 - 1")
        self._anchors: dict[str, OwnershipAnchor | Transfer] = {}
        references: set[str] = set()
        for anchor in anchors:
            if not isinstance(anchor, OwnershipAnchor) or not is_valid_public_key(
                anchor.owner_key
            ):
                raise ValueError("anchors must have valid public keys")
            if anchor.coin_reference in references:
                raise ValueError("anchor coin references must be unique")
            references.add(anchor.coin_reference)
            self._anchors[anchor.record_id] = anchor
        self._target = target
        self._blocks: dict[str, NetworkBlock] = {}
        self._chain: tuple[NetworkBlock, ...] = ()
        self._pool: tuple[Transfer, ...] = ()

    @property
    def target(self) -> int:
        return self._target

    @property
    def chain(self) -> tuple[NetworkBlock, ...]:
        return self._chain

    @property
    def tip(self) -> str:
        return self._chain[-1].block_hash if self._chain else ZERO_HASH

    @property
    def mempool(self) -> tuple[Transfer, ...]:
        return self._pool

    def _branch(self, tip: str) -> tuple[NetworkBlock, ...]:
        blocks: list[NetworkBlock] = []
        while tip != ZERO_HASH:
            block = self._blocks[tip]
            blocks.append(block)
            tip = block.work.header.timestamp_header.previous_hash
        return tuple(reversed(blocks))

    def _state(
        self, chain: tuple[NetworkBlock, ...]
    ) -> dict[str, OwnershipAnchor | Transfer] | None:
        unspent = self._anchors.copy()
        for block in chain:
            if block.work.record_ids != tuple(t.record_id for t in block.transfers):
                return None
            for transfer in block.transfers:
                if not _apply(unspent, transfer):
                    return None
        return unspent

    def receive_transfer(self, transfer: Transfer) -> bool:
        """Accept a new authorized spend after the active chain and pool."""
        if not isinstance(transfer, Transfer):
            return False
        unspent = self._state(self._chain)
        assert unspent is not None
        if any(t.record_id == transfer.record_id for t in self._pool):
            return False
        for pending in self._pool:
            if not _apply(unspent, pending):
                raise RuntimeError("invalid internal transfer pool")
        if not _apply(unspent, transfer):
            return False
        self._pool += (transfer,)
        return True

    def receive_block(self, block: NetworkBlock) -> bool:
        """Validate atomically; store valid forks and select strictly longer ones."""
        if not isinstance(block, NetworkBlock) or block.block_hash in self._blocks:
            return False
        parent = block.work.header.timestamp_header.previous_hash
        if parent != ZERO_HASH and parent not in self._blocks:
            return False
        branch = self._branch(parent) + (block,)
        if not verify_mined_chain(
            (item.work for item in branch),
            expected_tip=block.block_hash,
            expected_target=self.target,
        ):
            return False
        unspent = self._state(branch)
        if unspent is None:
            return False
        self._blocks[block.block_hash] = block
        if len(branch) > len(self._chain):
            candidates = [t for old in self._chain for t in old.transfers]
            candidates.extend(self._pool)
            confirmed = {t.record_id for item in branch for t in item.transfers}
            remaining = {t.record_id: t for t in candidates if t.record_id not in confirmed}
            pool: list[Transfer] = []
            # A recovered parent may follow its child in the candidate list.
            while remaining:
                accepted: list[Transfer] = []
                for transfer in remaining.values():
                    if _apply(unspent, transfer):
                        accepted.append(transfer)
                if not accepted:
                    break
                pool.extend(accepted)
                for transfer in accepted:
                    del remaining[transfer.record_id]
            self._chain = branch
            self._pool = tuple(pool)
        return True

    def mine_pending(
        self, *, timestamp: int, max_attempts: int = 100_000
    ) -> NetworkBlock:
        """Mine the ordered pool and accept locally; broadcasting is explicit."""
        if not self._pool:
            raise ValueError("cannot mine an empty transfer pool")
        work = mine_block(
            self._chain[-1].work if self._chain else None,
            tuple(t.record_id for t in self._pool),
            timestamp=timestamp,
            target=self.target,
            max_attempts=max_attempts,
        )
        block = NetworkBlock(work, self._pool)
        if not self.receive_block(block):
            raise RuntimeError("locally mined block failed validation")
        return block

    def synchronize(self, peer: "Node") -> None:
        """Replay a peer's stored branches, parent first; omit pending transfers."""
        for block in tuple(peer._blocks.values()):
            self.receive_block(block)


def broadcast_transfer(transfer: Transfer, peers: Iterable[Node]) -> tuple[bool, ...]:
    return tuple(peer.receive_transfer(transfer) for peer in peers)


def broadcast_block(block: NetworkBlock, peers: Iterable[Node]) -> tuple[bool, ...]:
    return tuple(peer.receive_block(block) for peer in peers)
