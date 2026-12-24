"""Value conservation, miner rewards, and branch-specific issuance rules."""

import unittest
from dataclasses import replace
from typing import cast

from bitcoin_whitepaper.crypto import Wallet
from bitcoin_whitepaper.network import NetworkBlock, Node, broadcast_block
from bitcoin_whitepaper.pow import MAX_TARGET
from bitcoin_whitepaper.transactions import (
    BLOCK_SUBSIDY, Coinbase, OutPoint, TransactionOutput, create_transaction,
)
from support import make_block, make_payment, reward


class IncentiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.alice, self.bob, self.miner = (Wallet(), Wallet(), Wallet())
        self.alice_key = self.alice.new_receiving_key()
        self.bob_key = self.bob.new_receiving_key()
        self.miner_key = self.miner.new_receiving_key()
        self.node = Node(target=MAX_TARGET)

    def bootstrap(self) -> NetworkBlock:
        return self.node.mine_pending(self.alice_key, timestamp=0, max_attempts=1)

    def test_empty_nodes_bootstrap_and_validate_rewards_independently(self) -> None:
        first = self.bootstrap()
        peer = Node(target=MAX_TARGET)
        self.assertEqual(broadcast_block(first, (peer,)), (True,))
        self.assertEqual(first.coinbase.amount, BLOCK_SUBSIDY)
        self.assertEqual(first.coinbase.height, 1)
        payment = make_payment(first.coinbase, self.alice, self.bob_key)
        self.assertTrue(self.node.receive_transaction(payment))
        self.assertTrue(peer.receive_transaction(payment))

    def test_miner_claims_subsidy_and_all_fees_from_ordered_transactions(self) -> None:
        first = self.bootstrap()
        payment = make_payment(first.coinbase, self.alice, self.bob_key, fee=3)
        onward = make_payment(payment, self.bob, self.alice_key, fee=2)
        self.node.receive_transaction(payment)
        self.node.receive_transaction(onward)
        second = self.node.mine_pending(self.miner_key, timestamp=1, max_attempts=1)
        self.assertEqual(second.transactions, (payment, onward))
        self.assertEqual(payment.outputs[0].amount, BLOCK_SUBSIDY - 3)
        self.assertEqual(onward.outputs[0].amount, BLOCK_SUBSIDY - 5)
        self.assertEqual(second.coinbase.amount, BLOCK_SUBSIDY + 5)
        self.assertEqual(second.coinbase.owner_key, self.miner_key)
        self.assertEqual(second.work.record_ids[0], second.coinbase.record_id)
        reward_spend = make_payment(second.coinbase, self.miner, self.bob_key)
        self.assertTrue(self.node.receive_transaction(reward_spend))

    def test_reward_spend_confirms_in_the_next_block_without_maturity_delay(self) -> None:
        first = self.bootstrap()
        payment = make_payment(first.coinbase, self.alice, self.bob_key, fee=1)
        self.node.receive_transaction(payment)
        second = self.node.mine_pending(self.miner_key, timestamp=1, max_attempts=1)
        self.assertEqual(self.node.chain, (first, second))
        self.assertFalse(self.node.receive_transaction(payment))
        recipient_spend = make_payment(payment, self.bob, self.alice_key)
        self.assertTrue(self.node.receive_transaction(recipient_spend))

    def test_reward_cannot_be_spent_in_its_own_block(self) -> None:
        coinbase = reward(self.alice_key)
        payment = make_payment(coinbase, self.alice, self.bob_key)
        self.assertFalse(self.node.receive_block(make_block(coinbase, (payment,))))
        self.assertEqual(self.node.chain, ())

    def test_underclaimed_and_zero_rewards_are_accepted(self) -> None:
        for amount in (0, BLOCK_SUBSIDY - 1):
            with self.subTest(amount=amount):
                node = Node(target=MAX_TARGET)
                coinbase = replace(reward(self.alice_key), amount=amount)
                self.assertTrue(node.receive_block(make_block(coinbase)))
                if amount == 0:
                    with self.assertRaises(ValueError):
                        make_payment(coinbase, self.alice, self.bob_key)

    def test_excessive_subsidy_is_rejected(self) -> None:
        coinbase = replace(reward(self.alice_key), amount=BLOCK_SUBSIDY + 1)
        self.assertFalse(self.node.receive_block(make_block(coinbase)))
        self.assertEqual(self.node.chain, ())

    def test_fee_limit_is_computed_from_candidate_branch_not_local_pool(self) -> None:
        first = self.bootstrap()
        pending = make_payment(first.coinbase, self.alice, self.bob_key, fee=3)
        candidate = make_payment(first.coinbase, self.alice, self.miner_key, fee=1)
        self.node.receive_transaction(pending)
        excessive = replace(reward(self.alice_key, first), amount=BLOCK_SUBSIDY + 3)
        self.assertFalse(self.node.receive_block(make_block(excessive, (candidate,), first)))
        self.assertEqual(self.node.chain, (first,))
        self.assertEqual(self.node.mempool, (pending,))
        valid = replace(excessive, amount=BLOCK_SUBSIDY + 1)
        self.assertTrue(self.node.receive_block(make_block(valid, (candidate,), first)))
        self.assertEqual(self.node.mempool, ())

    def test_wrong_reward_height_is_rejected(self) -> None:
        wrong = replace(reward(self.alice_key), height=2)
        self.assertFalse(self.node.receive_block(make_block(wrong)))

    def test_reward_parent_must_match_the_branch(self) -> None:
        wrong = replace(reward(self.alice_key), previous_hash='a' * 64)
        self.assertFalse(self.node.receive_block(make_block(wrong)))

    def test_malformed_reward_key_is_rejected_even_if_the_work_is_valid(self) -> None:
        wrong = replace(reward(self.alice_key), owner_key=b'bad')
        self.assertFalse(self.node.receive_block(make_block(wrong)))

    def test_network_block_requires_exactly_one_separate_coinbase(self) -> None:
        valid = make_block(reward(self.alice_key))
        with self.assertRaises(ValueError):
            replace(valid, coinbase=cast(Coinbase, None))
        with self.assertRaises(ValueError):
            replace(valid, coinbase=(valid.coinbase, valid.coinbase))
        with self.assertRaises(ValueError):
            replace(valid, transactions=(valid.coinbase,))

    def test_changing_reward_body_without_remining_is_rejected(self) -> None:
        valid = make_block(reward(self.alice_key))
        changed = replace(valid, coinbase=replace(valid.coinbase, amount=1))
        self.assertFalse(self.node.receive_block(changed))
        self.assertTrue(self.node.receive_block(valid))

    def test_duplicate_issuance_is_rejected_after_the_original_reward_is_spent(self) -> None:
        first = self.bootstrap()
        payment = make_payment(first.coinbase, self.alice, self.bob_key)
        self.node.receive_transaction(payment)
        second = self.node.mine_pending(self.miner_key, timestamp=1, max_attempts=1)
        replay = make_block(first.coinbase, previous=second, timestamp=2)
        self.assertFalse(self.node.receive_block(replay))
        self.assertEqual(self.node.chain, (first, second))

    def test_same_height_rewards_on_different_parents_are_branch_specific(self) -> None:
        left = make_block(reward(self.alice_key))
        right = make_block(reward(self.alice_key), timestamp=1)
        left_reward = reward(self.alice_key, left)
        right_reward = reward(self.alice_key, right)
        self.assertNotEqual(left_reward.record_id, right_reward.record_id)
        self.assertTrue(self.node.receive_block(left))
        self.assertTrue(self.node.receive_block(right))
        self.assertTrue(self.node.receive_block(make_block(left_reward, previous=left)))
        self.assertTrue(self.node.receive_block(make_block(right_reward, previous=right)))

    def test_reorganization_drops_confirmed_and_pending_spends_of_old_rewards(self) -> None:
        first = self.bootstrap()
        payment = make_payment(first.coinbase, self.alice, self.bob_key, fee=1)
        self.node.receive_transaction(payment)
        second = self.node.mine_pending(self.miner_key, timestamp=1, max_attempts=1)
        pending = make_payment(payment, self.bob, self.alice_key)
        pending_reward = make_payment(second.coinbase, self.miner, self.alice_key)
        self.node.receive_transaction(pending)
        self.node.receive_transaction(pending_reward)
        peer = Node(target=MAX_TARGET)
        for timestamp in (2, 3, 4):
            peer.mine_pending(self.bob_key, timestamp=timestamp, max_attempts=1)
        self.node.synchronize(peer)
        self.assertEqual(self.node.chain, peer.chain)
        self.assertEqual(self.node.mempool, ())
        self.assertFalse(self.node.receive_transaction(payment))
        self.assertFalse(self.node.receive_transaction(pending_reward))
        current_reward = make_payment(peer.chain[-1].coinbase, self.bob, self.alice_key)
        self.assertTrue(self.node.receive_transaction(current_reward))

    def test_block_cannot_spend_a_reward_from_its_sibling_branch(self) -> None:
        left = self.bootstrap()
        right_reward = replace(reward(self.alice_key), owner_key=self.bob_key)
        right = make_block(right_reward, timestamp=1)
        self.assertTrue(self.node.receive_block(right))
        payment = make_payment(left.coinbase, self.alice, self.miner_key)
        self.assertFalse(self.node.receive_block(make_block(reward(self.alice_key, right), (payment,), right)))

    def test_rejected_miner_keys_leave_pending_transactions_untouched(self) -> None:
        first = self.bootstrap()
        payment = make_payment(first.coinbase, self.alice, self.bob_key)
        self.node.receive_transaction(payment)
        with self.assertRaises(ValueError):
            self.node.mine_pending(b'bad', timestamp=1)
        self.assertEqual(self.node.chain, (first,))
        self.assertEqual(self.node.mempool, (payment,))

    def test_coinbase_constructor_rejects_invalid_scalar_fields(self) -> None:
        coinbase = reward(self.alice_key)
        for height in (0, -1, True, False, 1.5, '1'):
            with self.subTest(height=height), self.assertRaises(ValueError):
                replace(coinbase, height=height)
        for amount in (-1, True, False, 1.5, '50'):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                replace(coinbase, amount=amount)
        with self.assertRaises(ValueError):
            replace(coinbase, previous_hash='bad')
        with self.assertRaises(ValueError):
            replace(coinbase, owner_key=bytearray(self.alice_key))

    def test_reward_commitment_must_appear_first_and_once(self) -> None:
        first = self.bootstrap()
        payment = make_payment(first.coinbase, self.alice, self.bob_key)
        coinbase = reward(self.miner_key, first)
        for ids in (
            (payment.record_id,),
            (payment.record_id, coinbase.record_id),
            (coinbase.record_id, coinbase.record_id, payment.record_id),
        ):
            self.assertFalse(self.node.receive_block(make_block(
                coinbase, (payment,), first, record_ids=ids,
            )))
            self.assertEqual(self.node.chain, (first,))
        self.assertTrue(self.node.receive_block(make_block(coinbase, (payment,), first)))

    def test_reward_requires_the_recipients_signature(self) -> None:
        first = self.bootstrap()
        payment = make_payment(first.coinbase, self.alice, self.bob_key)
        signature = self.miner.sign(payment.signing_message(0), public_key=self.miner_key)
        changed = replace(payment, inputs=(replace(payment.inputs[0], signature=signature),))
        self.assertFalse(self.node.receive_transaction(changed))
        with self.assertRaises(ValueError):
            make_payment(first.coinbase, self.miner, self.bob_key)
        self.assertTrue(self.node.receive_transaction(payment))

    def test_zero_reward_can_be_combined_without_creating_value(self) -> None:
        zero = reward(self.alice_key, amount=0)
        first = make_block(zero)
        self.assertTrue(self.node.receive_block(first))
        second = self.node.mine_pending(self.alice_key, timestamp=1)
        refs = (OutPoint(zero.record_id), OutPoint(second.coinbase.record_id))
        inflated = create_transaction(
            (refs[0],), (TransactionOutput(self.bob_key, 1),), (self.alice,),
            unspent={refs[0]: zero},
        )
        self.assertFalse(self.node.receive_transaction(inflated))
        transaction = create_transaction(
            refs, (TransactionOutput(self.bob_key, 49),), (self.alice, self.alice),
            unspent={refs[0]: zero, refs[1]: second.coinbase},
        )
        self.assertTrue(self.node.receive_transaction(transaction))
        block = self.node.mine_pending(self.miner_key, timestamp=2)
        self.assertEqual(block.coinbase.amount, 51)

if __name__ == '__main__':
    unittest.main()
