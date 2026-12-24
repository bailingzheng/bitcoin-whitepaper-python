"""Builders for current payment records and valid reward-funded test histories."""

from bitcoin_whitepaper.crypto import Wallet
from bitcoin_whitepaper.network import NetworkBlock, Node
from bitcoin_whitepaper.pow import MAX_TARGET, mine_block
from bitcoin_whitepaper.timestamps import ZERO_HASH
from bitcoin_whitepaper.transactions import (
    BLOCK_SUBSIDY, Coinbase, OutPoint, Transaction, TransactionOutput,
    create_transaction,
)


def make_payment(
    previous: Coinbase | Transaction, owner: Wallet, recipient: bytes,
    *, index: int = 0, fee: int = 0,
) -> Transaction:
    """Build one test payment from a known reward or indexed transaction output."""
    output = previous.outputs[index] if isinstance(previous, Transaction) else previous
    reference = OutPoint(previous.record_id, index)
    return create_transaction(
        (reference,), (TransactionOutput(recipient, output.amount - fee),), (owner,),
        unspent={reference: output},
    )


def make_block(
    coinbase: Coinbase, transactions: tuple[Transaction, ...] = (),
    previous: NetworkBlock | None = None, *, timestamp: int = 0,
    record_ids: tuple[str, ...] | None = None,
) -> NetworkBlock:
    ids = (coinbase.record_id,) + tuple(item.record_id for item in transactions)
    return NetworkBlock(
        mine_block(
            previous.work if previous else None, ids if record_ids is None else record_ids,
            timestamp=timestamp, target=MAX_TARGET, max_attempts=1,
        ),
        transactions, coinbase,
    )


def reward(
    owner_key: bytes, previous: NetworkBlock | None = None, *, amount: int = BLOCK_SUBSIDY,
) -> Coinbase:
    return Coinbase(
        previous.coinbase.height + 1 if previous else 1,
        previous.block_hash if previous else ZERO_HASH, owner_key, amount,
    )


def fund(owner_keys: tuple[bytes, ...]) -> tuple[Node, tuple[NetworkBlock, ...]]:
    node = Node(target=MAX_TARGET)
    for timestamp, key in enumerate(owner_keys):
        node.mine_pending(key, timestamp=timestamp, max_attempts=1)
    return node, node.chain
