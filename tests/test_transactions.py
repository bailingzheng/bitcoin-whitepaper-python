"""Payment authorization, signed commitments, and integer value conservation."""

from dataclasses import FrozenInstanceError, replace
import unittest
from typing import Any, cast

from bitcoin_whitepaper.crypto import Wallet, verify
from bitcoin_whitepaper.network import _apply
from bitcoin_whitepaper.transactions import (
    OutPoint, Transaction, TransactionInput, TransactionOutput, UnspentOutput,
    create_transaction, verify_transaction,
)
from support import fund


class TransactionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.alice, self.bob, self.carol = Wallet(), Wallet(), Wallet()
        self.alice_key = self.alice.new_receiving_key()
        self.bob_key = self.bob.new_receiving_key()
        self.carol_key = self.carol.new_receiving_key()
        self.node, blocks = fund((self.alice_key, self.bob_key))
        self.first, self.second = (block.coinbase for block in blocks)
        self.references = (OutPoint(self.first.record_id), OutPoint(self.second.record_id))
        self.unspent: dict[OutPoint, UnspentOutput] = dict(zip(self.references, (self.first, self.second)))
        self.outputs = (TransactionOutput(self.carol_key, 70), TransactionOutput(self.alice_key, 28))
        self.transaction = create_transaction(
            self.references, self.outputs, (self.alice, self.bob), unspent=self.unspent,
        )

    def test_multiple_owners_authorize_combining_inputs_and_change(self) -> None:
        before = dict(self.unspent)
        self.assertTrue(verify_transaction(self.transaction, self.unspent))
        self.assertEqual(self.unspent, before)
        self.assertEqual(_apply(self.unspent, self.transaction), 2)
        self.assertEqual(self.unspent, {
            OutPoint(self.transaction.record_id, 0): self.outputs[0],
            OutPoint(self.transaction.record_id, 1): self.outputs[1],
        })

    def test_exact_spend_has_zero_fee(self) -> None:
        transaction = create_transaction(
            self.references, (TransactionOutput(self.carol_key, 100),),
            (self.alice, self.bob), unspent=self.unspent,
        )
        self.assertEqual(_apply(self.unspent, transaction), 0)

    def test_correct_signatures_cannot_create_value(self) -> None:
        inflated = create_transaction(
            self.references, (TransactionOutput(self.carol_key, 101),),
            (self.alice, self.bob), unspent=self.unspent,
        )
        for index, key in enumerate((self.alice_key, self.bob_key)):
            self.assertTrue(verify(key, inflated.inputs[index].signature, inflated.signing_message(index)))
        self.assertFalse(verify_transaction(inflated, self.unspent))
        before = dict(self.unspent)
        self.assertIsNone(_apply(self.unspent, inflated))
        self.assertEqual(self.unspent, before)

    def test_helper_rejects_wallet_without_referenced_key(self) -> None:
        with self.assertRaises(ValueError):
            create_transaction(
                self.references, self.outputs, (self.alice, self.alice), unspent=self.unspent,
            )

    def test_every_input_requires_its_owners_valid_signature(self) -> None:
        for index in (0, 1):
            for signature in (b"", b"bad", self.transaction.inputs[index].signature[:-1],
                              self.carol.sign(self.transaction.signing_message(index), public_key=self.carol_key)):
                inputs = list(self.transaction.inputs)
                inputs[index] = replace(inputs[index], signature=signature)
                changed = replace(self.transaction, inputs=tuple(inputs))
                self.assertFalse(verify_transaction(changed, self.unspent))

    def test_all_input_and_output_fields_and_order_are_signed(self) -> None:
        first, second = self.transaction.inputs
        payment, change = self.outputs
        variants = (
            replace(self.transaction, inputs=(second, first)),
            replace(self.transaction, inputs=(replace(first, previous_output=OutPoint("a" * 64)), second)),
            replace(self.transaction, inputs=(replace(first, previous_output=OutPoint(self.first.record_id, 1)), second)),
            replace(self.transaction, outputs=(change, payment)),
            replace(self.transaction, outputs=(replace(payment, owner_key=self.bob_key), change)),
            replace(self.transaction, outputs=(replace(payment, amount=69), change)),
            replace(self.transaction, outputs=(payment,)),
        )
        for changed in variants:
            self.assertFalse(verify(self.alice_key, first.signature, changed.signing_message(0)))
            self.assertFalse(verify_transaction(changed, self.unspent))

    def test_input_position_and_purpose_are_signed(self) -> None:
        third = self.node.mine_pending(self.alice_key, timestamp=2).coinbase
        references = (self.references[0], OutPoint(third.record_id))
        view = {references[0]: self.first, references[1]: third}
        transaction = create_transaction(references, self.outputs, (self.alice, self.alice), unspent=view)
        first, second = transaction.inputs
        changed = replace(transaction, inputs=(
            replace(first, signature=second.signature), replace(second, signature=first.signature),
        ))
        self.assertFalse(verify_transaction(changed, view))
        signature = self.alice.sign(
            transaction.signing_message(0).replace(b"transaction/v1", b"another-purpose/v1"),
            public_key=self.alice_key,
        )
        self.assertFalse(verify_transaction(
            replace(transaction, inputs=(replace(first, signature=signature), second)), view,
        ))

    def test_unknown_output_and_missing_index_fail_verification(self) -> None:
        for reference in (OutPoint("a" * 64), OutPoint(self.second.record_id, 1)):
            refs = (self.references[0], reference)
            # A supplied view cannot make an output exist in the actual history.
            supplied = {refs[0]: self.first, refs[1]: self.second}
            transaction = create_transaction(refs, self.outputs, (self.alice, self.bob), unspent=supplied)
            self.assertFalse(verify_transaction(transaction, self.unspent))
        with self.assertRaises(ValueError):
            create_transaction(self.references, self.outputs, (self.alice, self.bob), unspent={})

    def test_later_input_failure_leaves_all_outputs_unchanged(self) -> None:
        first, second = self.transaction.inputs
        invalid = replace(self.transaction, inputs=(first, replace(second, signature=b"bad")))
        before = dict(self.unspent)
        self.assertIsNone(_apply(self.unspent, invalid))
        self.assertEqual(self.unspent, before)
        self.assertEqual(_apply(self.unspent, self.transaction), 2)

    def test_spent_inputs_cannot_be_replayed(self) -> None:
        self.assertEqual(_apply(self.unspent, self.transaction), 2)
        before = dict(self.unspent)
        self.assertIsNone(_apply(self.unspent, self.transaction))
        self.assertEqual(self.unspent, before)

    def test_identical_outputs_are_independently_spendable(self) -> None:
        output = TransactionOutput(self.alice_key, 25)
        split = create_transaction((self.references[0],), (output, output), (self.alice,), unspent=self.unspent)
        self.assertEqual(_apply(self.unspent, split), 0)
        for index in (0, 1):
            reference = OutPoint(split.record_id, index)
            transaction = create_transaction(
                (reference,), (TransactionOutput(self.bob_key, 25),), (self.alice,), unspent=self.unspent,
            )
            self.assertEqual(_apply(self.unspent, transaction), 0)

    def test_identifier_commits_to_every_signature(self) -> None:
        for index in (0, 1):
            inputs = list(self.transaction.inputs)
            inputs[index] = replace(inputs[index], signature=b"changed")
            self.assertNotEqual(replace(self.transaction, inputs=tuple(inputs)).record_id, self.transaction.record_id)

    def test_duplicate_inputs_are_rejected_before_signing(self) -> None:
        with self.assertRaises(ValueError):
            Transaction((self.transaction.inputs[0],) * 2, self.outputs)
        with self.assertRaises(ValueError):
            create_transaction((self.references[0],) * 2, self.outputs, (self.alice,) * 2, unspent=self.unspent)

    def test_invalid_output_keys_fail_even_with_authorized_signatures(self) -> None:
        for key in (b"", b"not a key", b"\x02" + b"\xff" * 32):
            outputs = (TransactionOutput(key, 1),)
            with self.assertRaises(ValueError):
                create_transaction(self.references, outputs, (self.alice, self.bob), unspent=self.unspent)
            changed = replace(self.transaction, outputs=outputs)
            signed = replace(changed, inputs=tuple(
                replace(item, signature=wallet.sign(changed.signing_message(index), public_key=public_key))
                for index, (item, wallet, public_key) in enumerate(zip(
                    changed.inputs, (self.alice, self.bob), (self.alice_key, self.bob_key),
                ))
            ))
            self.assertFalse(verify_transaction(signed, self.unspent))

    def test_malformed_records_and_signing_arguments_are_rejected(self) -> None:
        for value in cast(tuple[Any, ...], (-1, True, False, 1.5, "0", None, [])):
            with self.assertRaises(ValueError):
                OutPoint(self.first.record_id, value)
        for digest in cast(tuple[Any, ...], ("", "a" * 63, "A" * 64, "x" * 64, None)):
            with self.assertRaises(ValueError):
                OutPoint(digest)
        for amount in cast(tuple[Any, ...], (0, -1, True, False, 1.5, "1", None)):
            with self.assertRaises(ValueError):
                TransactionOutput(self.alice_key, amount)
        cases: tuple[tuple[Any, ...], ...] = (
            (TransactionInput, "bad"),
            (TransactionInput, self.references[0], bytearray(b"signature")),
            (TransactionOutput, bytearray(self.alice_key), 1),
            (Transaction, [], self.outputs), (Transaction, (), self.outputs),
            (Transaction, (None,), self.outputs), (Transaction, self.transaction.inputs, []),
            (Transaction, self.transaction.inputs, ()), (Transaction, self.transaction.inputs, (None,)),
        )
        for constructor, *arguments in cases:
            with self.assertRaises(ValueError):
                cast(Any, constructor)(*arguments)
        signing_cases: tuple[tuple[Any, Any, Any, Any], ...] = (
            (list(self.references), self.outputs, (self.alice, self.bob), self.unspent),
            ((None,), self.outputs, (self.alice,), self.unspent),
            (self.references, self.outputs, (self.alice,), self.unspent),
            (self.references, self.outputs, [self.alice, self.bob], self.unspent),
            (self.references, self.outputs, (None, self.bob), self.unspent),
            (self.references, self.outputs, (self.alice, self.bob), []),
        )
        for inputs, outputs, wallets, view in signing_cases:
            with self.assertRaises(ValueError):
                cast(Any, create_transaction)(inputs, outputs, wallets, unspent=view)

    def test_signing_index_must_identify_an_input(self) -> None:
        for index in (-1, 2, True, 0.0, "0", None):
            with self.assertRaises(ValueError):
                self.transaction.signing_message(cast(int, index))

    def test_records_are_immutable(self) -> None:
        for record, field, value in (
            (self.references[0], "output_index", 1), (self.transaction.inputs[0], "signature", b"changed"),
            (self.outputs[0], "amount", 1), (self.transaction, "outputs", ()),
        ):
            with self.assertRaises(FrozenInstanceError):
                setattr(record, field, value)


if __name__ == "__main__":
    unittest.main()
