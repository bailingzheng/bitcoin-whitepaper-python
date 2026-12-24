# Classes and how they interact

This guide covers the fifteen application classes and lightweight verification
functions implemented in Sections 1–9.
Read the Python examples in order; later examples reuse earlier variables.

Class lifecycle notes identify the section that supersedes an earlier teaching
model and link to its replacement. **Deprecated by Section X** means prefer the
replacement for later examples. Earlier examples and compatibility support
remain available; these documentation labels add no runtime warnings.

The model has three parts: wallets authorize transfers, blocks retain hashes
that identify their records, and nodes independently validate and select a
shared history.

When this guide says a header **commits to** records, it means the header
contains a hash derived from their ordered IDs. Nodes recompute the hash to
check that the supplied records and their order match the header. The commitment
does not establish valid ownership or amounts; those require separate checks.

An **ownership record** is an `OwnershipAnchor`, a `Transfer`, or a `Coinbase`.
The code uses `OwnershipRecord` as a type alias for that union. Each record
identifies who can spend an amount. A **sender** signs a transfer spending that
record; a **recipient** receives control when the transfer is accepted in a
history. A block's **parent** is the block referenced by its parent hash.
Peers are nodes that exchange messages; their roles are separate from the
sender and recipient of a payment.

Amounts are integer example units. A `Transfer` spends one entire input record
and creates one recipient record; the difference is its fee. Section 9's
`Transaction` combines inputs and splits value into recipients and explicit
change. A wallet holds a signing key; the node's selected history determines
which outputs remain unspent.

## Index

