"""Local peers, branch selection, rewards, and independently spendable outputs."""

from collections.abc import Iterable
from dataclasses import dataclass

from .crypto import is_valid_public_key
from .pow import DEMO_TARGET, MAX_TARGET, WorkBlock, mine_block, verify_mined_chain
from .timestamps import ZERO_HASH
from .transactions import (
    BLOCK_SUBSIDY,
    Coinbase,
    OutPoint,
    Transaction,
    UnspentOutput,
    verify_transaction,
)


@dataclass(frozen=True)
class NetworkBlock:
    work: WorkBlock
    transactions: tuple[Transaction, ...]
    coinbase: Coinbase

    def __post_init__(self) -> None:
        if not isinstance(self.work, WorkBlock):
            raise ValueError("work must be a WorkBlock")
        if not isinstance(self.coinbase, Coinbase):
            raise ValueError("coinbase must be a Coinbase")
        if not isinstance(self.transactions, tuple) or not all(
            isinstance(transaction, Transaction) for transaction in self.transactions
        ):
            raise ValueError("transactions must be an immutable tuple of Transaction records")

    @property
    def block_hash(self) -> str:
        return self.work.block_hash


def _apply(
    unspent: dict[OutPoint, UnspentOutput], transaction: Transaction
) -> int | None:
    """Apply an authorized spend and return its fee, or None on rejection."""
    if not verify_transaction(transaction, unspent):
        return None
    fee = sum(unspent[item.previous_output].amount for item in transaction.inputs)
    fee -= sum(output.amount for output in transaction.outputs)
    record_id = transaction.record_id
    for item in transaction.inputs:
        del unspent[item.previous_output]
    for index, output in enumerate(transaction.outputs):
        unspent[OutPoint(record_id, index)] = output
    return fee


class Node:
    """A fixed-target peer funded by validated rewards, with first-seen ties.

    Blocks with unknown parents are rejected; use synchronize to replay parents.
    All state is local, and delivery occurs only when a caller requests it.
    """

    def __init__(self, *, target: int = DEMO_TARGET) -> None:
        if type(target) is not int or not 1 <= target <= MAX_TARGET:
            raise ValueError("target must be an integer from 1 through 2**256 - 1")
        self._target = target
        self._blocks: dict[str, NetworkBlock] = {}
        self._chain: tuple[NetworkBlock, ...] = ()
        self._pool: tuple[Transaction, ...] = ()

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
    def mempool(self) -> tuple[Transaction, ...]:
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
    ) -> dict[OutPoint, UnspentOutput] | None:
        unspent: dict[OutPoint, UnspentOutput] = {}
        issued: set[str] = set()
        previous_hash = ZERO_HASH
        for height, block in enumerate(chain, start=1):
            coinbase = block.coinbase
            expected_ids = (coinbase.record_id,) + tuple(
                t.record_id for t in block.transactions
            )
            if block.work.record_ids != expected_ids:
                return None
            fees = 0
            for transaction in block.transactions:
                fee = _apply(unspent, transaction)
                if fee is None:
                    return None
                fees += fee
            if (
                coinbase.record_id in issued
                or coinbase.height != height
                or coinbase.previous_hash != previous_hash
                or not is_valid_public_key(coinbase.owner_key)
                or coinbase.amount > BLOCK_SUBSIDY + fees
            ):
                return None
            issued.add(coinbase.record_id)
            # Rewards enter the state after this block's transactions, so they
            # become spendable in later blocks without a maturity delay.
            unspent[OutPoint(coinbase.record_id)] = coinbase
            previous_hash = block.block_hash
        return unspent

    def receive_transaction(self, transaction: Transaction) -> bool:
        """Accept a new authorized spend after the active chain and pool."""
        if not isinstance(transaction, Transaction):
            return False
        unspent = self._state(self._chain)
        assert unspent is not None
        if any(t.record_id == transaction.record_id for t in self._pool):
            return False
        for pending in self._pool:
            if _apply(unspent, pending) is None:
                raise RuntimeError("invalid internal transaction pool")
        if _apply(unspent, transaction) is None:
            return False
        self._pool += (transaction,)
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
            candidates = [t for old in self._chain for t in old.transactions]
            candidates.extend(self._pool)
            confirmed = {t.record_id for item in branch for t in item.transactions}
            remaining = {t.record_id: t for t in candidates if t.record_id not in confirmed}
            pool: list[Transaction] = []
            # A recovered parent may follow its child in the candidate list.
            while remaining:
                accepted: list[Transaction] = []
                for transaction in remaining.values():
                    if _apply(unspent, transaction) is not None:
                        accepted.append(transaction)
                if not accepted:
                    break
                pool.extend(accepted)
                for transaction in accepted:
                    del remaining[transaction.record_id]
            self._chain = branch
            self._pool = tuple(pool)
        return True

    def mine_pending(
        self, miner_key: bytes, *, timestamp: int, max_attempts: int = 100_000
    ) -> NetworkBlock:
        """Mine the pool plus its reward; an empty pool yields only the reward."""
        if not is_valid_public_key(miner_key):
            raise ValueError("miner_key must be a compressed secp256k1 public key")
        unspent = self._state(self._chain)
        assert unspent is not None
        fees = 0
        for transaction in self._pool:
            fee = _apply(unspent, transaction)
            if fee is None:
                raise RuntimeError("invalid internal transaction pool")
            fees += fee
        coinbase = Coinbase(
            len(self._chain) + 1, self.tip, miner_key, BLOCK_SUBSIDY + fees
        )
        work = mine_block(
            self._chain[-1].work if self._chain else None,
            (coinbase.record_id,) + tuple(t.record_id for t in self._pool),
            timestamp=timestamp,
            target=self.target,
            max_attempts=max_attempts,
        )
        block = NetworkBlock(work, self._pool, coinbase)
        if not self.receive_block(block):
            raise RuntimeError("locally mined block failed validation")
        return block

    def synchronize(self, peer: "Node") -> None:
        """Replay a peer's stored branches, parent first; omit pending transactions."""
        for block in tuple(peer._blocks.values()):
            self.receive_block(block)


def broadcast_transaction(transaction: Transaction, peers: Iterable[Node]) -> tuple[bool, ...]:
    return tuple(peer.receive_transaction(transaction) for peer in peers)


def broadcast_block(block: NetworkBlock, peers: Iterable[Node]) -> tuple[bool, ...]:
    return tuple(peer.receive_block(block) for peer in peers)
