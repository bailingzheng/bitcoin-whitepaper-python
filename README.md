# Bitcoin whitepaper in Python

A small educational implementation built one section at a time, following
[Bitcoin: A Peer-to-Peer Electronic Cash System](https://bitcoin.org/bitcoin.pdf).
The goal is to make the protocol's components runnable and understandable.

Section 1 provides the package, command-line entry points, and learning map.
Section 2 adds signed ownership transfers. Mining and network behavior come later.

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

Sections 1 and 2 are implemented. All other included sections are planned.

## Model boundaries

The planned model uses custom serialization, an easy fixed work target, a fixed
subsidy, immediate coinbase spending, and in-process message delivery. It is an
educational model, not a Bitcoin-compatible node or a production wallet. Bitcoin
wire formats, script, difficulty adjustment, live networking, and full consensus
rules are outside its scope.

The implementation roadmap is in
[.task/bitcoin-whitepaper/plan.md](.task/bitcoin-whitepaper/plan.md).
