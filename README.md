# Bitcoin whitepaper in Python

A small educational implementation built one section at a time, following
[Bitcoin: A Peer-to-Peer Electronic Cash System](https://bitcoin.org/bitcoin.pdf).
The goal is to make the protocol's components runnable and understandable.

Section 1 provides the package, command-line entry points, and learning map.
Section 2 adds signed ownership transfers; Section 3 links timestamped batches.
Section 4 adds bounded local mining; Section 5 connects local peers.
Section 6 adds integer amounts, transaction fees, and miner rewards.
Section 7 adds Merkle commitments and compact inclusion proofs.
Section 8 checks header histories and counts payment confirmations.
Section 9 combines inputs and splits payments into recipients and change.

For a class-by-class explanation, see [docs/classes.md](docs/classes.md).

## Run

Use Python 3.11 or newer. From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m bitcoin_whitepaper
.venv/bin/bitcoin-whitepaper
```

Both commands display the same ordered section map. Use `--help` for usage.
The package uses `cryptography` for secp256k1 signatures through its
[elliptic-curve API](https://cryptography.io/en/latest/hazmat/primitives/asymmetric/ec/).

## Section 2: transactions

Run the local Alice-to-Bob-to-Carol ownership demonstration:

```sh
.venv/bin/python -m bitcoin_whitepaper --section 2
# Equivalent console entry point:
.venv/bin/bitcoin-whitepaper --section 2
```

If upgrading an existing Section 1 environment, first rerun
`.venv/bin/python -m pip install -e .` to install the new signing dependency.

The same operations are available from Python:

```python
from bitcoin_whitepaper.crypto import Wallet
from bitcoin_whitepaper.transactions import (
    OwnershipAnchor,
    create_transfer,
    verify_chain,
)

alice, bob, carol = Wallet(), Wallet(), Wallet()
anchor = OwnershipAnchor("example-coin", alice.public_key)
first = create_transfer(anchor, bob.public_key, alice)
second = create_transfer(first, carol.public_key, bob)
assert verify_chain(anchor, (first, second))
```

The anchor explicitly supplies initial ownership; it does not validate issuance.
Its default amount is 100 example integer units. Since Section 6, every transfer
also has a positive amount: the recipient receives the entire input amount
minus an optional fee, defaulting to zero. `Transfer` has one input and one
recipient; Section 9's `Transaction` adds multiple inputs, outputs, and change.
Amounts are example units, not BTC. Booleans, floats, and nonpositive amounts
are rejected.
Each immutable transfer commits to the record being spent, the recipient's
public key, and the recipient amount using a purpose-tagged canonical JSON
signing message. Its identifier hashes the complete signed record. Public keys
and signatures are bytes; identifiers are lowercase SHA-256 hex strings. Keys
remain in memory and are regenerated for each demo run. The program displays
only public record identifiers.

`create_transfer` requires the sender's wallet. `verify_chain` checks
the entire supplied history from the anchor; `verify_transfer` checks one step
assuming its predecessor is already verified. An empty history only checks the
anchor's key encoding. Malformed field types and references raise `ValueError`
at construction; malformed key encodings and invalid signatures fail verification.

These checks establish authorization and reject amounts exceeding inputs, but
two competing signed histories can both verify. Standalone chain verification
has no spent-coin view; Section 5's nodes add it, and Section 6 adds issuance and
fees. Amount-bearing anchors and transfers use version 2 serialization tags;
their IDs and signatures differ from the earlier amount-free format.

Run the behavioral tests with:

```sh
.venv/bin/python -m unittest discover -s tests -v
```

## Section 3: timestamp server

Run the local demonstration:

```sh
.venv/bin/python -m bitcoin_whitepaper --section 3
.venv/bin/bitcoin-whitepaper --section 3
```

It checks ownership signatures separately, creates two timestamp batches with
fixed example times, retains a published tip hash, and verifies the linked
batches against that hash. It makes no network requests and performs no mining.

Using `anchor`, `first`, and `second` from the Section 2 example above:

```python
from bitcoin_whitepaper.timestamps import (
    create_timestamp_block,
    verify_timestamp_chain,
)

batch1 = create_timestamp_block(
    None, (anchor.record_id, first.record_id), timestamp=1_700_000_000
)
batch2 = create_timestamp_block(
    batch1, (second.record_id,), timestamp=1_700_000_060
)
published_tip = batch2.block_hash  # Model publishing and retaining this separately.
assert verify_timestamp_chain((batch1, batch2), expected_tip=published_tip)
```

Each immutable header commits to the preceding header, the supplied timestamp,
and the ordered record IDs in its batch. The first batch uses an all-zero parent
hash. Empty batches, malformed hashes, mutable containers, and invalid timestamps
raise `ValueError` at construction. A mismatched content commitment, parent link,
or expected tip makes chain verification return `False`; an empty chain also
returns `False`.

The expected tip must come from a separately retained publication or trusted
source. The verifier requires it explicitly; it cannot establish that a source
is trustworthy. The example models publication in memory, without a service.

Links establish record order, not clock accuracy. Timestamps are nonnegative
integer labels supplied by the caller; they are not checked against a real clock
or required to increase. Including an ID does not validate ownership, and these
checks do not choose a history for the network or prevent competing spends.

## Section 4: proof of work

Run the local mining demonstration:

```sh
.venv/bin/python -m bitcoin_whitepaper --section 4
.venv/bin/bitcoin-whitepaper --section 4
```

It mines two linked blocks, displays their nonces and hashes, and checks each
header and the complete chain. Ownership signatures are verified separately.
The demonstration uses a fixed target of `(1 << 248) - 1`, custom JSON header
encoding, and SHA-256. It is independent of the live Bitcoin network.

Using the ownership records from the Section 2 example:

```python
from bitcoin_whitepaper.pow import DEMO_TARGET, mine_block, verify_mined_chain

block1 = mine_block(
    None, (anchor.record_id, first.record_id), timestamp=1_700_000_000
)
block2 = mine_block(block1, (second.record_id,), timestamp=1_700_000_060)
published_tip = block2.block_hash
assert verify_mined_chain(
    (block1, block2), expected_tip=published_tip, expected_target=DEMO_TARGET
)
```

Each work header commits to a Section 3 timestamp header, a nonce, and its declared
target. Parent references use the preceding **mined** hash, including its nonce
and target commitment. The standalone Section 3 format remains unchanged.

`mine_block` tries nonces from zero through `max_attempts - 1`. The default limit
is 100,000 attempts. Exhaustion raises `RuntimeError`; mining does not loosen the
target or retry indefinitely. Invalid parameters raise `ValueError`. Nonces must
be nonnegative integers; targets must be integers from 1 through `2**256 - 1`.
Booleans are rejected for nonces, targets, and attempt limits.

`verify_work` requires the header's declared target to equal its
`expected_target`, then checks that the hash's big-endian integer value is at most
that target. Its default requirement is `DEMO_TARGET`. `verify_mined_chain` also
checks content commitments, parent links, and the required external tip hash.
Invalid verifier targets raise `ValueError`; mismatched work, contents, links,
or tips return `False`. Empty histories return `False`.

The standalone fixed-target verifier does not select a branch or establish peer
agreement. There is no difficulty adjustment. No attack-success calculations or
hardness analysis are included.

## Section 5: network

Run the local peer demonstration:

```sh
.venv/bin/python -m bitcoin_whitepaper --section 5
.venv/bin/bitcoin-whitepaper --section 5
```

Three independent nodes share externally trusted ownership anchors and a fixed
work target. Two peers mine competing transfers, exchange blocks, retain their
first-seen tips on an equal-length tie, and converge when one branch extends.
A third peer misses the broadcasts and then synchronizes.

Using `anchor` and `first` from the Section 2 example:

```python
from bitcoin_whitepaper.network import Node, broadcast_block, broadcast_transfer

mining_peer, other_peer = Node((anchor,)), Node((anchor,))
assert broadcast_transfer(first, (mining_peer, other_peer)) == (True, True)
block = mining_peer.mine_pending(alice.public_key, timestamp=1_700_000_000)
assert broadcast_block(block, (other_peer,)) == (True,)
assert mining_peer.tip == other_peer.tip
assert other_peer.mempool == ()
```

Nodes validate signatures, unspent ownership, amounts, transfer order, body
commitments, parent links, and fixed-target work independently. A pool accepts
dependent transfers in parent-first order and keeps the first valid competing
spend.
Blocks are checked against their own branch, independently of pool preferences.
Invalid blocks leave the chain and pool unchanged. Duplicate deliveries return
`False`; valid newly stored forks return `True`, even when the active tip stays.

Every block uses the node's configured target, so a strictly longer valid branch
also represents more accumulated work. Equal-length ties keep the first-seen
tip and may persist until another block arrives. A reorganization rebuilds the
pool from disconnected transfers and existing pending transfers, retaining valid
dependencies and dropping spends that conflict with the selected chain.

`node.synchronize(peer)` replays all stored branches in parent-first order,
validating each block locally. Pending transfers are not copied. Unknown-parent
blocks are rejected without buffering; synchronize or deliver their parents and
retry. There is no automatic relay, peer discovery, socket transport, or clock
validation. Mining uses the existing bounded search. Since Section 6, every
network block also includes one validated coinbase reward, and mining requires
an explicit miner public key. An empty pool produces a coinbase-only block.
Anchors remain optional external fixtures.
Full branch replay and retaining all valid forks favor clarity over scalability.

## Section 6: incentive

Run the issuance and fee demonstration:

```sh
.venv/bin/python -m bitcoin_whitepaper --section 6
.venv/bin/bitcoin-whitepaper --section 6
```

Two peers start without anchors. One mines a 50-unit reward to Alice, who sends
48 units to Bob with a 2-unit fee. The next block pays its miner a new 50-unit
subsidy plus that fee, and both peers independently validate the history.

```python
from bitcoin_whitepaper.transactions import BLOCK_SUBSIDY

issuing_peer, validating_peer = Node(()), Node(())
initial = issuing_peer.mine_pending(alice.public_key, timestamp=1_700_000_000)
assert broadcast_block(initial, (validating_peer,)) == (True,)
payment = create_transfer(initial.coinbase, bob.public_key, alice, fee=2)
assert payment.amount == BLOCK_SUBSIDY - 2
assert broadcast_transfer(payment, (issuing_peer, validating_peer)) == (True, True)
paid = issuing_peer.mine_pending(carol.public_key, timestamp=1_700_000_060)
assert paid.coinbase.amount == BLOCK_SUBSIDY + 2
assert broadcast_block(paid, (validating_peer,)) == (True,)
assert issuing_peer.chain == validating_peer.chain
```

`create_transfer()` takes a nonnegative integer `fee` smaller than the input
amount. Fees are derived during validation as the input amount minus recipient
amount; they are not a separate trusted field. The helper spends the whole input
to one recipient. Section 9's `create_transaction()` supports sending part of
an input and returning an explicit change output to the sender.

`Coinbase` is an immutable record with `height`, `previous_hash`, `owner_key`,
`amount`, and a computed `record_id`. Its amount is nonnegative. Each
`NetworkBlock` requires a separate `coinbase` field alongside `work` and
`transfers`. Its ordered work commitments must be the coinbase ID first, then
the IDs of the transfer bodies. No network block may omit or duplicate its
coinbase. Standalone Section 3 and Section 4 block formats are unchanged.

Nodes replay each candidate branch to validate reward height and parent, the
recipient key, and a reward cap of 50 units plus that block's valid transfer
fees. Mining claims the full amount; smaller claims, including zero, are valid.
Nodes retain issued coinbase IDs throughout branch validation, including spent
rewards, to reject repeated issuance. Competing branches are checked separately.
Invalid blocks leave node state unchanged. Reorganization removes disconnected
rewards and drops pending spends that no longer have a valid input.

A reward can be spent after its block is accepted, including in the next block,
but not within its own block. The model omits Bitcoin's coinbase maturity delay,
halvings, and monetary schedule. There are no BTC conversion rules or wallet
balance APIs. Block capacity limits and fee-based transaction selection are
also outside the current model: mining still includes all pending transfers.

## Section 7: reclaiming disk space

Run the compact retention demonstration:

```sh
.venv/bin/python -m bitcoin_whitepaper --section 7
.venv/bin/bitcoin-whitepaper --section 7
```

The demo mines a batch of nine ownership records, retains one record, its Merkle
proof, and the mined header, then drops the other records and full batch. It
verifies inclusion using the retained header's content commitment.

```python
from bitcoin_whitepaper.merkle import create_merkle_proof, verify_merkle_proof

# Reuse the mined network block from the Section 5 example.
payment_proof = create_merkle_proof(block.work.record_ids, 1)
retained_header = block.work.header
assert verify_merkle_proof(
    first.record_id,
    payment_proof,
    expected_root=retained_header.timestamp_header.content_hash,
)
```

`MerkleProof` stores a zero-based `leaf_index`, a positive `record_count`, and an
immutable tuple of sibling hashes ordered from leaf to root. Creation requires
a nonempty tuple of lowercase SHA-256 record IDs and a valid integer index.
Booleans are rejected for counts and indices. Malformed construction raises
`ValueError`; verification returns `False` for mismatches, malformed record IDs
or expected roots, and missing or extra siblings. A singleton needs no siblings.
Proofs contain one sibling per tree level rather than every record ID.

The model uses tagged SHA-256 hashes: leaves hash byte `0x00` plus the record
ID's decoded bytes; pairs hash `0x01` plus the two decoded child hashes. Odd
levels duplicate the final hash. The root hashes `0x02`, the ASCII decimal record
count, `:`, and the decoded top hash. The count is part of the commitment.
This is a custom educational encoding, not Bitcoin's Merkle encoding.

Since Section 7, `TimestampHeader.content_hash` contains this count-bound Merkle
root throughout timestamp, mining, and network blocks. Timestamp headers use
the `bitcoin-whitepaper/timestamp-header/v2` serialization tag. Earlier generated
block hashes change; there is no persisted ledger or legacy-format support.

The expected root must come from a separately retained or trusted header.
Inclusion establishes a record's presence in that commitment; authorization,
amount validity, work, and selection of a shared history require their own
checks. Section 8 adds header-chain verification. Full nodes still retain
complete blocks to replay branches and synchronize peers. This section
demonstrates compact proof retention, without full-node pruning or disk storage.

## Section 8: simplified payment verification

Run the demonstration using retained headers and an inclusion proof:

```sh
.venv/bin/python -m bitcoin_whitepaper --section 8
.venv/bin/bitcoin-whitepaper --section 8
```

A local full node issues a reward, confirms a payment, and mines one more block.
The demo retains the headers, payment ID, containing block hash, and Merkle
proof, then discards the node and full block bodies. It verifies the header
chain, reports two confirmations, and rejects a mismatched payment ID.

Using the payment and mined block from the Section 6 example:

```python
from bitcoin_whitepaper.pow import verify_header_chain
from bitcoin_whitepaper.spv import payment_confirmations

headers = tuple(item.work.header for item in issuing_peer.chain)
published_tip = issuing_peer.tip  # Retain separately as the external tip.
proof = create_merkle_proof(paid.work.record_ids, 1)
assert verify_header_chain(headers, expected_tip=published_tip)
assert payment_confirmations(
    payment.record_id,
    proof,
    headers,
    block_hash=paid.block_hash,
    expected_tip=published_tip,
) == 1
```

`verify_header_chain(headers, *, expected_tip, expected_target=DEMO_TARGET)`
accepts an iterable of `WorkHeader` objects. It requires a nonempty chain from
the zero parent, links each header to its predecessor's mined hash, checks every
header's declared target and work, and matches the final hash to `expected_tip`.
Malformed elements or tips, broken links, missing headers, and invalid work or
targets return `False`. Invalid verifier target settings raise `ValueError`.
Full-block verification reuses these checks and also checks body commitments.

`payment_confirmations(record_id, proof, headers, *, block_hash, expected_tip,
expected_target=DEMO_TARGET)` verifies the supplied header chain before checking
the proof against the exact containing header's content commitment. It accepts
streamed headers, retaining them in a tuple for verification and lookup. It
returns zero if the chain, containing block, or inclusion proof fails to verify;
invalid verifier target settings raise `ValueError`.

The containing block counts as one confirmation; each subsequent header adds
one. A payment in the tip has one confirmation. These counts describe the
supplied history; they do not prescribe a threshold for accepting a payment.

The expected tip must come from a separately retained publication or trusted
source. Checking a supplied history does not establish that it is the network's
preferred or latest history. There is no peer discovery or automatic header
branch selection. These APIs do not check signatures, amounts, reward rules,
or whether an included record remains unspent. Full nodes continue validating
complete blocks. The model keeps its custom serialization and fixed target.

## Section 9: combining and splitting value

Run the local demonstration:

```sh
.venv/bin/python -m bitcoin_whitepaper --section 9
.venv/bin/bitcoin-whitepaper --section 9
```

Alice combines two 50-unit rewards, pays Bob 70 units, and returns 28 units to
herself as change. The remaining 2 units are the fee. Bob and Alice then spend
their outputs independently. Two peers validate the payments and miner rewards.

The same operations are available from Python:

```python
from bitcoin_whitepaper.crypto import Wallet
from bitcoin_whitepaper.network import Node, broadcast_block, broadcast_transfer
from bitcoin_whitepaper.transactions import OutPoint, TransactionOutput, create_transaction

alice, bob, miner = Wallet(), Wallet(), Wallet()
node, peer = Node(()), Node(())
first = node.mine_pending(alice.public_key, timestamp=1_700_000_000)
second = node.mine_pending(alice.public_key, timestamp=1_700_000_060)
peer.synchronize(node)
payment = create_transaction(
    (OutPoint(first.coinbase.record_id), OutPoint(second.coinbase.record_id)),
    (TransactionOutput(bob.public_key, 70),
     TransactionOutput(alice.public_key, 28)),
    (alice, alice),
)
assert broadcast_transfer(payment, (node, peer)) == (True, True)
confirmed = node.mine_pending(miner.public_key, timestamp=1_700_000_120)
assert confirmed.coinbase.amount == 52  # Subsidy 50 plus fee 2.
assert broadcast_block(confirmed, (peer,)) == (True,)
change_spend = create_transaction(
    (OutPoint(payment.record_id, 1),),
    (TransactionOutput(miner.public_key, 27),), (alice,),
)
assert broadcast_transfer(change_spend, (node, peer)) == (True, True)
```

`OutPoint(record_id, output_index=0)` identifies a particular output. Existing
anchors, transfers, and coinbase rewards each occupy index zero. A `Transaction`
has nonempty immutable tuples of `TransactionInput` and `TransactionOutput`
records. Outputs contain an owner key and a positive integer amount. Identical
outputs remain distinct through their indexes. Booleans, noninteger amounts or
indexes, duplicate inputs, and malformed containers are rejected.

`create_transaction(inputs, outputs, wallets)` accepts tuples of output
references, explicit outputs, and one signing wallet per input, in the same
order. Different inputs may have different owners. Change is an ordinary output
chosen by the caller; no change or fee is computed by the signing helper. Any
unallocated input value becomes the fee. The helper checks receiving keys and
record structure; ownership and available value require a trusted unspent view
and are checked during verification.

`verify_transaction(transaction, unspent)` accepts a mapping from `OutPoint` to
an existing ownership record or `TransactionOutput`. It returns `False` for
missing references, invalid authorization, invalid receiving keys, or total
output value exceeding input value. It leaves the mapping unchanged. Each
signature commits to all ordered input references, all ordered outputs, and its
input index using purpose-tagged canonical JSON. The transaction ID also commits
to every signature. This custom format is independent of Bitcoin's wire format.

Nodes share one unspent-output view for both `Transfer` and `Transaction`.
`receive_transfer`, `broadcast_transfer`, `mempool`, and `NetworkBlock.transfers`
accept both forms. A legacy transfer implicitly spends output zero; its existing
helper still takes an ownership record. New transactions can consume legacy
records and arbitrary indexed outputs. Neither form can reuse an input already
spent by the other. Legacy signatures and record IDs keep their existing format.

Nodes validate every input before applying a transaction, collect the difference
as the miner fee, and make each output independently spendable. They replay these
rules for pending dependencies, candidate blocks, synchronization, and pool
recovery after a fork. A block includes one Merkle leaf per transaction, so the
existing inclusion and confirmation APIs work with its `record_id` unchanged.
There is no automatic coin selection or wallet balance management.

## Learning order

1. Introduction — project foundation and section map.
2. Transactions — signed ownership transfers.
3. Timestamp Server — linked records.
4. Proof-of-Work — ordinary mining at an easy fixed target.
5. Network — local peers and shared history.
6. Incentive — issuance and fees.
7. Reclaiming Disk Space — compact inclusion records, without full-node pruning.
8. Simplified Payment Verification — headers and inclusion checks.
9. Combining and Splitting Value — multiple inputs, outputs, and change.
10. Privacy — fresh receiving keys.
11. Calculations — excluded; no attack-success calculations or hardness analysis.
12. Conclusion — an integrated local payment demonstration.

Sections 1 through 9 are implemented. All other included sections are planned.

## Model boundaries

The planned model uses custom serialization, an easy fixed work target, a fixed
subsidy, immediate coinbase spending, and in-process message delivery. It is an
educational model, not a Bitcoin-compatible node or a production wallet. Bitcoin
wire formats, script, difficulty adjustment, live networking, and full consensus
rules are outside its scope.

The implementation roadmap is in
[.task/bitcoin-whitepaper/plan.md](.task/bitcoin-whitepaper/plan.md).
