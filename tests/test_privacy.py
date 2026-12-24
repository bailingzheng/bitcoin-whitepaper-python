"""Fresh keys within one wallet, input authorization, and observable links."""

from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
import unittest
from typing import cast

from bitcoin_whitepaper.__main__ import demonstrate_payments
from bitcoin_whitepaper.crypto import Wallet, is_valid_public_key, verify
from bitcoin_whitepaper.network import Node, broadcast_block, broadcast_transaction
from bitcoin_whitepaper.pow import MAX_TARGET
from bitcoin_whitepaper.transactions import (
    BLOCK_SUBSIDY, OutPoint, Transaction, TransactionOutput, create_transaction,
    verify_transaction,
)


class WalletKeyTests(unittest.TestCase):
    def test_all_generated_keys_remain_available_for_explicit_signing(self) -> None:
        wallet = Wallet()
        keys = tuple(wallet.new_receiving_key() for _ in range(3))
        self.assertEqual(len(set(keys)), 3)
        for key in keys:
            self.assertTrue(is_valid_public_key(key))
            signature = wallet.sign(b"authorize", public_key=key)
            self.assertTrue(verify(key, signature, b"authorize"))
            self.assertFalse(verify(key, signature, b"changed"))
            for other_key in keys:
                if other_key != key:
                    self.assertFalse(verify(other_key, signature, b"authorize"))

    def test_foreign_and_malformed_keys_are_rejected_by_empty_and_funded_wallets(self) -> None:
        wallet, other = Wallet(), Wallet()
        foreign = other.new_receiving_key()
        for _ in range(2):
            for key in (foreign, b"", b"invalid", bytearray(foreign), True, "key", []):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    wallet.sign(b"authorize", public_key=cast(bytes, key))
            wallet.new_receiving_key()


class PrivacyPaymentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.alice, self.bob, self.carol = Wallet(), Wallet(), Wallet()
        self.a, self.b = Node(target=MAX_TARGET), Node(target=MAX_TARGET)
        self.issued = self.a.mine_pending(self.alice.new_receiving_key(), timestamp=0)
        self.assertTrue(self.b.receive_block(self.issued))
        self.funding = OutPoint(self.issued.coinbase.record_id)
        self.bob_first = self.bob.new_receiving_key()
        self.first_change = self.alice.new_receiving_key()
        self.first = create_transaction(
            (self.funding,),
            (TransactionOutput(self.bob_first, 20), TransactionOutput(self.first_change, 29)),
            (self.alice,), unspent={self.funding: self.issued.coinbase},
        )

    def confirm(self, transaction: Transaction) -> None:
        self.assertEqual(broadcast_transaction(transaction, (self.a, self.b)), (True, True))
        block = self.a.mine_pending(self.carol.new_receiving_key(), timestamp=len(self.a.chain))
        self.assertEqual(block.coinbase.amount, BLOCK_SUBSIDY + 1)
        self.assertEqual(broadcast_block(block, (self.b,)), (True,))
        self.assertEqual(self.a.chain, self.b.chain)
        self.assertEqual(self.a.mempool, ())
        self.assertEqual(self.b.mempool, ())

    def test_rotated_payments_and_change_combine_with_one_recipient_wallet(self) -> None:
        self.confirm(self.first)
        bob_second = self.bob.new_receiving_key()
        change_second = self.alice.new_receiving_key()
        first_change_ref = OutPoint(self.first.record_id, 1)
        second = create_transaction(
            (first_change_ref,),
            (TransactionOutput(bob_second, 10), TransactionOutput(change_second, 18)),
            (self.alice,), unspent={first_change_ref: self.first.outputs[1]},
        )
        self.confirm(second)
        self.assertEqual(len({self.issued.coinbase.owner_key, self.first_change, change_second}), 3)
        self.assertNotEqual(self.bob_first, bob_second)
        references = (OutPoint(self.first.record_id), OutPoint(second.record_id))
        unspent = {references[0]: self.first.outputs[0], references[1]: second.outputs[0]}
        combined = create_transaction(
            references, (TransactionOutput(self.carol.new_receiving_key(), 29),),
            (self.bob, self.bob), unspent=unspent,
        )
        self.assertTrue(verify_transaction(combined, unspent))
        for index, key in enumerate((self.bob_first, bob_second)):
            self.assertTrue(verify(
                key, combined.inputs[index].signature, combined.signing_message(index)
            ))
        self.confirm(combined)
        # Rotation preserves public references to the exact earlier outputs.
        self.assertEqual(second.inputs[0].previous_output, first_change_ref)
        self.assertEqual(tuple(item.previous_output for item in combined.inputs), references)


    def test_foreign_wallet_cannot_sign_referenced_fresh_key(self) -> None:
        self.confirm(self.first)
        reference = OutPoint(self.first.record_id)
        outputs = (TransactionOutput(self.carol.new_receiving_key(), 19),)
        view = {reference: self.first.outputs[0]}
        with self.assertRaises(ValueError):
            create_transaction((reference,), outputs, (self.alice,), unspent=view)
        self.assertEqual((self.a.mempool, self.b.mempool), ((), ()))
        correct = create_transaction((reference,), outputs, (self.bob,), unspent=view)
        self.confirm(correct)

    def test_missing_references_are_rejected(self) -> None:
        for view in ({}, {OutPoint(self.issued.coinbase.record_id, 1): self.issued.coinbase}):
            with self.subTest(view=view), self.assertRaises(ValueError):
                create_transaction(
                    (self.funding,), self.first.outputs, (self.alice,), unspent=view,
                )
        self.confirm(self.first)

    def test_invalid_output_view_container_is_rejected(self) -> None:
        for view in ([], (), True, "outputs"):
            with self.subTest(view=view), self.assertRaises(ValueError):
                create_transaction(
                    (self.funding,), self.first.outputs, (self.alice,),
                    unspent=cast(dict, view),
                )

    def test_supplied_output_view_does_not_override_node_ownership(self) -> None:
        fake_owner = replace(self.issued.coinbase, owner_key=self.bob.new_receiving_key())
        fake_view = {self.funding: fake_owner}
        transaction = create_transaction(
            (self.funding,), self.first.outputs, (self.bob,), unspent=fake_view,
        )
        self.assertTrue(verify_transaction(transaction, fake_view))
        self.assertEqual(broadcast_transaction(transaction, (self.a, self.b)), (False, False))
        self.confirm(self.first)

    def test_fresh_key_signing_does_not_bypass_value_conservation(self) -> None:
        inflated = create_transaction(
            (self.funding,), (TransactionOutput(self.bob_first, 51),), (self.alice,),
            unspent={self.funding: self.issued.coinbase},
        )
        self.assertEqual(broadcast_transaction(inflated, (self.a, self.b)), (False, False))
        self.confirm(self.first)

    def test_independent_owners_can_collaborate_using_fresh_keys(self) -> None:
        self.confirm(self.first)
        references = (OutPoint(self.first.record_id, 0), OutPoint(self.first.record_id, 1))
        combined = create_transaction(
            references, (TransactionOutput(self.carol.new_receiving_key(), 48),),
            (self.bob, self.alice),
            unspent={references[0]: self.first.outputs[0], references[1]: self.first.outputs[1]},
        )
        self.confirm(combined)



class PrivacyDemoTests(unittest.TestCase):
    def test_demo_shows_rotated_keys_successful_payments_and_public_links(self) -> None:
        output = StringIO()
        with redirect_stdout(output):
            demonstrate_payments()
        text = output.getvalue()
        for result in (
            "Bob's receiving keys differ: True",
            "First change uses a fresh key: True",
            "Second change uses a fresh key: True",
            "Both payments accepted by both peers: True",
            "Bob combines two keys from one wallet: True",
            "Miner rewards including fees: 51, 51, 51",
            "Peers agree on history: True",
            "Public input references still link",
            "Common input ownership is a heuristic",
            "Participant names are local demo labels",
        ):
            self.assertIn(result, text)


if __name__ == "__main__":
    unittest.main()
