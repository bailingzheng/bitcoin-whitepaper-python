"""Display the learning map or run an implemented section."""

import argparse


SECTIONS = (
    ("Introduction", "implemented: project foundation and learning map"),
    ("Transactions", "implemented: signed ownership transfers"),
    ("Timestamp Server", "implemented: linked timestamp batches"),
    ("Proof-of-Work", "implemented: bounded nonce mining"),
    ("Network", "implemented: local peers, forks, and synchronization"),
    ("Incentive", "implemented: issuance and transaction fees"),
    ("Reclaiming Disk Space", "implemented: compact proofs only; no full-node pruning"),
    ("Simplified Payment Verification", "implemented: headers and payment inclusion"),
    ("Combining and Splitting Value", "implemented: multiple inputs, outputs, and change"),
    ("Privacy", "planned"),
    ("Calculations", "excluded: attack-success calculations and hardness analysis"),
    ("Conclusion", "planned"),
)


def demonstrate_transactions() -> None:
    from .crypto import Wallet
    from .transactions import OwnershipAnchor, create_transfer, verify_chain

    alice, bob, carol = Wallet(), Wallet(), Wallet()
    anchor = OwnershipAnchor("section-2-demo-coin", alice.public_key)
    first = create_transfer(anchor, bob.public_key, alice)
    second = create_transfer(first, carol.public_key, bob)

    print("Section 2: Transactions")
    print("Initial ownership is an external demo fixture, not validated issuance.")
    print(f"Anchor: {anchor.record_id}")
    print(f"Alice -> Bob: {first.record_id}")
    print(f"Bob -> Carol: {second.record_id}")
    print(f"Chain authorization verified: {verify_chain(anchor, (first, second))}")
    print("Signatures alone cannot prove that no competing spend exists.")


def demonstrate_timestamps() -> None:
    from .crypto import Wallet
    from .timestamps import create_timestamp_block, verify_timestamp_chain
    from .transactions import OwnershipAnchor, create_transfer, verify_chain

    alice, bob, carol = Wallet(), Wallet(), Wallet()
    anchor = OwnershipAnchor("section-3-demo-coin", alice.public_key)
    first = create_transfer(anchor, bob.public_key, alice)
    second = create_transfer(first, carol.public_key, bob)
    batch1 = create_timestamp_block(
        None, (anchor.record_id, first.record_id), timestamp=1_700_000_000
    )
    batch2 = create_timestamp_block(
        batch1, (second.record_id,), timestamp=1_700_000_060
    )
    # Retaining this separately models publication; no publication service is used.
    published_tip = batch2.block_hash

    print("Section 3: Timestamp Server")
    print(f"Ownership authorization verified: {verify_chain(anchor, (first, second))}")
    print(f"Batch 1 at {batch1.header.timestamp}: {batch1.block_hash}")
    print(f"Batch 2 at {batch2.header.timestamp}: {batch2.block_hash}")
    print(f"Batch 2 parent: {batch2.header.previous_hash}")
    print(f"Published tip (retained separately): {published_tip}")
    print(
        "Timestamp chain verified: "
        f"{verify_timestamp_chain((batch1, batch2), expected_tip=published_tip)}"
    )
    print("Publication is modeled locally; clock accuracy and peer agreement are unverified.")


def demonstrate_proof_of_work() -> None:
    from .crypto import Wallet
    from .pow import DEMO_TARGET, mine_block, verify_mined_chain, verify_work
    from .transactions import OwnershipAnchor, create_transfer, verify_chain

    alice, bob, carol = Wallet(), Wallet(), Wallet()
    anchor = OwnershipAnchor("section-4-demo-coin", alice.public_key)
    first = create_transfer(anchor, bob.public_key, alice)
    second = create_transfer(first, carol.public_key, bob)
    block1 = mine_block(
        None, (anchor.record_id, first.record_id), timestamp=1_700_000_000
    )
    block2 = mine_block(block1, (second.record_id,), timestamp=1_700_000_060)
    published_tip = block2.block_hash

    print("Section 4: Proof-of-Work")
    print(f"Ownership authorization verified: {verify_chain(anchor, (first, second))}")
    print(f"Fixed teaching target: {DEMO_TARGET:064x}")
    for number, block in enumerate((block1, block2), start=1):
        print(f"Block {number} nonce: {block.header.nonce}")
        print(f"Block {number} hash: {block.block_hash}")
        print(f"Block {number} work verified: {verify_work(block.header)}")
    print(f"Block 2 parent: {block2.header.timestamp_header.previous_hash}")
    print(
        "Mined chain verified: "
        f"{verify_mined_chain((block1, block2), expected_tip=published_tip)}"
    )
    print("Local proof of work does not select a shared network history.")


