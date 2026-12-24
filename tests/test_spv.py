"""Behavioral checks for header histories and payment inclusion."""

import unittest
from collections.abc import Iterable
from dataclasses import replace
from typing import cast

from bitcoin_whitepaper.crypto import Wallet
from bitcoin_whitepaper.merkle import MerkleProof, create_merkle_proof
from bitcoin_whitepaper.network import Node
from bitcoin_whitepaper.pow import (
    DEMO_TARGET,
    MAX_TARGET,
    WorkBlock,
    WorkHeader,
    mine_block,
    verify_header_chain,
    verify_mined_chain,
)
from bitcoin_whitepaper.spv import payment_confirmations
from bitcoin_whitepaper.timestamps import ZERO_HASH
from support import make_payment


class HeaderChainTests(unittest.TestCase):
    def setUp(self) -> None:
        first = mine_block(None, ("a" * 64,), timestamp=0, target=MAX_TARGET)
        second = mine_block(first, ("b" * 64,), timestamp=1, target=MAX_TARGET)
        third = mine_block(second, ("c" * 64,), timestamp=2, target=MAX_TARGET)
        self.blocks = (first, second, third)
        self.headers = tuple(block.header for block in self.blocks)
        self.tip = third.block_hash

    def check_chain(
        self, headers: Iterable[WorkHeader], *, tip: str | None = None
    ) -> bool:
        return verify_header_chain(
            headers, expected_tip=self.tip if tip is None else tip,
            expected_target=MAX_TARGET,
        )

    def test_single_header_verifies(self) -> None:
        self.assertTrue(self.check_chain(self.headers[:1], tip=self.blocks[0].block_hash))

    def test_complete_history_verifies_without_record_ids(self) -> None:
        headers, tip = self.headers, self.tip
        del self.blocks
        self.assertTrue(verify_header_chain(headers, expected_tip=tip, expected_target=MAX_TARGET))

    def test_streamed_history_verifies(self) -> None:
        self.assertTrue(self.check_chain(iter(self.headers)))

    def test_default_target_verifies_normally_mined_header(self) -> None:
        block = mine_block(None, ("d" * 64,), timestamp=0)
        self.assertTrue(verify_header_chain((block.header,), expected_tip=block.block_hash))

    def test_empty_history_fails_even_for_zero_tip(self) -> None:
        self.assertFalse(self.check_chain((), tip=ZERO_HASH))

    def test_malformed_history_elements_fail(self) -> None:
        for value in (None, "header", {}, self.blocks[0]):
            with self.subTest(value=value):
                headers = cast(Iterable[WorkHeader], (self.headers[0], value))
                self.assertFalse(self.check_chain(headers))

    def test_malformed_or_wrong_expected_tip_fails(self) -> None:
        for value in (None, 1, "bad", "A" * 64, ZERO_HASH):
            with self.subTest(tip=value):
                self.assertFalse(verify_header_chain(
                    self.headers, expected_tip=cast(str, value),
                    expected_target=MAX_TARGET,
                ))

    def test_first_header_requires_zero_parent(self) -> None:
        first = self.headers[0]
        changed = replace(first, timestamp_header=replace(
            first.timestamp_header, previous_hash="d" * 64
        ))
        self.assertFalse(self.check_chain((changed,), tip=changed.block_hash))

    def test_changed_intermediate_header_breaks_link(self) -> None:
        changed = replace(self.headers[1], nonce=self.headers[1].nonce + 1)
        self.assertFalse(self.check_chain((self.headers[0], changed, self.headers[2])))

    def test_parent_must_reference_mined_header_hash(self) -> None:
        changed = replace(self.headers[1], timestamp_header=replace(
            self.headers[1].timestamp_header,
            previous_hash=self.headers[0].timestamp_header.block_hash,
        ))
        self.assertFalse(self.check_chain((self.headers[0], changed), tip=changed.block_hash))

    def test_changed_final_header_fails_published_tip(self) -> None:
        changed = replace(self.headers[2], nonce=self.headers[2].nonce + 1)
        self.assertFalse(self.check_chain(self.headers[:2] + (changed,)))

    def test_missing_or_reordered_headers_fail(self) -> None:
        for headers in (
            self.headers[1:], self.headers[:2], self.headers[::2], self.headers[::-1],
            self.headers + self.headers[-1:],
        ):
            with self.subTest(headers=headers):
                self.assertFalse(self.check_chain(headers))

    def test_every_header_requires_configured_target(self) -> None:
        self.assertFalse(verify_header_chain(self.headers, expected_tip=self.tip))
        for index in range(len(self.headers)):
            headers = list(self.headers)
            headers[index] = replace(headers[index], target=DEMO_TARGET)
            self.assertFalse(self.check_chain(headers, tip=headers[-1].block_hash))

    def test_matching_declared_target_still_requires_valid_work(self) -> None:
        header = replace(self.headers[0], target=1)
        self.assertGreater(int(header.block_hash, 16), 1)
        self.assertFalse(verify_header_chain(
            (header,), expected_tip=header.block_hash, expected_target=1
        ))

    def test_invalid_verifier_targets_raise(self) -> None:
        for target in (0, -1, MAX_TARGET + 1, True, 1.5, "1"):
            with self.subTest(target=target):
                with self.assertRaises(ValueError):
                    verify_header_chain((), expected_tip=ZERO_HASH, expected_target=cast(int, target))

    def test_full_block_verifier_still_checks_bodies(self) -> None:
        changed = replace(self.blocks[0], record_ids=("f" * 64,))
        self.assertTrue(self.check_chain(self.headers))
        self.assertFalse(verify_mined_chain(
            (changed,) + self.blocks[1:], expected_tip=self.tip, expected_target=MAX_TARGET
        ))

    def test_full_block_verifier_rejects_malformed_elements(self) -> None:
        self.assertFalse(verify_mined_chain(
            cast(Iterable[WorkBlock], (None,)),
            expected_tip=self.tip, expected_target=MAX_TARGET,
        ))


class PaymentConfirmationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.alice, self.bob = Wallet(), Wallet()
        self.alice_key = self.alice.new_receiving_key()
        self.bob_key = self.bob.new_receiving_key()
        self.node = Node(target=MAX_TARGET)
        reward = self.node.mine_pending(self.alice_key, timestamp=0)
        self.payment = make_payment(reward.coinbase, self.alice, self.bob_key, fee=2)
        self.assertTrue(self.node.receive_transaction(self.payment))
        self.containing = self.node.mine_pending(self.alice_key, timestamp=1)
        self.proof = create_merkle_proof(self.containing.work.record_ids, 1)
        self.node.mine_pending(self.alice_key, timestamp=2)
        self.headers = tuple(block.work.header for block in self.node.chain)
        self.tip = self.node.tip

    def confirmations(
        self, headers: Iterable[WorkHeader] | None = None,
        *, proof: MerkleProof | None = None, block_hash: str | None = None,
        record_id: str | None = None, tip: str | None = None,
    ) -> int:
        return payment_confirmations(
            self.payment.record_id if record_id is None else record_id,
            self.proof if proof is None else proof,
            self.headers if headers is None else headers,
            block_hash=self.containing.block_hash if block_hash is None else block_hash,
            expected_tip=self.tip if tip is None else tip,
            expected_target=MAX_TARGET,
        )

    def test_payment_has_two_confirmations(self) -> None:
        self.assertEqual(self.confirmations(), 2)

    def test_inclusion_in_tip_has_one_confirmation(self) -> None:
        self.assertEqual(self.confirmations(
            self.headers[:2], tip=self.containing.block_hash
        ), 1)

    def test_streamed_headers_are_consumed_once(self) -> None:
        self.assertEqual(self.confirmations(iter(self.headers)), 2)

    def test_coinbase_inclusion_uses_same_api(self) -> None:
        first = self.node.chain[0]
        proof = create_merkle_proof(first.work.record_ids, 0)
        self.assertEqual(self.confirmations(
            proof=proof, record_id=first.coinbase.record_id, block_hash=first.block_hash
        ), 3)

    def test_payment_verifies_after_full_bodies_are_discarded(self) -> None:
        record_id, block_hash = self.payment.record_id, self.containing.block_hash
        del self.node, self.containing, self.payment
        self.assertEqual(payment_confirmations(
            record_id, self.proof, self.headers, block_hash=block_hash,
            expected_tip=self.tip, expected_target=MAX_TARGET,
        ), 2)

    def test_absent_or_wrong_containing_block_fails(self) -> None:
        for block_hash in (ZERO_HASH, self.headers[0].block_hash, self.tip, "bad"):
            with self.subTest(block_hash=block_hash):
                self.assertEqual(self.confirmations(block_hash=block_hash), 0)

    def test_wrong_or_malformed_record_id_fails(self) -> None:
        for record_id in (ZERO_HASH, "bad", "A" * 64):
            with self.subTest(record_id=record_id):
                self.assertEqual(self.confirmations(record_id=record_id), 0)

    def test_proof_from_another_block_fails(self) -> None:
        proof = create_merkle_proof(self.node.chain[0].work.record_ids, 0)
        self.assertEqual(self.confirmations(proof=proof), 0)

    def test_changed_proof_fields_fail(self) -> None:
        for proof in (
            replace(self.proof, leaf_index=0),
            replace(self.proof, record_count=3),
            replace(self.proof, siblings=(ZERO_HASH,)),
            replace(self.proof, siblings=()),
            replace(self.proof, siblings=self.proof.siblings * 2),
        ):
            with self.subTest(proof=proof):
                self.assertEqual(self.confirmations(proof=proof), 0)

    def test_invalid_chain_fails_even_with_matching_inclusion_proof(self) -> None:
        changed = replace(self.headers[2], nonce=self.headers[2].nonce + 1)
        for headers in ((), self.headers[1:], self.headers[:2] + (changed,)):
            with self.subTest(headers=headers):
                self.assertEqual(self.confirmations(headers), 0)

    def test_malformed_header_element_fails(self) -> None:
        headers = cast(Iterable[WorkHeader], self.headers + (None,))
        self.assertEqual(self.confirmations(headers), 0)

    def test_wrong_external_tip_fails(self) -> None:
        self.assertEqual(self.confirmations(tip=ZERO_HASH), 0)

    def test_target_configuration_is_enforced(self) -> None:
        self.assertEqual(payment_confirmations(
            self.payment.record_id, self.proof, self.headers,
            block_hash=self.containing.block_hash, expected_tip=self.tip,
        ), 0)

    def test_invalid_target_raises_even_for_empty_history(self) -> None:
        with self.assertRaises(ValueError):
            payment_confirmations(
                self.payment.record_id, self.proof, (),
                block_hash=self.containing.block_hash, expected_tip=self.tip,
                expected_target=0,
            )

    def test_malformed_proof_returns_zero(self) -> None:
        self.assertEqual(payment_confirmations(
            self.payment.record_id, cast(MerkleProof, None), self.headers,
            block_hash=self.containing.block_hash, expected_tip=self.tip,
            expected_target=MAX_TARGET,
        ), 0)

    def test_spending_a_payment_preserves_its_historical_confirmations(self) -> None:
        spend = make_payment(self.payment, self.bob, self.alice_key)
        self.assertTrue(self.node.receive_transaction(spend))
        self.node.mine_pending(self.alice_key, timestamp=3)
        headers = tuple(block.work.header for block in self.node.chain)
        self.assertEqual(self.confirmations(headers, tip=self.node.tip), 3)


if __name__ == "__main__":
    unittest.main()
