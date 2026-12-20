# Bitcoin whitepaper in Python

A small educational implementation built one section at a time, following
[Bitcoin: A Peer-to-Peer Electronic Cash System](https://bitcoin.org/bitcoin.pdf).
The goal is to make the protocol's components runnable and understandable.

Section 1 provides the package, command-line entry points, and learning map.
Section 2 adds signed ownership transfers; Section 3 links timestamped batches.
Section 4 adds bounded local mining; Section 5 connects local peers.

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
Each immutable transfer commits to the previous record and next owner's public
key using a purpose-tagged canonical JSON signing message. Its identifier hashes
the complete signed record. Public keys and signatures are bytes; identifiers
are lowercase SHA-256 hex strings. Keys remain in memory and are regenerated for
each demo run. The program displays only public record identifiers.

`create_transfer` requires the preceding owner's wallet. `verify_chain` checks
the entire supplied history from the anchor; `verify_transfer` checks one step
assuming its predecessor is already verified. An empty history only checks the
anchor's key encoding. Malformed field types and references raise `ValueError`
at construction; malformed key encodings and invalid signatures fail verification.

These checks establish authorization, not uniqueness: two separately signed
histories can both verify. There is no spent-coin view yet. Issuance, shared
history, and value accounting are introduced in later sections.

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

The fixed-target model has no difficulty adjustment, branch selection, or peer
agreement yet. No attack-success calculations or hardness analysis are included.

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

sender, receiver = Node((anchor,)), Node((anchor,))
assert broadcast_transfer(first, (sender, receiver)) == (True, True)
block = sender.mine_pending(timestamp=1_700_000_000)
assert broadcast_block(block, (receiver,)) == (True,)
assert sender.tip == receiver.tip
assert receiver.mempool == ()
```

Nodes validate signatures, unspent ownership, transfer order, body commitments,
parent links, and fixed-target work independently. A pool accepts dependent
transfers in parent-first order and keeps the first valid competing spend.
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
validation. Mining uses the existing bounded search and requires a nonempty
pool. Anchors remain external fixtures; issuance and fees come in Section 6.
Full branch replay and retaining all valid forks favor clarity over scalability.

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

Sections 1 through 5 are implemented. All other included sections are planned.

## Model boundaries

The planned model uses custom serialization, an easy fixed work target, a fixed
subsidy, immediate coinbase spending, and in-process message delivery. It is an
educational model, not a Bitcoin-compatible node or a production wallet. Bitcoin
wire formats, script, difficulty adjustment, live networking, and full consensus
rules are outside its scope.

The implementation roadmap is in
[.task/bitcoin-whitepaper/plan.md](.task/bitcoin-whitepaper/plan.md).
