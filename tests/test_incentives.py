"""Value conservation, miner rewards, and branch-specific issuance rules."""

import unittest
from dataclasses import replace
from typing import cast

from bitcoin_whitepaper.crypto import Wallet
from bitcoin_whitepaper.network import NetworkBlock, Node, broadcast_block
from bitcoin_whitepaper.pow import MAX_TARGET, mine_block
from bitcoin_whitepaper.timestamps import ZERO_HASH
from bitcoin_whitepaper.transactions import (
    BLOCK_SUBSIDY,
    Coinbase,
    OwnershipAnchor,
    Transfer,
    create_transfer,
    verify_transfer,
)


class IncentiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.alice, self.bob, self.miner = Wallet(), Wallet(), Wallet()
        self.node = Node((), target=MAX_TARGET)

    def block(
        self, coinbase: Coinbase, transfers: tuple[Transfer, ...] = (),
        previous: NetworkBlock | None = None, *, timestamp: int = 0,
        record_ids: tuple[str, ...] | None = None,
    ) -> NetworkBlock:
        ids = (coinbase.record_id,) + tuple(t.record_id for t in transfers)
        work = mine_block(
            previous.work if previous else None,
            ids if record_ids is None else record_ids,
            timestamp=timestamp, target=MAX_TARGET, max_attempts=1,
        )
        return NetworkBlock(work, transfers, coinbase)

    def reward(self, previous: NetworkBlock | None = None) -> Coinbase:
        return Coinbase(
            previous.coinbase.height + 1 if previous else 1,
            previous.block_hash if previous else ZERO_HASH,
            self.alice.public_key, BLOCK_SUBSIDY,
        )

    def bootstrap(self) -> NetworkBlock:
        return self.node.mine_pending(
            self.alice.public_key, timestamp=0, max_attempts=1
        )

    def test_empty_nodes_bootstrap_and_validate_rewards_independently(self) -> None:
        first = self.bootstrap()
        peer = Node((), target=MAX_TARGET)
        self.assertEqual(broadcast_block(first, (peer,)), (True,))
        self.assertEqual(first.coinbase.amount, BLOCK_SUBSIDY)
        self.assertEqual(first.coinbase.height, 1)
        payment = create_transfer(first.coinbase, self.bob.public_key, self.alice)
        self.assertTrue(self.node.receive_transfer(payment))
        self.assertTrue(peer.receive_transfer(payment))

    def test_miner_claims_subsidy_and_all_fees_from_ordered_transfers(self) -> None:
        first = self.bootstrap()
        payment = create_transfer(first.coinbase, self.bob.public_key, self.alice, fee=3)
        onward = create_transfer(payment, self.alice.public_key, self.bob, fee=2)
        self.node.receive_transfer(payment)
        self.node.receive_transfer(onward)
        second = self.node.mine_pending(self.miner.public_key, timestamp=1, max_attempts=1)
        self.assertEqual(second.transfers, (payment, onward))
        self.assertEqual(payment.amount, BLOCK_SUBSIDY - 3)
        self.assertEqual(onward.amount, BLOCK_SUBSIDY - 5)
        self.assertEqual(second.coinbase.amount, BLOCK_SUBSIDY + 5)
        self.assertEqual(second.coinbase.owner_key, self.miner.public_key)
        self.assertEqual(second.work.record_ids[0], second.coinbase.record_id)
        reward_spend = create_transfer(second.coinbase, self.bob.public_key, self.miner)
        self.assertTrue(self.node.receive_transfer(reward_spend))

    def test_reward_spend_confirms_in_the_next_block_without_maturity_delay(self) -> None:
        first = self.bootstrap()
        payment = create_transfer(first.coinbase, self.bob.public_key, self.alice, fee=1)
        self.node.receive_transfer(payment)
        second = self.node.mine_pending(self.miner.public_key, timestamp=1, max_attempts=1)
        self.assertEqual(self.node.chain, (first, second))
        self.assertFalse(self.node.receive_transfer(payment))
        recipient_spend = create_transfer(payment, self.alice.public_key, self.bob)
        self.assertTrue(self.node.receive_transfer(recipient_spend))

    def test_reward_cannot_be_spent_in_its_own_block(self) -> None:
        coinbase = self.reward()
        payment = create_transfer(coinbase, self.bob.public_key, self.alice)
        self.assertFalse(self.node.receive_block(self.block(coinbase, (payment,))))
        self.assertEqual(self.node.chain, ())

    def test_underclaimed_and_zero_rewards_are_accepted(self) -> None:
        for amount in (0, BLOCK_SUBSIDY - 1):
            with self.subTest(amount=amount):
                node = Node((), target=MAX_TARGET)
                coinbase = replace(self.reward(), amount=amount)
                self.assertTrue(node.receive_block(self.block(coinbase)))
                if amount == 0:
                    with self.assertRaises(ValueError):
                        create_transfer(coinbase, self.bob.public_key, self.alice)

    def test_excessive_subsidy_is_rejected(self) -> None:
        coinbase = replace(self.reward(), amount=BLOCK_SUBSIDY + 1)
        self.assertFalse(self.node.receive_block(self.block(coinbase)))
        self.assertEqual(self.node.chain, ())

    def test_fee_limit_is_computed_from_candidate_branch_not_local_pool(self) -> None:
        first = self.bootstrap()
        pending = create_transfer(first.coinbase, self.bob.public_key, self.alice, fee=3)
        candidate = create_transfer(first.coinbase, self.miner.public_key, self.alice, fee=1)
        self.node.receive_transfer(pending)
        excessive = replace(self.reward(first), amount=BLOCK_SUBSIDY + 3)
        self.assertFalse(
            self.node.receive_block(self.block(excessive, (candidate,), first))
        )
        self.assertEqual(self.node.chain, (first,))
        self.assertEqual(self.node.mempool, (pending,))
        valid = replace(excessive, amount=BLOCK_SUBSIDY + 1)
        self.assertTrue(self.node.receive_block(self.block(valid, (candidate,), first)))
        self.assertEqual(self.node.mempool, ())

    def test_wrong_reward_height_is_rejected(self) -> None:
        wrong = replace(self.reward(), height=2)
        self.assertFalse(self.node.receive_block(self.block(wrong)))

    def test_reward_parent_must_match_the_branch(self) -> None:
        wrong = replace(self.reward(), previous_hash="a" * 64)
        self.assertFalse(self.node.receive_block(self.block(wrong)))

    def test_malformed_reward_key_is_rejected_even_if_the_work_is_valid(self) -> None:
        wrong = replace(self.reward(), owner_key=b"bad")
        self.assertFalse(self.node.receive_block(self.block(wrong)))

    def test_missing_reward_commitment_is_rejected(self) -> None:
        anchor = OwnershipAnchor("fixture", self.alice.public_key)
        node = Node((anchor,), target=MAX_TARGET)
        payment = create_transfer(anchor, self.bob.public_key, self.alice)
        block = self.block(self.reward(), (payment,), record_ids=(payment.record_id,))
        self.assertFalse(node.receive_block(block))

    def test_reward_must_be_first_and_appear_once_in_committed_ids(self) -> None:
        anchor = OwnershipAnchor("fixture", self.alice.public_key)
        payment = create_transfer(anchor, self.bob.public_key, self.alice)
        coinbase = self.reward()
        for ids in (
            (payment.record_id, coinbase.record_id),
            (coinbase.record_id, coinbase.record_id, payment.record_id),
        ):
            with self.subTest(ids=ids):
                node = Node((anchor,), target=MAX_TARGET)
                self.assertFalse(
                    node.receive_block(self.block(coinbase, (payment,), record_ids=ids))
                )

    def test_network_block_requires_exactly_one_separate_coinbase(self) -> None:
        valid = self.block(self.reward())
        with self.assertRaises(ValueError):
            replace(valid, coinbase=cast(Coinbase, None))
        with self.assertRaises(ValueError):
            replace(valid, coinbase=(valid.coinbase, valid.coinbase))
        with self.assertRaises(ValueError):
            replace(valid, transfers=(valid.coinbase,))

    def test_changing_reward_body_without_remining_is_rejected(self) -> None:
        valid = self.block(self.reward())
        changed = replace(valid, coinbase=replace(valid.coinbase, amount=1))
        self.assertFalse(self.node.receive_block(changed))
        self.assertTrue(self.node.receive_block(valid))

    def test_duplicate_issuance_is_rejected_after_the_original_reward_is_spent(self) -> None:
        first = self.bootstrap()
        payment = create_transfer(first.coinbase, self.bob.public_key, self.alice)
        self.node.receive_transfer(payment)
        second = self.node.mine_pending(self.miner.public_key, timestamp=1, max_attempts=1)
        replay = self.block(first.coinbase, previous=second, timestamp=2)
        self.assertFalse(self.node.receive_block(replay))
        self.assertEqual(self.node.chain, (first, second))

    def test_same_height_rewards_on_different_parents_are_branch_specific(self) -> None:
        left = self.block(self.reward())
        right = self.block(self.reward(), timestamp=1)
        left_reward = self.reward(left)
        right_reward = self.reward(right)
        self.assertNotEqual(left_reward.record_id, right_reward.record_id)
        self.assertTrue(self.node.receive_block(left))
        self.assertTrue(self.node.receive_block(right))
        self.assertTrue(self.node.receive_block(self.block(left_reward, previous=left)))
        self.assertTrue(self.node.receive_block(self.block(right_reward, previous=right)))

    def test_reorganization_drops_confirmed_and_pending_spends_of_old_rewards(self) -> None:
        first = self.bootstrap()
        payment = create_transfer(first.coinbase, self.bob.public_key, self.alice, fee=1)
        self.node.receive_transfer(payment)
        second = self.node.mine_pending(self.miner.public_key, timestamp=1, max_attempts=1)
        pending = create_transfer(payment, self.alice.public_key, self.bob)
        pending_reward = create_transfer(second.coinbase, self.alice.public_key, self.miner)
        self.node.receive_transfer(pending)
        self.node.receive_transfer(pending_reward)

        peer = Node((), target=MAX_TARGET)
        for timestamp in (2, 3, 4):
            peer.mine_pending(self.bob.public_key, timestamp=timestamp, max_attempts=1)
        self.node.synchronize(peer)
        self.assertEqual(self.node.chain, peer.chain)
        self.assertEqual(self.node.mempool, ())
        self.assertFalse(self.node.receive_transfer(payment))
        self.assertFalse(self.node.receive_transfer(pending_reward))
        current_reward = create_transfer(
            peer.chain[-1].coinbase, self.alice.public_key, self.bob
        )
        self.assertTrue(self.node.receive_transfer(current_reward))

    def test_block_cannot_spend_a_reward_from_its_sibling_branch(self) -> None:
        left = self.bootstrap()
        right_reward = replace(self.reward(), owner_key=self.bob.public_key)
        right = self.block(right_reward, timestamp=1)
        self.assertTrue(self.node.receive_block(right))
        payment = create_transfer(left.coinbase, self.miner.public_key, self.alice)
        self.assertFalse(
            self.node.receive_block(self.block(self.reward(right), (payment,), right))
        )

    def test_rejected_miner_keys_leave_pending_transfers_untouched(self) -> None:
        first = self.bootstrap()
        payment = create_transfer(first.coinbase, self.bob.public_key, self.alice)
        self.node.receive_transfer(payment)
        with self.assertRaises(ValueError):
            self.node.mine_pending(b"bad", timestamp=1)
        self.assertEqual(self.node.chain, (first,))
        self.assertEqual(self.node.mempool, (payment,))

    def test_coinbase_is_spent_only_with_the_reward_recipient_signature(self) -> None:
        reward = self.reward()
        payment = create_transfer(reward, self.bob.public_key, self.alice)
        wrong = replace(payment, signature=self.miner.sign(payment.signing_message()))
        self.assertFalse(verify_transfer(reward, wrong))
        with self.assertRaises(ValueError):
            create_transfer(reward, self.bob.public_key, self.miner)

    def test_coinbase_constructor_rejects_invalid_scalar_fields(self) -> None:
        coinbase = self.reward()
        for height in (0, -1, True, False, 1.5, "1"):
            with self.subTest(height=height), self.assertRaises(ValueError):
                replace(coinbase, height=height)
        for amount in (-1, True, False, 1.5, "50"):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                replace(coinbase, amount=amount)
        with self.assertRaises(ValueError):
            replace(coinbase, previous_hash="bad")
        with self.assertRaises(ValueError):
            replace(coinbase, owner_key=bytearray(self.alice.public_key))


if __name__ == "__main__":
    unittest.main()