def demonstrate_network() -> None:
    from .crypto import Wallet
    from .network import Node, broadcast_block, broadcast_transfer
    from .transactions import OwnershipAnchor, create_transfer

    alice, bob, carol = Wallet(), Wallet(), Wallet()
    anchor = OwnershipAnchor("section-5-demo-coin", alice.public_key)
    peers = tuple(Node((anchor,)) for _ in range(3))
    left, right, returning = peers
    first = create_transfer(anchor, bob.public_key, alice)
    alternative = create_transfer(anchor, carol.public_key, alice)
    broadcast_transfer(first, (left,))
    broadcast_transfer(alternative, (right,))
    left_block = left.mine_pending(alice.public_key, timestamp=1_700_000_000)
    right_block = right.mine_pending(carol.public_key, timestamp=1_700_000_001)
    broadcast_block(left_block, (right,))
    broadcast_block(right_block, (left,))

    print("Section 5: Network")
    print("Three local peers share externally trusted initial ownership.")
    print(f"Equal-length forks retain first-seen tips: {left.tip != right.tip}")
    continuation = create_transfer(alternative, bob.public_key, carol)
    broadcast_transfer(continuation, (right,))
    extension = right.mine_pending(carol.public_key, timestamp=1_700_000_060)
    broadcast_block(extension, (left,))
    print(f"Peers converge after branch extension: {left.tip == right.tip}")
    print(f"Returning peer missed both blocks: {not returning.chain}")
    returning.synchronize(left)
    print(f"All peers synchronized: {len({peer.tip for peer in peers}) == 1}")
    print(f"Shared tip: {left.tip}")
    print("Delivery is explicit and in memory; ties wait for further blocks.")


def demonstrate_incentive() -> None:
    from .crypto import Wallet
    from .network import Node, broadcast_block, broadcast_transfer
    from .transactions import BLOCK_SUBSIDY, create_transfer

    alice, bob, miner = Wallet(), Wallet(), Wallet()
    mining_peer, validating_peer = Node(()), Node(())
    first = mining_peer.mine_pending(alice.public_key, timestamp=1_700_000_000)
    broadcast_block(first, (validating_peer,))
    payment = create_transfer(first.coinbase, bob.public_key, alice, fee=2)
    broadcast_transfer(payment, (mining_peer, validating_peer))
    second = mining_peer.mine_pending(miner.public_key, timestamp=1_700_000_060)
    broadcast_block(second, (validating_peer,))

    print("Section 6: Incentive")
    print("Peers start with no external ownership anchors.")
    print(f"Initial reward to Alice: {first.coinbase.amount} example units")
    print(f"Alice -> Bob: {payment.amount} units; fee: 2 units; no change output")
    print(f"Next reward: subsidy {BLOCK_SUBSIDY} + fees 2 = {second.coinbase.amount}")
    print(f"Peers agree on history: {mining_peer.chain == validating_peer.chain}")
    print(f"Shared tip: {mining_peer.tip}")
    print("Rewards are spendable in the next block; no coinbase maturity delay.")


def demonstrate_reclaiming_disk_space() -> None:
    from .crypto import Wallet
    from .merkle import create_merkle_proof, verify_merkle_proof
    from .pow import mine_block, verify_work
    from .transactions import OwnershipAnchor, OwnershipRecord, create_transfer

    alice = Wallet()
    records: list[OwnershipRecord] = [
        OwnershipAnchor("section-7-demo-coin", alice.public_key)
    ]
    for _ in range(8):
        records.append(create_transfer(records[-1], alice.public_key, alice))
    record_ids = tuple(record.record_id for record in records)
    block = mine_block(None, record_ids, timestamp=1_700_000_000)
    payment, header = records[-1], block.header
    proof = create_merkle_proof(record_ids, len(records) - 1)
    retained_hash = header.block_hash
    del records, record_ids, block

    print("Section 7: Reclaiming Disk Space")
    print(f"Retained record: {payment.record_id}")
    print(f"Batch records: {proof.record_count}; retained sibling hashes: {len(proof.siblings)}")
    print(f"Mined header hash preserved: {header.block_hash == retained_hash}")
    print(f"Header work verified: {verify_work(header)}")
    print(
        "Inclusion verified without other record bodies: "
        f"{verify_merkle_proof(payment.record_id, proof, expected_root=header.timestamp_header.content_hash)}"
    )
    print("Inclusion alone does not validate ownership, amounts, or a selected chain.")
    print("Compact retention only; full nodes still retain complete blocks.")


