# Bitcoin whitepaper in Python

## Goal

Build a small educational system incrementally, in whitepaper order.
The canonical reference is [Bitcoin: A Peer-to-Peer Electronic Cash System](https://bitcoin.org/bitcoin.pdf).

Prepare and review the plan before adding implementation files. Implement one
section at a time; each section gets a focused plan, runnable example where
applicable, and appropriate verification before moving to the next section.
For future sections, present the written section plan and wait for explicit user
approval before changing implementation files.

## Branch

`feat/bitcoin-whitepaper-python`, starting from the empty, unborn `main`.
There is no main commit to use as a branch point; do not create one implicitly.

## Scope and strategy

Use one shared Python package rather than twelve disconnected implementations.
Keep transaction and block values immutable. Keep node state in memory and use
explicit delivery for reproducible network examples. Use integer currency units,
canonical JSON, SHA-256 from hashlib, and secp256k1 signatures from cryptography.
Cryptographic primitives are library operations, never custom mathematics.

Introduce each component when its section needs it, evolving one current design.
Replace superseded representations and APIs as the model grows. Earlier section
implementations live in Git commits; current code, demos, tests, and class guides
need not preserve their interfaces. Do not build future sections in advance.

The current-API simplification is defined in
[.task/bitcoin-whitepaper/plans/2026-12-24-004.md](plans/2026-12-24-004.md).
It replaces the earlier proposal to retain and document compatibility APIs.

This is a teaching model with its own encoding, fixed easy work target, immediate
coinbase spending, fixed subsidy, and an in-process network. It does not implement
Bitcoin's wire format, script, live networking, difficulty adjustment, production
wallet storage, or full consensus rules. Never connect it to the Bitcoin network.

## Section sequence

| Section | Implementation deliverable | Verification |
| --- | --- | --- |
| 1. Introduction | Package, CLI, and learning map | Command lists the sections |
| 2. Transactions | Ownership signatures and immutable transaction records | Valid transfers accepted; altered transfers rejected |
| 3. Timestamp Server | Linked block headers | Parent and content commitments checked |
| 4. Proof-of-Work | Ordinary nonce search at an easy fixed target | Mined headers satisfy the configured target |
| 5. Network | Nodes, mempools, explicit broadcast, forks, synchronization | Peers converge and rejoin correctly |
| 6. Incentive | Coinbase subsidy and transaction fees | Excess rewards and duplicate issuance rejected |
| 7. Reclaiming Disk Space | Merkle branches and compact inclusion records | Records verify without full transaction bodies |
| 8. Simplified Payment Verification | Header chain and inclusion checks | Invalid headers and inclusion records rejected |
| 9. Combining and Splitting Value | Multiple inputs, recipients, and change | Integer value conservation |
| 10. Privacy | Fresh receiving keys | Independent public keys; no private keys in output |
| 11. Calculations | Explicit scope marker only | No attack-success calculations or hardness analysis |
| 12. Conclusion | End-to-end local payment example | Broadcast, confirmation, and inclusion verification |

Section 7 demonstrates compact proof retention; full-node storage pruning is a
separate concern and is not implemented. Section 11's attack-success calculations
are excluded. The CLI and learning map must show both limitations explicitly.

## Verification

Use standard-library unittest for behavioral tests. Exercise transaction
authorization, atomic validation, fees, forks, reorganization, synchronization,
Merkle proof shape, and header validation. Run the current demonstration through
both CLI entry points, then build/install and check it outside the checkout.
Add checks alongside the section that introduces the relevant behavior; avoid
tests that merely repeat declarations or implementation details.

## Delivery boundaries

- Finish the planning documents before implementation.
- Review the first section plan before writing the package scaffold.
- Complete and verify one section before starting the next.
- Document simplifications at the section where they matter.
- Commit only on an explicit commit request; never push.

## Session-plan index

| Session plan | Scope |
| --- | --- |
| [.task/bitcoin-whitepaper/plans/2026-12-19-001.md](plans/2026-12-19-001.md) | Section 1: project foundation and executable learning map |
| [.task/bitcoin-whitepaper/plans/2026-12-19-002.md](plans/2026-12-19-002.md) | Section 2: signed ownership transfers and chain verification |
| [.task/bitcoin-whitepaper/plans/2026-12-19-003.md](plans/2026-12-19-003.md) | Section 3: linked timestamp records and externally anchored history verification |
| [.task/bitcoin-whitepaper/plans/2026-12-19-004.md](plans/2026-12-19-004.md) | Section 4: bounded nonce mining and fixed-target proof-of-work verification |
| [.task/bitcoin-whitepaper/plans/2026-12-20-001.md](plans/2026-12-20-001.md) | Section 5: local peers, transfer pools, forks, reorganization, and synchronization |
| [.task/bitcoin-whitepaper/plans/2026-12-20-002.md](plans/2026-12-20-002.md) | Section 6: integer amounts, transaction fees, and validated miner rewards |
| [.task/bitcoin-whitepaper/plans/2026-12-22-001.md](plans/2026-12-22-001.md) | Section 7: Merkle commitments and compact inclusion records |
| [.task/bitcoin-whitepaper/plans/2026-12-22-002.md](plans/2026-12-22-002.md) | Section 8: header-chain verification and payment inclusion with confirmation counts |
| [.task/bitcoin-whitepaper/plans/2026-12-24-001.md](plans/2026-12-24-001.md) | Section 9: multiple inputs, independently spendable outputs, explicit change, and node validation |
| [.task/bitcoin-whitepaper/plans/2026-12-24-002.md](plans/2026-12-24-002.md) | Section 10: wallets managing multiple keys, fresh receiving and change keys, and public transaction links |
| [.task/bitcoin-whitepaper/plans/2026-12-24-003.md](plans/2026-12-24-003.md) | Earlier compatibility-documentation proposal, replaced by session 2026-12-24-004 |
| [.task/bitcoin-whitepaper/plans/2026-12-24-004.md](plans/2026-12-24-004.md) | Simplify current APIs, remove legacy representations and defaults, and document only the current design |
