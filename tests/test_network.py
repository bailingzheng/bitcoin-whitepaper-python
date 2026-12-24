"""Independent validation, payment dependencies, forks, and pool recovery."""

from dataclasses import replace
import unittest
from typing import Any, cast

from bitcoin_whitepaper.crypto import Wallet
from bitcoin_whitepaper.network import (
    NetworkBlock, Node, broadcast_block, broadcast_transaction,
)
from bitcoin_whitepaper.pow import DEMO_TARGET, MAX_TARGET
from bitcoin_whitepaper.transactions import OutPoint, TransactionOutput, create_transaction
from support import fund, make_block, make_payment, reward


class NetworkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.alice, self.bob, self.carol = Wallet(), Wallet(), Wallet()
        self.alice_key = self.alice.new_receiving_key()
        self.bob_key = self.bob.new_receiving_key()
        self.carol_key = self.carol.new_receiving_key()
        self.a, self.base = fund((self.alice_key, self.alice_key))
        self.b = Node(target=MAX_TARGET)
        self.b.synchronize(self.a)
        self.root = self.base[-1]
        self.first = make_payment(self.base[0].coinbase, self.alice, self.bob_key)
        self.second = make_payment(self.first, self.bob, self.carol_key)
        self.conflict = make_payment(self.base[0].coinbase, self.alice, self.carol_key)

    def block(self, transactions=(), previous=None, *, timestamp=10):
        parent = self.root if previous is None else previous
        return make_block(reward(self.carol_key, parent), transactions, parent, timestamp=timestamp)

    def test_explicit_broadcast_and_confirmation(self) -> None:
        self.assertTrue(self.a.receive_transaction(self.first))
        self.assertEqual(self.b.mempool, ())
        self.assertEqual(broadcast_transaction(self.first, (self.b,)), (True,))
        block = self.a.mine_pending(self.carol_key, timestamp=2)
        self.assertEqual(broadcast_block(block, (self.b,)), (True,))
        self.assertEqual(self.a.chain, self.b.chain)
        self.assertEqual(self.b.mempool, ())

    def test_pool_rejects_duplicate_and_competing_spend(self) -> None:
        self.assertTrue(self.a.receive_transaction(self.first))
        self.assertFalse(self.a.receive_transaction(self.first))
        self.assertFalse(self.a.receive_transaction(self.conflict))
        self.assertEqual(self.a.mempool, (self.first,))

    def test_ordered_pool_dependencies_confirm_in_one_block(self) -> None:
        self.assertFalse(self.a.receive_transaction(self.second))
        self.assertTrue(self.a.receive_transaction(self.first))
        self.assertTrue(self.a.receive_transaction(self.second))
        block = self.a.mine_pending(self.carol_key, timestamp=2)
        self.assertEqual(block.transactions, (self.first, self.second))
        self.assertTrue(self.b.receive_block(block))

    def test_invalid_signatures_and_unknown_outputs_leave_pool_unchanged(self) -> None:
        item = self.first.inputs[0]
        for changed_input in (
            replace(item, signature=b"bad"),
            replace(item, previous_output=OutPoint("a" * 64)),
            replace(item, previous_output=OutPoint(item.previous_output.record_id, 1)),
        ):
            changed = replace(self.first, inputs=(changed_input,))
            self.assertFalse(self.a.receive_transaction(changed))
        self.assertEqual(self.a.mempool, ())

    def test_block_validation_is_independent_of_pool_preferences(self) -> None:
        self.a.receive_transaction(self.first)
        self.assertTrue(self.a.receive_block(self.block((self.conflict,))))
        self.assertEqual(self.a.mempool, ())
        self.assertFalse(self.a.receive_transaction(self.first))

    def test_unknown_parent_is_rejected_then_sync_recovers(self) -> None:
        first = self.block((self.first,))
        second = self.block((self.second,), first)
        self.assertTrue(self.a.receive_block(first))
        self.assertTrue(self.a.receive_block(second))
        self.assertFalse(self.b.receive_block(second))
        self.assertEqual(self.b.chain, self.base)
        self.b.synchronize(self.a)
        self.assertEqual(self.b.chain, self.a.chain)
        self.b.synchronize(self.a)
        self.assertEqual(self.b.chain, self.a.chain)

    def test_equal_forks_keep_first_seen_tip_until_one_extends(self) -> None:
        left = self.block((self.first,))
        right = self.block((self.conflict,), timestamp=11)
        self.a.receive_block(left)
        self.b.receive_block(right)
        self.assertTrue(self.a.receive_block(right))
        self.assertTrue(self.b.receive_block(left))
        self.assertEqual(self.a.tip, left.block_hash)
        self.assertEqual(self.b.tip, right.block_hash)
        following = make_payment(self.conflict, self.carol, self.bob_key)
        extension = self.block((following,), right, timestamp=12)
        self.assertTrue(self.a.receive_block(extension))
        self.assertTrue(self.b.receive_block(extension))
        self.assertEqual(self.a.chain, self.b.chain)
        self.assertFalse(self.a.receive_transaction(self.second))

    def test_reorganization_restores_disconnected_transactions_and_children(self) -> None:
        old = self.block((self.first,))
        self.a.receive_block(old)
        self.a.receive_transaction(self.second)
        independent = make_payment(self.base[1].coinbase, self.alice, self.bob_key)
        fork = self.block((independent,), timestamp=11)
        extension = self.block((), fork, timestamp=12)
        self.assertTrue(self.a.receive_block(fork))
        self.assertTrue(self.a.receive_block(extension))
        self.assertEqual(self.a.mempool, (self.first, self.second))
        recovered = self.a.mine_pending(self.carol_key, timestamp=13)
        self.assertEqual(recovered.transactions, (self.first, self.second))

    def test_reorganization_drops_conflicts_and_keeps_unrelated_pending_spends(self) -> None:
        self.a.receive_block(self.block((self.first,)))
        self.a.receive_transaction(self.second)
        unrelated = make_payment(self.base[1].coinbase, self.alice, self.bob_key)
        self.a.receive_transaction(unrelated)
        fork = self.block((self.conflict,), timestamp=11)
        self.a.receive_block(fork)
        self.a.receive_block(self.block((), fork, timestamp=12))
        self.assertEqual(self.a.mempool, (unrelated,))

    def test_invalid_blocks_are_atomic_and_do_not_poison_valid_delivery(self) -> None:
        self.a.receive_transaction(self.first)
        valid = self.block((self.first,))
        bad_signature = replace(self.second, inputs=(replace(self.second.inputs[0], signature=b"bad"),))
        for block in (
            replace(valid, transactions=(self.conflict,)),
            self.block((self.first, bad_signature)),
            self.block((self.first, self.conflict)),
            self.block((self.first, self.first)),
            self.block((self.second, self.first)),
        ):
            self.assertFalse(self.a.receive_block(block))
            self.assertEqual(self.a.chain, self.base)
            self.assertEqual(self.a.mempool, (self.first,))
        self.assertTrue(self.a.receive_block(valid))
        self.assertFalse(self.a.receive_block(valid))
        self.assertFalse(self.a.receive_block(self.block((self.first,), valid)))

    def test_changed_work_body_is_rejected(self) -> None:
        valid = self.block((self.first,))
        changed_work = replace(valid.work, record_ids=(valid.coinbase.record_id, self.conflict.record_id))
        self.assertFalse(self.a.receive_block(NetworkBlock(changed_work, (self.conflict,), valid.coinbase)))

    def test_target_is_enforced_during_synchronization(self) -> None:
        strict = Node(target=DEMO_TARGET)
        strict.synchronize(self.a)
        self.assertEqual(strict.chain, ())

    def test_sync_replays_all_valid_branches_but_does_not_copy_pool(self) -> None:
        left, right = self.block((self.first,)), self.block((self.conflict,), timestamp=11)
        self.a.receive_block(left)
        self.a.receive_block(right)
        self.a.receive_transaction(self.second)
        outsider = Node(target=MAX_TARGET)
        outsider.synchronize(self.a)
        self.assertEqual(outsider.chain, self.a.chain)
        self.assertEqual(outsider.mempool, ())
        following = make_payment(self.conflict, self.carol, self.bob_key)
        self.assertTrue(outsider.receive_block(self.block((following,), right, timestamp=12)))

    def test_invalid_targets_are_rejected(self) -> None:
        for target in (0, -1, True, MAX_TARGET + 1, 1.5, "target"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                Node(target=cast(int, target))

    def test_empty_pool_mines_only_the_coinbase(self) -> None:
        block = self.a.mine_pending(self.carol_key, timestamp=2)
        self.assertEqual(block.transactions, ())
        self.assertEqual(block.work.record_ids, (block.coinbase.record_id,))

    def test_mining_failure_preserves_pool_and_chain(self) -> None:
        self.a.receive_transaction(self.first)
        for key, attempts in ((self.carol_key, 0), (b"bad", 1)):
            with self.assertRaises(ValueError):
                self.a.mine_pending(key, timestamp=2, max_attempts=attempts)
        self.assertEqual(self.a.mempool, (self.first,))
        self.assertEqual(self.a.chain, self.base)

    def test_malformed_deliveries_and_mutable_block_bodies_are_rejected(self) -> None:
        self.assertFalse(self.a.receive_transaction(cast(Any, None)))
        self.assertFalse(self.a.receive_block(cast(Any, None)))
        block = self.block((self.first,))
        for changes in (
            {"work": None}, {"transactions": [self.first]},
            {"transactions": (None,)}, {"coinbase": None},
        ):
            with self.assertRaises(ValueError):
                replace(block, **changes)
        self.assertEqual(self.a.chain, self.base)
        self.assertEqual(self.a.mempool, ())

    def split(self):
        references = tuple(OutPoint(block.coinbase.record_id) for block in self.base)
        return create_transaction(
            references,
            (TransactionOutput(self.bob_key, 70), TransactionOutput(self.alice_key, 28)),
            (self.alice, self.alice),
            unspent={reference: block.coinbase for reference, block in zip(references, self.base)},
        )

    def test_split_outputs_spend_independently_and_collect_all_fees(self) -> None:
        payment = self.split()
        self.a.receive_transaction(payment)
        self.assertTrue(self.b.receive_block(self.a.mine_pending(self.carol_key, timestamp=2)))
        children = (
            make_payment(payment, self.bob, self.carol_key, index=0, fee=1),
            make_payment(payment, self.alice, self.carol_key, index=1, fee=1),
        )
        for child in children:
            self.assertEqual(broadcast_transaction(child, (self.a, self.b)), (True, True))
        block = self.a.mine_pending(self.carol_key, timestamp=3)
        self.assertEqual(block.coinbase.amount, 52)
        self.assertTrue(self.b.receive_block(block))

    def test_reorganization_restores_split_and_both_children(self) -> None:
        payment = self.split()
        self.a.receive_block(self.block((payment,)))
        children = (make_payment(payment, self.bob, self.carol_key),
                    make_payment(payment, self.alice, self.carol_key, index=1))
        for child in children:
            self.a.receive_transaction(child)
        fork = self.block((), timestamp=11)
        self.a.receive_block(fork)
        self.a.receive_block(self.block((), fork, timestamp=12))
        self.assertEqual(self.a.mempool, (payment,) + children)
        self.assertTrue(self.b.receive_block(fork))
        self.b.synchronize(self.a)
        self.assertTrue(self.b.receive_block(self.a.mine_pending(self.carol_key, timestamp=13)))

    def test_reorganization_drops_partial_input_conflict_without_consuming_other_input(self) -> None:
        payment = self.split()
        self.a.receive_block(self.block((payment,)))
        self.a.receive_transaction(make_payment(payment, self.bob, self.carol_key))
        conflict = make_payment(self.base[1].coinbase, self.alice, self.carol_key)
        fork = self.block((conflict,), timestamp=11)
        self.a.receive_block(fork)
        self.a.receive_block(self.block((), fork, timestamp=12))
        self.assertEqual(self.a.mempool, ())
        self.assertTrue(self.a.receive_transaction(self.first))


if __name__ == "__main__":
    unittest.main()