- [Reading the types](#reading-the-types)
- [Wallet](#wallet-authorize-a-transfer)
- [OwnershipAnchor](#ownershipanchor-establish-the-initial-owner)
- [Transfer](#transfer-send-a-coin-to-a-recipient)
- [Coinbase](#coinbase-issue-a-blocks-miner-reward)
- [TimestampHeader](#timestampheader-commit-to-order-and-batch-contents)
- [TimestampBlock](#timestampblock-retain-the-header-and-its-record-ids)
- [WorkHeader](#workheader-add-proof-of-work-to-the-timestamp-header)
- [WorkBlock](#workblock-retain-a-mined-header-and-its-record-ids)
- [NetworkBlock](#networkblock-carry-the-transfers-peers-need-to-validate)
- [Node](#node-maintain-one-peers-view-of-ownership-and-history)
- [OutPoint](#outpoint-identify-one-spendable-output)
- [TransactionInput](#transactioninput-authorize-spending-an-output)
- [TransactionOutput](#transactionoutput-assign-value-to-a-recipient)
- [Transaction](#transaction-combine-inputs-and-split-outputs)
- [MerkleProof](#merkleproof-retain-one-records-inclusion-path)
- [Simplified payment verification](#simplified-payment-verification-connect-a-proof-to-a-header-history)

## Reading the types

- `bytes` holds public keys, signatures, or encoded messages.
- `str` holds text or a lowercase SHA-256 hex identifier, depending on the field.
- `tuple[T, ...]` is an immutable ordered collection of objects of type `T`.
  Individual classes may require it to be nonempty.
- `dict[K, V]` maps keys of type `K` to values of type `V`.
- `A | B` means either type is allowed; `None` means no result or object.
- A leading underscore marks an internal member by convention.

`record_id` and `block_hash` are computed properties. They are derived from
record contents rather than stored as independently editable fields.

All records are frozen dataclasses. Their generated constructors take the
declared fields, and `__post_init__()` performs structural validation. Successful
construction does not necessarily establish valid signatures, commitments, or
work; the relevant verification functions and nodes perform those checks.
`Wallet` and `Node` have explicit constructors and maintain state.

## Wallet: authorize a transfer

`Wallet` holds a signing key and exposes its corresponding public key. If Alice
owns a record, her wallet can sign a transfer giving the recipient control.

Source: [src/bitcoin_whitepaper/crypto.py](../src/bitcoin_whitepaper/crypto.py).

| Member | Type | Description |
| --- | --- | --- |
| `_key` | `ec.EllipticCurvePrivateKey` | Private signing key. |
| `public_key` | `bytes` | Computed compressed public key. |

- `Wallet()` generates a fresh key in memory.
- `sign(message: bytes) -> bytes` returns a signature using the library.

```python
from bitcoin_whitepaper.crypto import Wallet

alice, bob, carol = Wallet(), Wallet(), Wallet()
```

Public keys identify owners in records. The wallet's private key stays inside
the wallet. Keys are not saved to disk by this implementation.

## OwnershipAnchor: establish the initial owner

**Status: optional fixture since Section 6.** Issuance examples use validated
[Coinbase](#coinbase-issue-a-blocks-miner-reward) rewards. Anchors remain supported
as trusted initial ownership for tests and earlier examples.

Every transfer references an ownership record being spent. `OwnershipAnchor`
supplies the starting point: who owns an example coin before its first transfer.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

| Member | Type | Description |
| --- | --- | --- |
| `coin_reference` | `str` | Label identifying the example coin. |
| `owner_key` | `bytes` | Initial owner's public key. |
| `amount` | `int` | Positive initial amount; defaults to 100 example units. |
| `record_id` | `str` | Computed hash identifying this anchor. |

The constructor checks that the coin reference is nonempty, the owner key is
immutable bytes, and the amount is a positive integer. Public-key validity is
checked when verifying ownership or initializing a node.

```python
from bitcoin_whitepaper.transactions import OwnershipAnchor

anchor = OwnershipAnchor("coin-1", alice.public_key)
```

```text
OwnershipAnchor       Transfer          Transfer
Alice owns coin ----> Alice -> Bob ----> Bob -> Carol
```

Nodes receive anchors as trusted configuration for examples. An anchor does not
prove valid coin creation. Nodes can instead start without anchors and obtain
spendable records through validated coinbase rewards, introduced in Section 6.

## Transfer: send a coin to a recipient

**Deprecated by Section 9 for new payments.** Use
[Transaction](#transaction-combine-inputs-and-split-outputs) for multiple inputs,
recipients, and explicit change. Nodes continue accepting `Transfer` records
alongside transactions, and earlier section examples retain this simpler model.

The **sender** currently controls the coin and signs the transfer. The
**recipient** receives control of the coin. For Alice sending a coin to Bob,
Alice is the sender and Bob is the recipient.

`Transfer` identifies the ownership record being spent, names the recipient's
public key, and carries the sender's signature authorizing the payment.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

| Member | Type | Description |
| --- | --- | --- |
| `previous_id` | `str` | ID of the ownership record being spent. |
| `owner_key` | `bytes` | Recipient's public key. |
| `signature` | `bytes` | Sender's signature authorizing this transfer. |
| `amount` | `int` | Positive amount received by the recipient. |
| `record_id` | `str` | Computed hash of the complete signed transfer. |

- `_payload() -> dict[str, str | int]` builds the purpose tag, the ID of the
  record being spent, the recipient's key, and the recipient amount. Dictionary
  keys are field names; the amount is an integer and other values are strings.
- `signing_message() -> bytes` encodes that payload consistently for signing.
- `record_id` hashes the complete signed record, including the signature.

Use the module-level `create_transfer()` function to construct signed transfers:

```python
from bitcoin_whitepaper.transactions import create_transfer, verify_chain

first = create_transfer(anchor, bob.public_key, alice)
second = create_transfer(first, carol.public_key, bob)
assert verify_chain(anchor, (first, second))
```

For `first`, Alice is the sender and Bob is the recipient. Its `owner_key` is
Bob's key, and its signature was created by Alice. For `second`, Bob becomes the
sender and Carol is the recipient.

There is no separate sender field: the record identified by `previous_id`
supplies the sender's public key. The field name `owner_key` refers to the
recipient because that person controls the coin after the transfer.

`verify_transfer()` checks one step, assuming the record being spent is trusted.
It checks authorization and that the recipient amount does not exceed the input
amount. `verify_chain()` checks a supplied sequence from an anchor. A node's
unspent-record view determines whether a record has already been spent in a
particular history.

The optional `fee` argument to `create_transfer()` defaults to zero. The helper
sets the recipient amount to the input amount minus the fee. For example, a
100-unit input with a 3-unit fee sends 97 units to the recipient. There is no
separate change output or stored fee field. Verification derives the fee from
the two amounts. Amounts are signed, so changing one invalidates the signature.

## Coinbase: issue a block's miner reward

`Coinbase` gives a miner a reward for a valid block. It has no sender signature;
nodes authorize its amount and placement using the block rules. Its `owner_key`
identifies the reward recipient, who can later sign a transfer spending it.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

| Member | Type | Description |
| --- | --- | --- |
| `height` | `int` | Block position on its branch, starting at 1. |
| `previous_hash` | `str` | Parent hash; `ZERO_HASH` for the first block. |
| `owner_key` | `bytes` | Reward recipient's public key. |
| `amount` | `int` | Nonnegative reward in example units. |
| `record_id` | `str` | Computed hash of the complete coinbase record. |

```python
from bitcoin_whitepaper.timestamps import ZERO_HASH
from bitcoin_whitepaper.transactions import BLOCK_SUBSIDY, Coinbase

coinbase = Coinbase(1, ZERO_HASH, alice.public_key, BLOCK_SUBSIDY)
```

The constructor validates field types, height, parent hash format, and amount.
A node additionally checks the recipient key, branch position, and reward limit.
The fixed subsidy is 50 example units. The reward may claim at most that subsidy
plus the block's transfer fees. A smaller or zero claim is permitted; unclaimed
units are not assigned to anyone else.

Each network block contains exactly one coinbase. Its record ID is committed
first in the block's record IDs. A node tracks issuance throughout each branch
and rejects duplicate coinbases even after their rewards have been spent.

Rewards become spendable after their block is accepted, including in the next
block. A block cannot spend its own reward. This model omits Bitcoin's coinbase
maturity delay. A zero-valued reward cannot fund a positive-valued transfer.

## TimestampHeader: commit to order and batch contents

`TimestampHeader` summarizes a batch with a parent hash, a supplied time label,
and a content hash committing to the ordered record IDs.

Source:
[src/bitcoin_whitepaper/timestamps.py](../src/bitcoin_whitepaper/timestamps.py).

| Member | Type | Description |
| --- | --- | --- |
| `previous_hash` | `str` | Parent hash; `ZERO_HASH` for the first block. |
| `timestamp` | `int` | Caller-supplied nonnegative time label. |
| `content_hash` | `str` | Merkle commitment to ordered IDs and count. |
| `block_hash` | `str` | Computed hash identifying this timestamp header. |

The constructor validates hash formats and requires a nonnegative integer
timestamp. It does not check a real clock or require timestamps to increase.

The meaning of the parent hash depends on the block format:

- In Section 3, it identifies the parent `TimestampBlock`.
- Inside a mined block, it identifies the parent `WorkBlock`.

The first block uses `ZERO_HASH`, a string of 64 zeroes.

Since Section 7, content commitments use a count-bound Merkle root. The header's
serialization tag is `bitcoin-whitepaper/timestamp-header/v2`; regenerated block
hashes differ from earlier sections' original encoding.

## TimestampBlock: retain the header and its record IDs

**Deprecated by Section 4 for standalone block histories.** Use
[WorkBlock](#workblock-retain-a-mined-header-and-its-record-ids) to include proof
of work. `TimestampBlock` remains in the Section 3 example and serves as a
construction and validation helper for mined blocks. Its
[TimestampHeader](#timestampheader-commit-to-order-and-batch-contents) remains
part of every work header.

`TimestampBlock` pairs a timestamp header with the IDs of records in its batch.
The header commits to those IDs; the block retains them for verification.

Source:
[src/bitcoin_whitepaper/timestamps.py](../src/bitcoin_whitepaper/timestamps.py).

| Member | Type | Description |
| --- | --- | --- |
| `header` | `TimestampHeader` | Parent, timestamp, and content commitment. |
| `record_ids` | `tuple[str, ...]` | Nonempty ordered batch of record IDs. |
| `block_hash` | `str` | Computed property returning `header.block_hash`. |

```python
from bitcoin_whitepaper.timestamps import (
    create_timestamp_block,
    verify_timestamp_chain,
)

batch = create_timestamp_block(
    None, (first.record_id, second.record_id), timestamp=1_700_000_000
)
assert verify_timestamp_chain((batch,), expected_tip=batch.block_hash)
```

`create_timestamp_block()` constructs a matching header and batch.
`verify_timestamp_chain()` checks contents, links, and the supplied expected tip.
In an actual use of this standalone verifier, that tip must come from a
separately retained publication or trusted source. The example checks local
consistency only.

This class stores IDs rather than transfer bodies and does not verify ownership.

## WorkHeader: add proof of work to the timestamp header

`WorkHeader` wraps a `TimestampHeader` with a nonce and a declared target. Its
hash commits to the timestamp header's hash, nonce, and target.

Source: [src/bitcoin_whitepaper/pow.py](../src/bitcoin_whitepaper/pow.py).

| Member | Type | Description |
| --- | --- | --- |
| `timestamp_header` | `TimestampHeader` | Parent, time, and batch commitment. |
| `nonce` | `int` | Nonnegative counter varied during mining. |
| `target` | `int` | Declared upper bound for the work hash. |
| `block_hash` | `str` | Computed hash of the complete work header. |

The constructor checks the nested header type, a nonnegative integer nonce,
and a target between 1 and `2**256 - 1`.

The module-level `verify_work()` function checks that the declared target equals
the verifier's expected target and that the hash's integer value is at most that
target. A structurally valid `WorkHeader` can still fail this verification.

## WorkBlock: retain a mined header and its record IDs

**Status: active.** Section 5's
[NetworkBlock](#networkblock-carry-the-transfers-peers-need-to-validate) contains
a `WorkBlock` and adds the bodies peers need to validate payments and rewards.

`WorkBlock` is the mined counterpart of `TimestampBlock`. Its header carries
the work fields, while its body retains the ordered record IDs.

Source: [src/bitcoin_whitepaper/pow.py](../src/bitcoin_whitepaper/pow.py).

| Member | Type | Description |
| --- | --- | --- |
| `header` | `WorkHeader` | Timestamp header, nonce, and target. |
| `record_ids` | `tuple[str, ...]` | Nonempty ordered batch of record IDs. |
| `block_hash` | `str` | Computed property returning `header.block_hash`. |

```python
from bitcoin_whitepaper.pow import mine_block, verify_mined_chain

mined = mine_block(None, (first.record_id,), timestamp=1_700_000_000)
assert verify_mined_chain((mined,), expected_tip=mined.block_hash)
```

`mine_block()` performs the existing bounded nonce search and returns a mined
block. Exhaustion raises `RuntimeError`. `verify_mined_chain()` checks work,
content commitments, parent links, and the expected tip for an entire sequence.
As in the timestamp example, using the block's own hash as the expected tip
demonstrates local consistency rather than an independently published history.

`WorkBlock` does not contain a `TimestampBlock`. It reuses `TimestampHeader`
through its `WorkHeader`. Its constructor temporarily uses `TimestampBlock`
to reuse structural validation.

## NetworkBlock: carry the transfers peers need to validate

`NetworkBlock` pairs a `WorkBlock` with one coinbase and the actual signed
transfers. A peer needs those bodies to validate the reward and check whether
each record being spent remains unspent on the candidate branch.

Source: [src/bitcoin_whitepaper/network.py](../src/bitcoin_whitepaper/network.py).

| Member | Type | Description |
| --- | --- | --- |
| `work` | `WorkBlock` | Mined header and committed record IDs. |
| `transfers` | `tuple[Spend, ...]` | Ordered signed spend bodies. |
| `coinbase` | `Coinbase` | The block's single miner reward. |
| `block_hash` | `str` | Computed property returning `work.block_hash`. |

```python
from bitcoin_whitepaper.network import NetworkBlock

network_work = mine_block(
    None, (coinbase.record_id, first.record_id), timestamp=1_700_000_000
)
network_block = NetworkBlock(network_work, (first,), coinbase)
assert network_block.work.record_ids == (coinbase.record_id, first.record_id)
```

The constructor validates member types. `Node.receive_block()` checks that the
coinbase ID followed by the ordered transfer IDs matches the mined record IDs,
then validates the branch. Consequently, a `NetworkBlock` can be constructed
successfully and still be rejected by a node. The transfer tuple may be empty;
the coinbase still gives the block a nonempty batch of record IDs.

## Node: maintain one peer's view of ownership and history

`Node` receives transfers and blocks, mines pending transfers, stores valid
forks, and selects one branch. Each node has its own independent state.

Source: [src/bitcoin_whitepaper/network.py](../src/bitcoin_whitepaper/network.py).

| Internal member | Type | Description |
| --- | --- | --- |
| `_anchors` | `dict[OutPoint, OwnershipAnchor]` | Trusted initial outputs. |
| `_blocks` | `dict[str, NetworkBlock]` | All accepted blocks by hash. |
| `_chain` | `tuple[NetworkBlock, ...]` | One selected branch in order. |
| `_pool` | `tuple[Spend, ...]` | Ordered pending spends. |
| `_target` | `int` | Required fixed work target. |

| Public property | Type | Description |
| --- | --- | --- |
| `target` | `int` | Required fixed work target. |
| `chain` | `tuple[NetworkBlock, ...]` | Selected branch, parent first. |
| `tip` | `str` | Selected tip hash or `ZERO_HASH`. |
| `mempool` | `tuple[Spend, ...]` | Ordered pending spends. |

`_anchors` maps output references to trusted initial records and can be empty.
`_blocks` maps block hashes to accepted blocks.
`Spend` is the union `Transfer | Transaction`.

`_chain` is one complete selected branch. `_blocks` also retains competing
branches, connected by their parent hashes:

```text
Known blocks:
    A -> B -> C
          \-> D -> E -> F

Selected _chain: (A, B, D, E, F)
_blocks retains: A, B, C, D, E, F
```

### Node methods

- `Node(anchors, target=DEMO_TARGET)` accepts an
  `Iterable[OwnershipAnchor]`, checks unique coin references and valid public
  keys, and configures a fixed work target.
- `receive_transfer(transfer: Spend) -> bool` replays the selected chain
  and pending pool, then accepts an authorized spend of available outputs.
  Duplicates and competing pending spends return `False`.
- `receive_block(block: NetworkBlock) -> bool` validates the candidate branch
  independently of pool preferences. It stores a new valid block and selects
  its branch if strictly longer. A stored side branch also returns `True`.
  Duplicates, unknown parents, and invalid blocks return `False`.
- `mine_pending(miner_key: bytes, *, timestamp: int,
  max_attempts: int = 100_000)` returns a `NetworkBlock`. It mines the ordered
  pool plus a coinbase paying the subsidy and all fees to `miner_key`. An empty
  pool produces a coinbase-only block. It validates the result locally;
  broadcasting is a separate operation.
- `synchronize(peer: Node) -> None` replays the peer's stored blocks through
  local validation in parent-first order. It does not copy the peer's pending
  pool.
- `_branch(tip: str) -> tuple[NetworkBlock, ...]` follows stored parent links
  backward, then returns the blocks in parent-first order.
- `_state(chain: tuple[NetworkBlock, ...])` returns
  `dict[OutPoint, UnspentOutput] | None`. The dictionary maps output references
  to their unspent records; `None` signals invalid contents, transfers, or
  rewards. For each block, it applies transfers, sums their fees, validates the
  reward, and only then adds the coinbase to the unspent state. It rebuilds
  this state from anchors and the branch and tracks all issued coinbase IDs.

The module-level `_apply()` helper takes a `dict[OutPoint, UnspentOutput]` and a
`Spend`, returning `int | None`. On success it removes all outputs being spent,
adds each recipient output, and returns the fee, which can be zero. On rejection
it leaves the dictionary unchanged and returns `None`. Callers use `is None` to
distinguish rejection from a successful transfer with zero fee.

### Forks and convergence

All blocks must satisfy the node's configured fixed target. The node selects a
strictly longer valid branch and keeps its first-seen tip on equal-length ties.
At a fixed target, branch length represents accumulated work.
Peers can temporarily select different histories. They converge when they
receive the same valid blocks and one branch is strictly longer.

When switching branches, the node rebuilds the pool using transfers from the
old selected branch and existing pending transfers. It removes transfers already
in the new selected branch, restores eligible transfers and their dependencies,
and drops conflicts with the new history.
Rewards from disconnected blocks are removed from the derived ownership state;
pending transfers depending on those rewards are dropped unless the new
selected branch also provides the record they spend.

### Example: deliver, confirm, and catch up

```python
from bitcoin_whitepaper.network import (
    Node,
    broadcast_block,
    broadcast_transfer,
)

mining_peer, validating_peer, returning_peer = (Node((anchor,)) for _ in range(3))
assert broadcast_transfer(first, (mining_peer, validating_peer)) == (True, True)
block = mining_peer.mine_pending(alice.public_key, timestamp=1_700_000_060)
assert broadcast_block(block, (validating_peer,)) == (True,)
assert mining_peer.tip == validating_peer.tip
assert validating_peer.mempool == ()

assert returning_peer.chain == ()
returning_peer.synchronize(validating_peer)
assert returning_peer.chain == validating_peer.chain
```

`broadcast_transfer()` and `broadcast_block()` are module-level functions. Each
takes a record and an `Iterable[Node]`, calls the receiving method on each peer,
and returns a `tuple[bool, ...]` of acceptance results in peer order.

Delivery is explicit and in memory. There are no sockets, automatic relay, or
background synchronization. Unknown-parent blocks are rejected; deliver their
parents and retry, or synchronize from a peer holding the complete history.

### Example: start without anchors and pay a fee

```python
reward_peer, other_peer = Node(()), Node(())
initial = reward_peer.mine_pending(alice.public_key, timestamp=1_700_000_000)
assert broadcast_block(initial, (other_peer,)) == (True,)
payment = create_transfer(initial.coinbase, bob.public_key, alice, fee=2)
assert payment.amount == 48
assert broadcast_transfer(payment, (reward_peer, other_peer)) == (True, True)
confirmed = reward_peer.mine_pending(carol.public_key, timestamp=1_700_000_060)
assert confirmed.coinbase.amount == BLOCK_SUBSIDY + 2
assert broadcast_block(confirmed, (other_peer,)) == (True,)
assert reward_peer.chain == other_peer.chain
```

Alice spends the entire 50-unit reward: Bob receives 48 units and Carol's miner
reward is 52 units. Alice gets no change record. Section 9's transaction records
allow an explicit change output, as shown below.

## OutPoint: identify one spendable output

`OutPoint` identifies an output by its record ID and position within that
record. An anchor, transfer, or coinbase has one output at index zero. Each new
transaction creates outputs addressed by its signed `record_id` and their
zero-based indexes. Even two identical outputs are independently spendable.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

| Member | Type | Description |
| --- | --- | --- |
| `record_id` | `str` | ID of the record that created the output. |
| `output_index` | `int` | Zero-based output position; defaults to zero. |

The constructor requires a lowercase SHA-256 ID and a nonnegative integer index.
Booleans and floats are rejected. Construction does not check that the referenced
output exists or remains unspent; verification uses the node's output view.

## TransactionInput: authorize spending an output

`TransactionInput` pairs an output reference with its owner's signature.
Different inputs in one transaction may have different owners.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

| Member | Type | Description |
| --- | --- | --- |
| `previous_output` | `OutPoint` | Reference to the output being spent. |
| `signature` | `bytes` | Owner's signature; defaults to unsigned `b""`. |

The constructor requires an `OutPoint` and immutable signature bytes. An empty
signature allows an unsigned transaction to be assembled before signing;
verification requires a valid signature from the referenced output's owner.

## TransactionOutput: assign value to a recipient

`TransactionOutput` assigns an amount to an owner. A change output uses the
same record type, with a receiving key chosen by the sender.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

| Member | Type | Description |
| --- | --- | --- |
| `owner_key` | `bytes` | Recipient's public key. |
| `amount` | `int` | Positive amount received by the recipient. |

The constructor requires immutable key bytes and a positive integer amount;
booleans and floats are rejected. Signing helpers and verification check the
public-key encoding. The containing transaction supplies this output's identity
through its record ID and output index.

`UnspentOutput` is the union `OwnershipRecord | TransactionOutput`. Nodes use
this type for the values in their unspent-output view.

## Transaction: combine inputs and split outputs

`Transaction` spends named outputs and creates recipients and explicit change.
Like the other records, it and its input and output records are immutable.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

| Member | Type | Description |
| --- | --- | --- |
| `inputs` | `tuple[TransactionInput, ...]` | Ordered inputs to spend. |
| `outputs` | `tuple[TransactionOutput, ...]` | Ordered outputs to create. |
| `record_id` | `str` | Computed hash of the complete signed transaction. |

The constructor requires nonempty immutable tuples of the appropriate record
types and distinct input references. Construction checks structure; verification
checks receiving keys, input ownership, and available value.

- `_payload() -> dict[str, object]` builds the purpose tag, ordered input
  references, and ordered recipient keys and amounts, excluding signatures.
- `signing_message(input_index: int) -> bytes` encodes that payload and the
  input index consistently for signing. The index must identify an input.
- `record_id` hashes the complete signed record, including every signature.

`create_transaction(inputs, outputs, wallets)` accepts immutable tuples of
references, explicit outputs, and one signing wallet per input. Each wallet
signs `Transaction.signing_message(input_index)`, committing to every ordered
input reference, every ordered output, and that input's index. Signatures are
excluded from signing messages and included in `record_id`. The helper cannot
check ownership or balances without the referenced outputs.

`verify_transaction(transaction, unspent)` checks signatures against a trusted
`Mapping[OutPoint, UnspentOutput]`, validates receiving keys, and rejects total
output value greater than total input value. It returns a boolean and leaves
the mapping unchanged. Node application validates the whole transaction before
consuming any input and returns the difference as its fee.

Change is an ordinary output explicitly chosen by the caller. Omitting change
increases the fee. The helper does not select coins or manage balances.

```python
from bitcoin_whitepaper.transactions import (
    OutPoint, TransactionOutput, create_transaction, verify_transaction,
)

combining_peer, checking_peer = Node(()), Node(())
reward1 = combining_peer.mine_pending(alice.public_key, timestamp=1_700_000_000)
reward2 = combining_peer.mine_pending(alice.public_key, timestamp=1_700_000_060)
checking_peer.synchronize(combining_peer)
references = (OutPoint(reward1.coinbase.record_id), OutPoint(reward2.coinbase.record_id))
combined = create_transaction(
    references,
    (TransactionOutput(bob.public_key, 70),
     TransactionOutput(alice.public_key, 28)),
    (alice, alice),
)
assert verify_transaction(combined, {
    references[0]: reward1.coinbase, references[1]: reward2.coinbase,
})
combining_peers = (combining_peer, checking_peer)
assert broadcast_transfer(combined, combining_peers) == (True, True)
combined_block = combining_peer.mine_pending(carol.public_key, timestamp=1_700_000_120)
assert combined_block.coinbase.amount == BLOCK_SUBSIDY + 2
assert broadcast_block(combined_block, (checking_peer,)) == (True,)

change_spend = create_transaction(
    (OutPoint(combined.record_id, 1),),
    (TransactionOutput(carol.public_key, 27),), (alice,),
)
assert broadcast_transfer(change_spend, combining_peers) == (True, True)
bob_spend = create_transaction(
    (OutPoint(combined.record_id, 0),),
    (TransactionOutput(carol.public_key, 69),), (bob,),
)
assert broadcast_transfer(bob_spend, combining_peers) == (True, True)
```

Both pending spends coexist because they consume different outputs. Legacy
transfers implicitly reference index zero and share the same spent-output view;
they cannot spend an output already consumed by a new transaction, or vice versa.
The legacy `create_transfer()` helper still accepts only ownership records.
Its existing serialization and the earlier examples remain unchanged.

Blocks retain one ID per transaction in their Merkle trees. Node branch replay,
fee collection, synchronization, and pool recovery use the same validation for
both spend forms. Inclusion proofs still describe a complete transaction, not an
individual output or its unspent status.

## MerkleProof: retain one record's inclusion path

`MerkleProof` keeps the sibling hashes needed to link a record ID to the content
commitment in a header. Verification needs the record ID, this proof, and an
expected root; other record bodies and the complete ID list can be discarded
by the proof holder.

Source: [src/bitcoin_whitepaper/merkle.py](../src/bitcoin_whitepaper/merkle.py).

| Member | Type | Description |
| --- | --- | --- |
| `leaf_index` | `int` | Zero-based record position in the batch. |
| `record_count` | `int` | Positive number of records in the batch. |
| `siblings` | `tuple[str, ...]` | Sibling hashes from leaf to root. |

```python
from bitcoin_whitepaper.merkle import create_merkle_proof, verify_merkle_proof

proof = create_merkle_proof(block.work.record_ids, 1)
retained_header = block.work.header
assert verify_merkle_proof(
    first.record_id,
    proof,
    expected_root=retained_header.timestamp_header.content_hash,
)
```

`create_merkle_proof(record_ids, leaf_index)` requires a nonempty immutable ID
tuple and an integer index within that batch. `merkle_root(record_ids)` returns
the commitment used by timestamp and work blocks. The tree uses tagged SHA-256
leaf and pair hashes, duplicates the final hash on odd levels, and binds the
record count into its root. The encoding is specified in
[README.md](../README.md#section-7-reclaiming-disk-space).

The constructor rejects malformed fields with `ValueError`, including boolean
indices and counts. `verify_merkle_proof(record_id, proof, *, expected_root)`
checks the required path length, odd-level duplication, position, and root.
Mismatches return `False`. A singleton proof has no siblings. Proofs are frozen
dataclasses; their sibling tuples are immutable.

The root must come from a separately retained or trusted header. Inclusion does
not validate signatures, amounts, work, or a selected chain. The Section 7 demo
drops the other record bodies while retaining one record, its proof, and its
header. Full nodes still keep complete blocks for replay and synchronization;
this model does not implement full-node pruning. Section 8 adds header-chain
verification.

## Simplified payment verification: connect a proof to a header history

Section 8 adds functions that combine existing `WorkHeader` and `MerkleProof`
objects. A verifier retains the headers and one record's proof, while full nodes
keep complete blocks and check their transactions.

Sources: [src/bitcoin_whitepaper/pow.py](../src/bitcoin_whitepaper/pow.py) and
[src/bitcoin_whitepaper/spv.py](../src/bitcoin_whitepaper/spv.py).

`verify_header_chain(headers, *, expected_tip, expected_target=DEMO_TARGET)`
returns `bool`. It checks a nonempty history starting at `ZERO_HASH`, parent
links between mined header hashes, every header's configured target and work,
and the final hash against the required external tip. It accepts an iterable
of `WorkHeader` objects without needing record IDs or transaction bodies.
Malformed elements or tips and mismatched chains return `False`. Invalid
verifier target settings raise `ValueError`. Full-block verification reuses
these checks and additionally verifies body commitments.

`payment_confirmations(record_id, proof, headers, *, block_hash, expected_tip,
expected_target=DEMO_TARGET)` returns `int`. It retains the header iterable in a
tuple, verifies the entire history, locates the containing header by its exact
`block_hash`, and checks the proof against that header's `content_hash`.

The containing block contributes one confirmation, and each following header
contributes one more. Failure to verify the history or proof, or absence of the
containing block, returns zero. Invalid verifier target settings raise
`ValueError`.

Reuse the fee-paying payment and confirmed block from the earlier example:

```python
from bitcoin_whitepaper.pow import verify_header_chain
from bitcoin_whitepaper.spv import payment_confirmations

headers = tuple(item.work.header for item in reward_peer.chain)
published_tip = reward_peer.tip  # Model a separately retained publication.
payment_proof = create_merkle_proof(confirmed.work.record_ids, 1)
assert verify_header_chain(headers, expected_tip=published_tip)
assert payment_confirmations(
    payment.record_id,
    payment_proof,
    headers,
    block_hash=confirmed.block_hash,
    expected_tip=published_tip,
) == 1
```

The expected tip must come from a separately retained or trusted source. These
functions check the supplied history without choosing the network's preferred
or latest history. Inclusion does not validate signatures, amounts, rewards,
or whether the record remains unspent. A later spend preserves the earlier
record's historical inclusion. Confirmation counts describe that inclusion;
the model does not prescribe an acceptance threshold.
