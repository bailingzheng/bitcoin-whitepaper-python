"""Behavior of explicitly delivered transfers, forks, and peer synchronization."""

import unittest
from dataclasses import replace

from bitcoin_whitepaper.crypto import Wallet
from bitcoin_whitepaper.network import (
    NetworkBlock, Node, broadcast_block, broadcast_transfer,
)
from bitcoin_whitepaper.pow import DEMO_TARGET, MAX_TARGET, mine_block
from bitcoin_whitepaper.timestamps import ZERO_HASH
from bitcoin_whitepaper.transactions import (
    BLOCK_SUBSIDY, Coinbase, OwnershipAnchor, Transfer, create_transfer,
)


class NetworkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.alice, self.bob, self.carol = Wallet(), Wallet(), Wallet()
        self.anchor = OwnershipAnchor("coin", self.alice.public_key)
        self.other = OwnershipAnchor("other-coin", self.alice.public_key)
        self.anchors = (self.anchor, self.other)
        self.a = self.node()
        self.b = self.node()
        self.first = create_transfer(self.anchor, self.bob.public_key, self.alice)
        self.second = create_transfer(self.first, self.carol.public_key, self.bob)
        self.conflict = create_transfer(self.anchor, self.carol.public_key, self.alice)

    def node(self) -> Node:
        return Node(self.anchors, target=MAX_TARGET)

    def block(
        self, transfers: tuple[Transfer, ...], previous: NetworkBlock | None = None,
        *, timestamp: int = 0,
    ) -> NetworkBlock:
        coinbase = Coinbase(
            previous.coinbase.height + 1 if previous else 1,
            previous.block_hash if previous else ZERO_HASH,
            self.alice.public_key, BLOCK_SUBSIDY,
        )
        return NetworkBlock(
            mine_block(
                previous.work if previous else None,
                (coinbase.record_id,) + tuple(t.record_id for t in transfers),
                timestamp=timestamp, target=MAX_TARGET, max_attempts=1,
            ),
            transfers,
            coinbase,
        )

    def test_explicit_broadcast_and_confirmation(self) -> None:
        self.assertTrue(self.a.receive_transfer(self.first))
        self.assertEqual(self.b.mempool, ())
        self.assertEqual(broadcast_transfer(self.first, (self.b,)), (True,))
        block = self.a.mine_pending(self.alice.public_key, timestamp=0, max_attempts=1)
        self.assertEqual(self.b.chain, ())
        self.assertEqual(broadcast_block(block, (self.b,)), (True,))
        self.assertEqual(self.a.tip, self.b.tip)
        self.assertEqual(self.b.mempool, ())

    def test_pool_rejects_duplicate_and_competing_spend(self) -> None:
        self.assertTrue(self.a.receive_transfer(self.first))
        self.assertFalse(self.a.receive_transfer(self.first))
        self.assertFalse(self.a.receive_transfer(self.conflict))
        self.assertEqual(self.a.mempool, (self.first,))

    def test_pool_accepts_ordered_dependencies(self) -> None:
        self.assertFalse(self.a.receive_transfer(self.second))
        self.assertTrue(self.a.receive_transfer(self.first))
        self.assertTrue(self.a.receive_transfer(self.second))
        block = self.a.mine_pending(self.alice.public_key, timestamp=0, max_attempts=1)
        self.assertEqual(block.transfers, (self.first, self.second))
        self.assertTrue(self.b.receive_block(block))

    def test_invalid_signature_and_unknown_reference_do_not_change_pool(self) -> None:
        self.assertFalse(self.a.receive_transfer(replace(self.first, signature=b"bad")))
        self.assertFalse(self.a.receive_transfer(replace(self.first, previous_id="a" * 64)))
        self.assertEqual(self.a.mempool, ())

    def test_block_validation_is_independent_of_local_pool(self) -> None:
        self.a.receive_transfer(self.first)
        block = self.block((self.conflict,))
        self.assertTrue(self.a.receive_block(block))
        self.assertEqual(self.a.mempool, ())
        self.assertFalse(self.a.receive_transfer(self.first))

    def test_unknown_parent_is_rejected_then_synchronization_recovers(self) -> None:
        first = self.block((self.first,))
        second = self.block((self.second,), first)
        self.assertTrue(self.a.receive_block(first))
        self.assertTrue(self.a.receive_block(second))
        self.assertFalse(self.b.receive_block(second))
        self.assertEqual(self.b.chain, ())
        self.b.synchronize(self.a)
        self.assertEqual(self.b.chain, (first, second))
        self.b.synchronize(self.a)
        self.assertEqual(self.b.chain, (first, second))

    def test_equal_forks_keep_first_tip_and_extension_converges(self) -> None:
        left = self.block((self.first,))
        right = self.block((self.conflict,), timestamp=1)
        self.a.receive_block(left)
        self.b.receive_block(right)
        self.assertTrue(self.a.receive_block(right))
        self.assertTrue(self.b.receive_block(left))
        self.assertEqual(self.a.tip, left.block_hash)
        self.assertEqual(self.b.tip, right.block_hash)
        continuation = create_transfer(self.conflict, self.bob.public_key, self.carol)
        extension = self.block((continuation,), right, timestamp=2)
        self.assertTrue(self.a.receive_block(extension))
        self.assertTrue(self.b.receive_block(extension))
        self.assertEqual(self.a.chain, self.b.chain)
        self.assertFalse(self.a.receive_transfer(self.second))

    def test_reorganization_restores_disconnected_transfers_and_dependencies(self) -> None:
        old = self.block((self.first,))
        self.a.receive_block(old)
        self.a.receive_transfer(self.second)
        independent = create_transfer(self.other, self.bob.public_key, self.alice)
        fork = self.block((independent,), timestamp=1)
        following = create_transfer(independent, self.carol.public_key, self.bob)
        extension = self.block((following,), fork, timestamp=2)
        self.a.receive_block(fork)
        self.assertTrue(self.a.receive_block(extension))
        self.assertEqual(self.a.mempool, (self.first, self.second))
        recovered = self.a.mine_pending(self.alice.public_key, timestamp=3, max_attempts=1)
        self.assertEqual(recovered.transfers, (self.first, self.second))

    def test_invalid_block_is_atomic_and_does_not_poison_valid_delivery(self) -> None:
        self.a.receive_transfer(self.first)
        valid = self.block((self.first,))
        changed = replace(valid, transfers=(self.conflict,))
        self.assertFalse(self.a.receive_block(changed))
        self.assertEqual(self.a.chain, ())
        self.assertEqual(self.a.mempool, (self.first,))
        self.assertTrue(self.a.receive_block(valid))
        self.assertFalse(self.a.receive_block(valid))

    def test_reorganization_drops_pending_conflicts_but_keeps_unrelated_spends(self) -> None:
        old = self.block((self.first,))
        self.a.receive_block(old)
        self.a.receive_transfer(self.second)
        unrelated = create_transfer(self.other, self.bob.public_key, self.alice)
        self.a.receive_transfer(unrelated)
        fork = self.block((self.conflict,), timestamp=1)
        following = create_transfer(self.conflict, self.bob.public_key, self.carol)
        self.a.receive_block(fork)
        self.a.receive_block(self.block((following,), fork, timestamp=2))
        self.assertEqual(self.a.mempool, (unrelated,))

    def test_invalid_signature_in_block_rejects_entire_batch(self) -> None:
        bad = replace(self.second, signature=b"bad")
        self.assertFalse(self.a.receive_block(self.block((self.first, bad))))
        self.assertEqual(self.a.chain, ())
        self.assertTrue(self.a.receive_transfer(self.first))

    def test_double_spends_and_replays_are_rejected(self) -> None:
        self.assertFalse(self.a.receive_block(self.block((self.first, self.conflict))))
        self.assertFalse(self.a.receive_block(self.block((self.first, self.first))))
        first = self.block((self.first,))
        self.assertTrue(self.a.receive_block(first))
        self.assertFalse(self.a.receive_block(self.block((self.first,), first)))
        self.assertEqual(self.a.chain, (first,))

    def test_child_before_parent_in_batch_is_rejected(self) -> None:
        self.assertFalse(self.a.receive_block(self.block((self.second, self.first))))

    def test_changed_content_commitment_is_rejected(self) -> None:
        valid = self.block((self.first,))
        changed_work = replace(
            valid.work, record_ids=(valid.coinbase.record_id, self.conflict.record_id)
        )
        changed = NetworkBlock(changed_work, (self.conflict,), valid.coinbase)
        self.assertFalse(self.a.receive_block(changed))

    def test_receiver_enforces_its_target(self) -> None:
        strict = Node(self.anchors, target=DEMO_TARGET)
        self.assertFalse(strict.receive_block(self.block((self.first,))))

    def test_sync_retains_side_branches_and_checks_anchors(self) -> None:
        left = self.block((self.first,))
        right = self.block((self.conflict,), timestamp=1)
        self.a.receive_block(left)
        self.a.receive_block(right)
        self.b.synchronize(self.a)
        following = create_transfer(self.conflict, self.bob.public_key, self.carol)
        extension = self.block((following,), right, timestamp=2)
        self.assertTrue(self.b.receive_block(extension))
        outsider = Node((), target=MAX_TARGET)
        outsider.synchronize(self.b)
        self.assertEqual(outsider.chain, ())

    def test_sync_does_not_copy_peer_pool(self) -> None:
        self.a.receive_transfer(self.first)
        self.b.synchronize(self.a)
        self.assertEqual(self.b.mempool, ())

    def test_invalid_configuration_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            Node((self.anchor, self.anchor))
        with self.assertRaises(ValueError):
            Node((replace(self.anchor, owner_key=b"bad"),))
        for target in (0, True, MAX_TARGET + 1):
            with self.subTest(target=target), self.assertRaises(ValueError):
                Node(self.anchors, target=target)

    def test_empty_pool_mines_only_the_coinbase(self) -> None:
        block = self.a.mine_pending(self.alice.public_key, timestamp=0, max_attempts=1)
        self.assertEqual(block.transfers, ())
        self.assertEqual(block.work.record_ids, (block.coinbase.record_id,))
        self.assertEqual(block.coinbase.amount, BLOCK_SUBSIDY)

    def test_mining_failure_preserves_pool_and_chain(self) -> None:
        self.a.receive_transfer(self.first)
        with self.assertRaises(ValueError):
            self.a.mine_pending(self.alice.public_key, timestamp=0, max_attempts=0)
        self.assertEqual(self.a.mempool, (self.first,))
        self.assertEqual(self.a.chain, ())


if __name__ == "__main__":
    unittest.main()
