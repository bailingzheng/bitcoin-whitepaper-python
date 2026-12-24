"""Run the current local payment demonstration."""

import argparse


def demonstrate_payments() -> None:
    """Demonstrate fresh keys, independently validated payments, and public links."""
    from .crypto import Wallet
    from .network import Node, broadcast_block, broadcast_transaction
    from .transactions import OutPoint, TransactionOutput, create_transaction

    alice, bob, carol = Wallet(), Wallet(), Wallet()
    mining_peer, validating_peer = Node(), Node()
    peers = (mining_peer, validating_peer)
    issued = mining_peer.mine_pending(
        alice.new_receiving_key(), timestamp=1_700_000_000
    )
    broadcast_block(issued, (validating_peer,))
    funding = OutPoint(issued.coinbase.record_id)
    bob_first, alice_change_first = bob.new_receiving_key(), alice.new_receiving_key()
    first = create_transaction(
        (funding,),
        (TransactionOutput(bob_first, 20), TransactionOutput(alice_change_first, 29)),
        (alice,), unspent={funding: issued.coinbase},
    )
    first_accepted = broadcast_transaction(first, peers)
    first_block = mining_peer.mine_pending(
        carol.new_receiving_key(), timestamp=1_700_000_060
    )
    broadcast_block(first_block, (validating_peer,))
    first_change = OutPoint(first.record_id, 1)
    bob_second, alice_change_second = bob.new_receiving_key(), alice.new_receiving_key()
    second = create_transaction(
        (first_change,),
        (TransactionOutput(bob_second, 10), TransactionOutput(alice_change_second, 18)),
        (alice,), unspent={first_change: first.outputs[1]},
    )
    second_accepted = broadcast_transaction(second, peers)
    second_block = mining_peer.mine_pending(
        carol.new_receiving_key(), timestamp=1_700_000_120
    )
    broadcast_block(second_block, (validating_peer,))
    references = (OutPoint(first.record_id, 0), OutPoint(second.record_id, 0))
    combined = create_transaction(
        references, (TransactionOutput(carol.new_receiving_key(), 29),), (bob, bob),
        unspent={references[0]: first.outputs[0], references[1]: second.outputs[0]},
    )
    combined_accepted = broadcast_transaction(combined, peers)
    combined_block = mining_peer.mine_pending(
        carol.new_receiving_key(), timestamp=1_700_000_180
    )
    broadcast_block(combined_block, (validating_peer,))

    print("Bitcoin whitepaper in Python")
    print("Alice, Bob, and Carol each use one wallet managing multiple key pairs.")
    print(f"Bob's receiving keys differ: {bob_first != bob_second}")
    print(f"First change uses a fresh key: {alice_change_first != issued.coinbase.owner_key}")
    print(f"Second change uses a fresh key: {alice_change_second != alice_change_first}")
    print(f"First payment: {first.record_id}; Bob: 20; change: 29; fee: 1")
    print(f"Second payment: {second.record_id}; Bob: 10; change: 18; fee: 1")
    print(f"Both payments accepted by both peers: {all(first_accepted + second_accepted)}")
    print(f"Bob combines two keys from one wallet: {all(combined_accepted)}")
    print(f"Combined payment: {combined.record_id}; Carol: 29; fee: 1")
    print(f"Miner rewards including fees: {first_block.coinbase.amount}, "
          f"{second_block.coinbase.amount}, {combined_block.coinbase.amount}")
    print(f"Peers agree on history: {mining_peer.chain == validating_peer.chain}")
    print("Public input references still link change spends and combined payments.")
    print("Fresh keys avoid receiving-key reuse; amounts and transaction grouping stay public.")
    print("Common input ownership is a heuristic; different owners can collaborate.")
    print("Participant names are local demo labels; transactions contain public keys and amounts.")



def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run local payments with fresh keys and independently validating peers."
    )
    parser.parse_args()
    demonstrate_payments()


if __name__ == "__main__":
    main()