def demonstrate_simplified_payment_verification() -> None:
    from .crypto import Wallet
    from .merkle import create_merkle_proof
    from .network import Node
    from .pow import verify_header_chain
    from .spv import payment_confirmations
    from .transactions import create_transfer

    alice, bob, miner = Wallet(), Wallet(), Wallet()
    node = Node(())
    issued = node.mine_pending(alice.public_key, timestamp=1_700_000_000)
    payment = create_transfer(issued.coinbase, bob.public_key, alice, fee=2)
    node.receive_transfer(payment)
    confirmed = node.mine_pending(miner.public_key, timestamp=1_700_000_060)
    node.mine_pending(miner.public_key, timestamp=1_700_000_120)
    headers = tuple(block.work.header for block in node.chain)
    proof = create_merkle_proof(confirmed.work.record_ids, 1)
    containing_hash = confirmed.block_hash
    # Retaining the published tip separately models the external trust input.
    published_tip = node.tip
    record_id = payment.record_id
    del node, issued, confirmed, payment

    confirmations = payment_confirmations(
        record_id, proof, headers,
        block_hash=containing_hash, expected_tip=published_tip,
    )
    mismatched = payment_confirmations(
        "0" * 64, proof, headers,
        block_hash=containing_hash, expected_tip=published_tip,
    )
    print("Section 8: Simplified Payment Verification")
    print(f"Retained headers: {len(headers)}; full block bodies discarded")
    print(f"Published tip (retained separately): {published_tip}")
    print(f"Header chain verified: {verify_header_chain(headers, expected_tip=published_tip)}")
    print(f"Payment: {record_id}")
    print(f"Payment confirmations: {confirmations}")
    print(f"Mismatched payment rejected: {mismatched == 0}")
    print("The supplied tip must be trusted separately; no network history is selected.")
    print("Inclusion does not check signatures, amounts, rewards, or unspent status.")


def demonstrate_combining_splitting() -> None:
    from .crypto import Wallet
    from .network import Node, broadcast_block, broadcast_transfer
    from .transactions import OutPoint, TransactionOutput, create_transaction

    alice, bob, carol = Wallet(), Wallet(), Wallet()
    mining_peer, validating_peer = Node(()), Node(())
    peers = (mining_peer, validating_peer)
    first = mining_peer.mine_pending(alice.public_key, timestamp=1_700_000_000)
    broadcast_block(first, (validating_peer,))
    second = mining_peer.mine_pending(alice.public_key, timestamp=1_700_000_060)
    broadcast_block(second, (validating_peer,))
    payment = create_transaction(
        (OutPoint(first.coinbase.record_id), OutPoint(second.coinbase.record_id)),
        (TransactionOutput(bob.public_key, 70), TransactionOutput(alice.public_key, 28)),
        (alice, alice),
    )
    accepted = broadcast_transfer(payment, peers)
    confirmed = mining_peer.mine_pending(carol.public_key, timestamp=1_700_000_120)
    broadcast_block(confirmed, (validating_peer,))

    print("Section 9: Combining and Splitting Value")
    print("Two inputs: 50 + 50 = 100 example units")
    print("Outputs: Bob receives 70; Alice receives 28 change; fee: 2")
    print(f"Payment: {payment.record_id}")
    print(f"Payment accepted by both peers: {all(accepted)}")
    print(f"Miner reward including fee: {confirmed.coinbase.amount}")
    for index, (owner, amount) in enumerate(((bob, 70), (alice, 28))):
        spend = create_transaction(
            (OutPoint(payment.record_id, index),),
            (TransactionOutput(carol.public_key, amount - 1),), (owner,),
        )
        results = broadcast_transfer(spend, peers)
        print(f"Output {index} independently spent: {all(results)}; fee: 1")
        print(f"Spend of output {index}: {spend.record_id}")
    following = mining_peer.mine_pending(carol.public_key, timestamp=1_700_000_180)
    broadcast_block(following, (validating_peer,))
    print(f"Next miner reward including both fees: {following.coinbase.amount}")
    print(f"Peers agree on history: {mining_peer.chain == validating_peer.chain}")
    print("Change is explicit; unallocated input value becomes the fee.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "An educational Bitcoin whitepaper model, built one section at a time. "
            "The planned model uses custom serialization and is not a "
            "Bitcoin-compatible node. Run without arguments to see the section map."
        )
    )
    parser.add_argument(
        "--section", type=int, choices=(2, 3, 4, 5, 6, 7, 8, 9),
        help="run an implemented section demo",
    )
    arguments = parser.parse_args()
    if arguments.section == 2:
        demonstrate_transactions()
        return
    if arguments.section == 3:
        demonstrate_timestamps()
        return
    if arguments.section == 4:
        demonstrate_proof_of_work()
        return
    if arguments.section == 5:
        demonstrate_network()
        return
    if arguments.section == 6:
        demonstrate_incentive()
        return
    if arguments.section == 7:
        demonstrate_reclaiming_disk_space()
        return
    if arguments.section == 8:
        demonstrate_simplified_payment_verification()
        return
    if arguments.section == 9:
        demonstrate_combining_splitting()
        return
    print("Bitcoin whitepaper in Python")
    print("Learn how signatures, shared history, and independent validation fit together.")
    print("Explore signed transfers, timestamp batches, proof of work, and local peers.")
    print()
    for number, (title, status) in enumerate(SECTIONS, start=1):
        print(f"{number:2}. {title} [{status}]")


if __name__ == "__main__":
    main()
