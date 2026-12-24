# Classes and how they interact

<!-- markdownlint-configure-file
{"MD013": {"tables": false}, "MD024": {"siblings_only": true}}
-->

The current model has twelve application classes. Wallets retain signing keys,
transactions assign value to keys, and nodes independently validate and select
mined histories. Each entry lists attributes and computed properties in a table,
then describes constructors and important methods under **Methods**. Module-level
helpers appear under **Related functions** beside the classes they use.
Read the examples in order; later examples reuse earlier variables.

## Index

- [Reading the types](#reading-the-types)
- [Wallet](#wallet-manage-signing-keys)
- [Coinbase](#coinbase-claim-a-miner-reward)
- [TimestampHeader](#timestampheader-commit-to-a-batch-and-parent)
- [WorkHeader](#workheader-add-proof-of-work)
- [WorkBlock](#workblock-retain-the-committed-record-ids)
- [NetworkBlock](#networkblock-carry-the-bodies-peers-validate)
- [Node](#node-validate-and-select-a-shared-history)
- [OutPoint](#outpoint-identify-one-spendable-output)
- [TransactionInput](#transactioninput-authorize-an-output-spend)
- [TransactionOutput](#transactionoutput-assign-value-to-a-key)
- [Transaction](#transaction-combine-inputs-and-create-outputs)
- [MerkleProof](#merkleproof-retain-a-records-inclusion-path)

## Reading the types

- `bytes` represents public keys, signatures, or encoded messages.
- `str` represents text or a lowercase SHA-256 hex identifier.
- `tuple[T, ...]` is an immutable ordered collection of records.
- `dict[K, V]` maps keys of type `K` to values of type `V`.
- `Mapping[K, V]` lets a function read an output view without modifying it.
- `A | B` allows either type; `None` represents no result.
- A leading underscore identifies an internal member.

Records are frozen dataclasses. Construction checks field types and structure;
verification checks signatures, commitments, work, and value as appropriate.
`record_id` and `block_hash` are computed properties. A commitment binds record
contents and order; it does not establish ownership or available value.
Amounts are integer example units, not BTC.

## Wallet: manage signing keys

`Wallet` stores one participant's key pairs in memory. It starts empty. Each
receiving or change key is generated within that same wallet, and older keys
remain available for spending. Private keys stay inside the wallet API.

Source: [src/bitcoin_whitepaper/crypto.py](../src/bitcoin_whitepaper/crypto.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `_keys` | `dict[bytes, ec.EllipticCurvePrivateKey]` | Maps each compressed public key to its retained private signing key. |

### Methods

`Wallet()` creates an empty in-memory key map.

`new_receiving_key() -> bytes` generates and retains a key pair and returns
its compressed public key. Use it for receiving and change.

`sign(message: bytes, *, public_key: bytes) -> bytes` selects the matching
retained key and creates a library-backed secp256k1 signature. An unknown or
malformed selection raises `ValueError`.

```python
from bitcoin_whitepaper.crypto import Wallet, verify

alice, bob, miner = Wallet(), Wallet(), Wallet()
alice_key = alice.new_receiving_key()
bob_key = bob.new_receiving_key()
signature = alice.sign(b"example authorization", public_key=alice_key)
assert verify(alice_key, signature, b"example authorization")
```

### Related functions

The module-level `is_valid_public_key()` checks compressed-key encoding.
`verify(public_key, signature, message)` returns `False` for malformed keys,
invalid signatures, or altered messages. Persistent storage, seeds, coin selection,
and balance management are outside the wallet's responsibilities.

## Coinbase: claim a miner reward

`Coinbase` assigns the reward for one block to a recipient key. It has no sender
signature; a node authorizes its amount and placement using block rules.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `height` | `int` | One-based position of the containing block on its branch. |
| `previous_hash` | `str` | Parent mined-block hash, or `ZERO_HASH` for the first block. |
| `owner_key` | `bytes` | Compressed public key of the reward recipient. |
| `amount` | `int` | Nonnegative claimed reward in example units. |
| `record_id` | `str` | Computed digest of the complete reward, including its branch position. |

### Methods

`Coinbase(height, previous_hash, owner_key, amount)` checks a positive integer
height, parent-hash format, immutable key bytes, and a nonnegative integer
amount. Invalid fields raise `ValueError`. A node checks key encoding and
issuance rules when validating the containing block.

A node requires the correct height and parent, a valid receiving key, and an
amount no greater than `BLOCK_SUBSIDY + fees`. The fixed subsidy is 50 units.
Smaller claims, including zero, are accepted. A reward creates output zero and
becomes spendable after its block is accepted, without a maturity delay. Its own
block cannot spend it. The reward ID is the first committed record ID.

## TimestampHeader: commit to a batch and parent

`TimestampHeader` provides the parent link, supplied time label, and Merkle
commitment nested inside each work header.

Source:
[src/bitcoin_whitepaper/timestamps.py](../src/bitcoin_whitepaper/timestamps.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `previous_hash` | `str` | Previous mined-block hash; `ZERO_HASH` for the first block. |
| `timestamp` | `int` | Caller-supplied nonnegative time label. |
| `content_hash` | `str` | Merkle root committing to the ordered record IDs and their count. |
| `block_hash` | `str` | Digest of this timestamp header; a work header derives a separate mined hash from it. |

### Methods

`TimestampHeader(previous_hash, timestamp, content_hash)` checks hash formats
and requires a nonnegative integer timestamp. Invalid fields raise
`ValueError`; it does not establish valid work or batch contents.

Hash fields must be lowercase SHA-256 hex strings. Timestamps must be integers;
booleans, negative values, and floats are rejected. Clock accuracy and increasing
timestamps are not enforced. `ZERO_HASH` is a string of 64 zeroes.

## WorkHeader: add proof of work

`WorkHeader` wraps a timestamp header with a nonce and declared work target.
Its hash commits to the nested header hash, nonce, and target.

Source: [src/bitcoin_whitepaper/pow.py](../src/bitcoin_whitepaper/pow.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `timestamp_header` | `TimestampHeader` | Parent, time, and batch commitment. |
| `nonce` | `int` | Nonnegative counter varied while mining. |
| `target` | `int` | Declared maximum permitted work-hash value. |
| `block_hash` | `str` | Computed SHA-256 digest of the work header. |

### Methods

`WorkHeader(timestamp_header, nonce, target)` requires a `TimestampHeader`,
a nonnegative integer nonce, and an integer target from 1 through
`2**256 - 1`. Invalid fields raise `ValueError`. Construction does not check
that the resulting hash satisfies the target.

### Related functions

`verify_work(header, expected_target=DEMO_TARGET)` requires the declared target
to match the verifier's configuration, then checks that the hash's integer
value is at most that target. Construction alone does not establish valid work.

`verify_header_chain(headers, *, expected_tip, expected_target=DEMO_TARGET)`
checks a nonempty history starting at `ZERO_HASH`, parent links between mined
hashes, work, and the final hash against the external tip. It accepts streamed
headers. Invalid histories return `False`; invalid verifier targets raise
`ValueError`. The tip must be separately retained or trusted. Verification does
not choose the network's preferred or latest history.

## WorkBlock: retain the committed record IDs

`WorkBlock` retains a mined header and the ordered IDs used to verify its batch
commitment. It carries identifiers rather than the transaction bodies.

Source: [src/bitcoin_whitepaper/pow.py](../src/bitcoin_whitepaper/pow.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `header` | `WorkHeader` | Mined header committing to the batch and its parent. |
| `record_ids` | `tuple[str, ...]` | Nonempty immutable ordered batch of record IDs. |
| `block_hash` | `str` | Property forwarding `header.block_hash`. |

### Methods

`WorkBlock(header, record_ids)` requires a `WorkHeader` and a nonempty
immutable tuple of lowercase SHA-256 IDs. Invalid fields raise `ValueError`.
Full-block verification checks their commitment against the header.

### Related functions

`mine_block(previous, record_ids, *, timestamp, target=DEMO_TARGET,
max_attempts=100_000)` searches nonces from zero through `max_attempts - 1`.
Exhaustion raises `RuntimeError` without changing the target. Parameters and
batch structure are validated before mining.

`verify_mined_chain(blocks, *, expected_tip, expected_target=DEMO_TARGET)`
checks every batch commitment and reuses the shared header-chain checks. It
requires the same separately retained or trusted tip as header verification.
Neither mining nor these checks validate payment ownership or reward rules.

## NetworkBlock: carry the bodies peers validate

`NetworkBlock` combines work commitments with the actual transactions and one
reward. Nodes need these bodies to validate authorization, value, and issuance.

Source: [src/bitcoin_whitepaper/network.py](../src/bitcoin_whitepaper/network.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `work` | `WorkBlock` | Mined header and ordered record commitments. |
| `transactions` | `tuple[Transaction, ...]` | Immutable payment bodies in execution order; may be empty. |
| `coinbase` | `Coinbase` | The block's required miner reward. |
| `block_hash` | `str` | Property forwarding `work.block_hash`. |

### Methods

`NetworkBlock(work, transactions, coinbase)` checks the `WorkBlock`, immutable
tuple of `Transaction` bodies, and `Coinbase` types. Invalid fields raise
`ValueError`; nodes perform work, commitment, and transaction validation.

The committed IDs must be exactly the coinbase ID followed by the transaction
IDs in order. Construction checks member types. A node additionally checks work,
commitments, transaction validity, and the reward. A structurally valid block
can therefore fail node validation.

## Node: validate and select a shared history

`Node` starts with an empty chain and no funds. Rewards create spendable value.
Each node stores and validates its own branches and pending transactions.

Source: [src/bitcoin_whitepaper/network.py](../src/bitcoin_whitepaper/network.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `_target` | `int` | Fixed work target required for accepted blocks. |
| `_blocks` | `dict[str, NetworkBlock]` | Accepted blocks by hash, including valid competing branches. |
| `_chain` | `tuple[NetworkBlock, ...]` | Selected valid branch in parent-first order. |
| `_pool` | `tuple[Transaction, ...]` | Ordered pending transactions and their dependencies. |
| `target` | `int` | Read-only configured target. |
| `chain` | `tuple[NetworkBlock, ...]` | Read-only selected branch. |
| `tip` | `str` | Selected tip hash, or `ZERO_HASH` for an empty chain. |
| `mempool` | `tuple[Transaction, ...]` | Read-only pending transaction tuple. |

### Methods

`Node(target=DEMO_TARGET)` configures a fixed target from 1 through
`2**256 - 1`; booleans and nonintegers are rejected.

`receive_transaction(transaction) -> bool` replays the selected chain and
pool, then accepts an authorized spend of available outputs. Duplicates,
missing inputs, competing spends, and invalid transactions return `False`.

`receive_block(block) -> bool` validates the candidate branch independently
of pool preferences. Valid forks are stored; a strictly longer branch becomes
active. Equal-length ties retain the first-seen tip. Invalid blocks, unknown
parents, and duplicate deliveries return `False`.

`mine_pending(miner_key, *, timestamp, max_attempts=100_000)` mines the ordered
pool and a reward claiming the subsidy plus fees. An empty pool produces only
a reward. It validates the result locally; broadcasting is separate.

`synchronize(peer)` replays the peer's stored branches in parent-first order
through local validation. Pending transactions are not copied.

`_branch(tip)` follows stored parent hashes and returns a branch in forward
order. `_state(chain)` derives its unspent-output mapping or returns `None`
for invalid transaction bodies, commitments, or rewards.

### Related functions

The module-level `_apply(unspent, transaction)` verifies all inputs before
mutating the supplied dictionary. Success consumes inputs, adds outputs, and
returns the fee; failure leaves the dictionary unchanged and returns `None`.
Zero is a valid fee. A block failure leaves the selected chain and pool unchanged.

`broadcast_transaction(transaction, peers)` and `broadcast_block(block, peers)`
call the corresponding receive method and return acceptance booleans in peer
order. Delivery is explicit and in memory; there is no automatic relay, peer
discovery, socket transport, or background synchronization.

### Branch selection and synchronization

Reorganization rebuilds the pool from disconnected payments and existing
pending payments. It restores eligible transactions and dependencies and drops
conflicts or spends of rewards absent from the new selected branch.
All branches use the same fixed target, so greater length means more work.

```python
from bitcoin_whitepaper.network import Node, broadcast_block, broadcast_transaction

node, peer = Node(), Node()
funding = node.mine_pending(alice_key, timestamp=1_700_000_000)
assert broadcast_block(funding, (peer,)) == (True,)
assert node.chain == peer.chain
```

## OutPoint: identify one spendable output

`OutPoint` names the record creating an output and its position in that record.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `record_id` | `str` | Lowercase SHA-256 ID of the creating coinbase or transaction. |
| `output_index` | `int` | Nonnegative output position, defaulting to zero. |

### Methods

`OutPoint(record_id, output_index=0)` checks a lowercase SHA-256 identifier
and a nonnegative integer index. Invalid fields raise `ValueError`; it does
not look up the output or check whether it is spent.

A coinbase has output zero. Transaction outputs are indexed from zero in tuple
order, so identical output contents remain independently spendable. Booleans and
noninteger indexes are rejected. Construction does not establish that the output
exists or remains unspent.

## TransactionInput: authorize an output spend

`TransactionInput` pairs an output reference with its owner's signature.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `previous_output` | `OutPoint` | Exact output to consume. |
| `signature` | `bytes` | Owner's signature covering the input position and complete transaction payload. |

### Methods

`TransactionInput(previous_output, signature=b"")` requires an `OutPoint`
and immutable signature bytes. Invalid field types raise `ValueError`.
Signature validity is checked when verifying the containing transaction.

`signature` defaults to unsigned `b""` while a transaction is assembled.
Verification requires a valid signature from the referenced output's owner.
There is no single sender field: different inputs may require different keys.

## TransactionOutput: assign value to a key

`TransactionOutput` assigns positive integer value to a receiving key. Change
uses the same record type and a receiving key selected by the sender.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `owner_key` | `bytes` | Compressed public key authorized to spend the output. |
| `amount` | `int` | Positive recipient value in example units. |

### Methods

`TransactionOutput(owner_key, amount)` requires immutable key bytes and a
positive integer amount. Booleans, floats, and invalid field types raise
`ValueError`. Signing and verification check the key encoding.

Construction checks immutable key bytes and strict integer amounts. Signing and
verification check key encoding. The containing transaction ID and output index
supply the output's identity. `UnspentOutput` is the type alias
`Coinbase | TransactionOutput`; both are active sources of spendable outputs.

## Transaction: combine inputs and create outputs

`Transaction` authorizes consuming referenced outputs and assigning their value
to recipients and explicit change. Inputs and outputs are ordered and immutable.

Source:
[src/bitcoin_whitepaper/transactions.py](../src/bitcoin_whitepaper/transactions.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `inputs` | `tuple[TransactionInput, ...]` | Nonempty inputs with distinct output references. |
| `outputs` | `tuple[TransactionOutput, ...]` | Nonempty recipients and explicit change outputs. |
| `record_id` | `str` | Computed SHA-256 digest of the complete signed transaction. |

### Methods

`Transaction(inputs, outputs)` requires nonempty immutable tuples of the
corresponding input and output records and rejects repeated input references.
Invalid structure raises `ValueError`; authorization and value are checked
during verification.

`_payload()` builds the purpose tag, ordered input references, and ordered
output keys and amounts, excluding signatures.

`signing_message(input_index)` encodes that payload and input index. Every
signature commits to all input references, outputs, their order, and its own
input position. The index must identify an input.

### Related functions

`create_transaction(inputs, outputs, wallets, *, unspent)` requires explicit
output references, outputs, one wallet per input, and an output view. For each
input, it obtains the owner key from the view and asks its wallet to sign with
that key. Repeating a wallet can select different keys within it. Different
owners can also collaborate. Missing references and unknown signing keys raise
`ValueError`; the supplied view does not establish the node's current state.

`verify_transaction(transaction, unspent)` checks receiving keys, signatures,
and total output value against the referenced inputs without modifying the
mapping. Invalid authorization, unavailable inputs, or inflation return `False`.
The difference between input and output totals is the fee. Change is explicit;
the helper computes neither a change output nor automatic coin selection.

```python
from bitcoin_whitepaper.transactions import (
    OutPoint, TransactionOutput, create_transaction, verify_transaction,
)

reference = OutPoint(funding.coinbase.record_id)
view = {reference: funding.coinbase}
payment = create_transaction(
    (reference,),
    (TransactionOutput(bob_key, 20),
     TransactionOutput(alice.new_receiving_key(), 29)),
    (alice,), unspent=view,
)
assert verify_transaction(payment, view)
assert broadcast_transaction(payment, (node, peer)) == (True, True)
paid = node.mine_pending(miner.new_receiving_key(), timestamp=1_700_000_060)
assert paid.coinbase.amount == 51
assert broadcast_block(paid, (peer,)) == (True,)
assert node.chain == peer.chain
```

Generating fresh keys avoids direct receiving-key reuse. Spending change still
links to its creating transaction. Combined inputs can suggest common control,
but that inference is a heuristic, since different owners can collaborate.
Participant names stay local to the example; transactions carry public keys and
amounts. Key rotation alone does not guarantee anonymity.

## MerkleProof: retain a record's inclusion path

`MerkleProof` stores the sibling hashes needed to link one record ID to its
containing header's content commitment.

Source: [src/bitcoin_whitepaper/merkle.py](../src/bitcoin_whitepaper/merkle.py).

### Attributes

| Attribute | Type | Description |
| --- | --- | --- |
| `leaf_index` | `int` | Zero-based record position in the original batch. |
| `record_count` | `int` | Positive batch size, bound into the root and used to verify proof shape. |
| `siblings` | `tuple[str, ...]` | Immutable sibling hashes from leaf toward root. |

### Methods

`MerkleProof(leaf_index, record_count, siblings)` requires an integer index
within a positive batch size and an immutable tuple of lowercase SHA-256
sibling hashes. Invalid fields raise `ValueError`. Proof verification checks
the path length and reconstructed commitment.

### Related functions

`create_merkle_proof(record_ids, leaf_index)` builds a proof for a valid index
in a nonempty immutable batch. `verify_merkle_proof(record_id, proof, *,
expected_root)` checks the path length, odd-level duplication, position, and
expected commitment. Mismatches return `False`. A singleton has no siblings.
`merkle_root(record_ids)` computes the commitment used by mined headers.
The exact tree encoding is in [README.md](../README.md#verify-payment-inclusion).

#### Payment inclusion and confirmations

`payment_confirmations()` in
[src/bitcoin_whitepaper/spv.py](../src/bitcoin_whitepaper/spv.py) combines a proof
with a supplied history of work headers:

```python
from bitcoin_whitepaper.merkle import create_merkle_proof, verify_merkle_proof
from bitcoin_whitepaper.spv import payment_confirmations

proof = create_merkle_proof(paid.work.record_ids, 1)
assert verify_merkle_proof(
    payment.record_id, proof,
    expected_root=paid.work.header.timestamp_header.content_hash,
)
headers = tuple(block.work.header for block in node.chain)
published_tip = node.tip  # Model a separately retained or trusted publication.
assert payment_confirmations(
    payment.record_id, proof, headers,
    block_hash=paid.block_hash, expected_tip=published_tip,
) == 1
```

It checks the full supplied header history and proof against the exact
containing header. The containing block counts as one confirmation and each
subsequent header adds one. Failure returns zero; invalid verifier targets raise
`ValueError`. The tip must be retained or trusted separately; this function does
not choose a network history or prescribe a confirmation threshold.

Inclusion establishes neither ownership nor current unspent status. Full nodes
continue validating complete bodies. Compact proof retention does not prune
full-node block storage in this model.
