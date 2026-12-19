# Bitcoin whitepaper in Python

A small educational implementation built one section at a time, following
[Bitcoin: A Peer-to-Peer Electronic Cash System](https://bitcoin.org/bitcoin.pdf).
The goal is to make the protocol's components runnable and understandable.

Section 1 currently provides the package, command-line entry points, and learning
map. Transaction, mining, and network behavior will be introduced in later steps.

## Run

Use Python 3.11 or newer. From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m bitcoin_whitepaper
.venv/bin/bitcoin-whitepaper
```

Both commands display the same ordered section map. Use `--help` for usage.
There are no runtime dependencies for Section 1.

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

Only Section 1 is implemented. All other included sections are planned.

## Model boundaries

The planned model uses custom serialization, an easy fixed work target, a fixed
subsidy, immediate coinbase spending, and in-process message delivery. It is an
educational model, not a Bitcoin-compatible node or a production wallet. Bitcoin
wire formats, script, difficulty adjustment, live networking, and full consensus
rules are outside its scope.

The implementation roadmap is in
[.task/bitcoin-whitepaper/plan.md](.task/bitcoin-whitepaper/plan.md).
