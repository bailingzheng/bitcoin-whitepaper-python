# Bitcoin whitepaper in Python

A small educational implementation following
[Bitcoin: A Peer-to-Peer Electronic Cash System](https://bitcoin.org/bitcoin.pdf).
Wallets manage multiple signing keys, transactions combine and split value, and
local peers independently validate mined blocks and select a shared history.

The code evolves as concepts are added. This checkout presents the current
model. Earlier implementations are available through Git commits.
For the current classes, see [docs/classes.md](docs/classes.md).

## Model boundaries

The model uses custom JSON serialization, SHA-256, an easy fixed mining target,
a fixed 50-unit subsidy, immediate spending of accepted rewards, and explicit
message delivery between in-process peers. Amounts are integer example units.
It is an educational model, not a Bitcoin-compatible node or production wallet.

Bitcoin wire formats, script, difficulty adjustment, live networking, persistent
wallets, seed derivation, automatic coin selection, and full consensus rules are
outside its scope. Keys remain in memory. Fresh keys reduce direct key reuse;
amounts, transaction grouping, and input links remain public.

Merkle proofs demonstrate compact inclusion records; full nodes still retain
complete blocks. Header verification requires a separately retained or trusted
tip and does not select a network history. Attack-success calculations and
cryptographic hardness analysis are excluded.

## Learning order

1. Introduction — project foundation.
2. Transactions — ownership signatures.
3. Timestamp Server — ordered record commitments and linked headers.
4. Proof-of-Work — bounded mining at a fixed target.
5. Network — local peers, forks, and synchronization.
6. Incentive — issuance and fees.
7. Reclaiming Disk Space — compact proofs, without full-node pruning.
8. Simplified Payment Verification — headers and inclusion checks.
9. Combining and Splitting Value — multiple inputs, outputs, and change.
10. Privacy — fresh receiving and change keys within each wallet.
11. Calculations — excluded; no attack-success or hardness analysis.
12. Conclusion — planned integrated example.

The implementation covers Sections 1–10. The roadmap is in
[.task/bitcoin-whitepaper/plan.md](.task/bitcoin-whitepaper/plan.md).

## Run and test

Use Python 3.11 or newer. From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m bitcoin_whitepaper
# Equivalent console entry point:
.venv/bin/bitcoin-whitepaper
.venv/bin/bitcoin-whitepaper --help
.venv/bin/python -m unittest discover -s tests -v
```

Both entry points run the same payment demonstration. Alice receives a 50-unit
reward and pays Bob twice using fresh receiving and change keys. Bob combines
his 20-unit and 10-unit outputs into a 29-unit payment with a 1-unit fee. His
single wallet selects the distinct key needed for each input. Two peers
independently validate the rewards and payments and agree on history.

Signing uses `cryptography`'s library-backed secp256k1 implementation:
[elliptic-curve API](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ec/).
Private keys are never printed or exported by the wallet API.

## Create and confirm a payment

```python
from bitcoin_whitepaper.crypto import Wallet
from bitcoin_whitepaper.network import Node, broadcast_block, broadcast_transaction
from bitcoin_whitepaper.transactions import (
    OutPoint, TransactionOutput, create_transaction,
)

alice, bob, miner = Wallet(), Wallet(), Wallet()
alice_key = alice.new_receiving_key()
bob_key = bob.new_receiving_key()
node, peer = Node(), Node()
funding = node.mine_pending(alice_key, timestamp=1_700_000_000)
assert broadcast_block(funding, (peer,)) == (True,)
reference = OutPoint(funding.coinbase.record_id)
payment = create_transaction(
    (reference,),
    (TransactionOutput(bob_key, 20),
     TransactionOutput(alice.new_receiving_key(), 29)),
    (alice,), unspent={reference: funding.coinbase},
)
assert broadcast_transaction(payment, (node, peer)) == (True, True)
paid = node.mine_pending(miner.new_receiving_key(), timestamp=1_700_000_060)
assert paid.coinbase.amount == 51  # Subsidy 50 plus fee 1.
assert broadcast_block(paid, (peer,)) == (True,)
assert node.chain == peer.chain
```

`Wallet()` starts empty. `new_receiving_key()` retains a key pair and returns
its compressed public key. Use fresh keys for receiving and change. All retained
keys remain available to `sign(message, public_key=key)`.

`create_transaction(inputs, outputs, wallets, *, unspent)` requires explicit
output references, outputs, one wallet per input, and a mapping of the referenced
outputs. It selects each signing key using the previous output's owner key.
Repeated wallets can sign different inputs with different keys; distinct owners
can also collaborate. Missing references and unknown signing keys raise
`ValueError`. Nodes still check the supplied transaction against their own state.

Outputs must have positive integer amounts and valid receiving keys. Duplicate
inputs, inflation, invalid signatures, missing outputs, and competing spends
are rejected. Change is an ordinary output supplied by the caller. Any input
value not assigned to outputs becomes a fee. Zero fees are valid.
No helper automatically computes change or selects which coins to spend.

## Node and reward rules

Nodes start without funds. Every accepted block has one `Coinbase` reward,
committed before its transactions. A reward may claim at most 50 units plus the
block's valid transaction fees; smaller or zero rewards are accepted. It becomes
spendable after its block is accepted, without a maturity delay.

A coinbase creates output zero. A transaction creates one output for each
position in its output tuple. `OutPoint(record_id, output_index=0)` identifies
one output, including when several outputs have identical owners and amounts.
`verify_transaction(transaction, unspent)` checks authorization and value against
a trusted output view without modifying it.

Nodes accept ordered dependencies in the pool and within a block. They validate
blocks independently of pending-pool preferences. Rejected transactions and
blocks leave the selected chain and pool unchanged. Blocks with unknown parents
are rejected; deliver parents first or call `node.synchronize(peer)`.

All accepted blocks must satisfy the configured target. A node selects a
strictly longer valid branch and retains its first-seen tip on equal-length
ties. Reorganization rebuilds the pool, restoring eligible disconnected payments
and dependencies and dropping conflicts. Synchronization replays stored branches
through local validation and does not copy pending transactions.

## Verify payment inclusion

```python
from bitcoin_whitepaper.merkle import create_merkle_proof
from bitcoin_whitepaper.spv import payment_confirmations

headers = tuple(block.work.header for block in node.chain)
published_tip = node.tip  # Retain separately as the external trust input.
proof = create_merkle_proof(paid.work.record_ids, 1)
assert payment_confirmations(
    payment.record_id, proof, headers,
    block_hash=paid.block_hash, expected_tip=published_tip,
) == 1
```

`verify_header_chain()` checks a complete supplied header history from the zero
parent, fixed-target work, parent links, and the external tip.
`payment_confirmations()` also verifies a Merkle proof against the exact
containing header. The containing block counts as one confirmation; each later
header adds one. Invalid histories, absent containing blocks, or invalid proofs
return zero; invalid target settings raise `ValueError`.

Proofs commit to ordered IDs and record count. Leaves hash `0x00 || record_id`,
pairs hash `0x01 || left || right`, and the root hashes
`0x02 || ASCII(count) || ':' || top_hash`. IDs and hashes use raw digest bytes
inside tree hashing. Odd levels duplicate their final hash. Proofs retain one
sibling hash per level; a singleton needs none.

Inclusion does not verify signatures, values, rewards, or whether an output
remains unspent. Full nodes check those rules using complete block bodies.
Fresh keys do not hide input links. Combining inputs can suggest common control,
but that is a heuristic: different owners can jointly authorize a transaction.

## Read an earlier implementation

Find the relevant section commit and open it in a separate worktree:

```sh
git log --oneline --reverse
git worktree add --detach ../bitcoin-section9 f8317c0
```

Follow the README in that checkout. A commit is already a complete snapshot;
a tag is optional. The current checkout supports its current APIs and commands.
