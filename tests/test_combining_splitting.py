"""Authorization, conservation, and peer behavior for multi-output transactions."""

from dataclasses import FrozenInstanceError, replace
import unittest
from typing import Any, cast

from bitcoin_whitepaper.crypto import Wallet, verify
from bitcoin_whitepaper.merkle import create_merkle_proof
from bitcoin_whitepaper.network import NetworkBlock, Node, _apply, broadcast_transfer
from bitcoin_whitepaper.pow import MAX_TARGET, mine_block
from bitcoin_whitepaper.spv import payment_confirmations
from bitcoin_whitepaper.timestamps import ZERO_HASH
from bitcoin_whitepaper.transactions import (
    BLOCK_SUBSIDY, Coinbase, OutPoint, OwnershipAnchor, Spend, Transaction,
    TransactionInput, TransactionOutput, Transfer, UnspentOutput, create_transaction,
    create_transfer, verify_transaction,
)


class TransactionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.alice, self.bob, self.carol = Wallet(), Wallet(), Wallet()
        self.first = OwnershipAnchor("first", self.alice.public_key, 40)
        self.second = OwnershipAnchor("second", self.bob.public_key, 60)
        self.references = (OutPoint(self.first.record_id), OutPoint(self.second.record_id))
        self.unspent: dict[OutPoint, UnspentOutput] = dict(zip(
            self.references, (self.first, self.second)
        ))
        self.outputs = (
            TransactionOutput(self.carol.public_key, 70),
            TransactionOutput(self.alice.public_key, 28),
        )
        self.transaction = create_transaction(
            self.references, self.outputs, (self.alice, self.bob)
        )

    def test_multiple_owners_combine_inputs_and_create_change(self) -> None:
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
            self.references, (TransactionOutput(self.carol.public_key, 100),),
            (self.alice, self.bob),
        )
        self.assertEqual(_apply(self.unspent, transaction), 0)

    def test_authorized_signatures_cannot_create_value(self) -> None:
        inflated = create_transaction(
            self.references, (TransactionOutput(self.carol.public_key, 101),),
            (self.alice, self.bob),
        )
        for index, owner in enumerate((self.alice, self.bob)):
            self.assertTrue(verify(
                owner.public_key, inflated.inputs[index].signature,
                inflated.signing_message(index),
            ))
        self.assertFalse(verify_transaction(inflated, self.unspent))

    def test_every_owner_must_authorize_the_transaction(self) -> None:
        wrong_owner = create_transaction(
            self.references, self.outputs, (self.alice, self.alice)
        )
        self.assertFalse(verify_transaction(wrong_owner, self.unspent))
        for index in (0, 1):
            inputs = list(self.transaction.inputs)
            inputs[index] = replace(inputs[index], signature=b"")
            self.assertFalse(verify_transaction(
                replace(self.transaction, inputs=tuple(inputs)), self.unspent
            ))

    def test_all_input_references_and_output_fields_are_signed(self) -> None:
        first, second = self.transaction.inputs
        payment, change = self.outputs
        variants = (
            replace(self.transaction, inputs=(second, first)),
            replace(self.transaction, inputs=(
                replace(first, previous_output=OutPoint("a" * 64)), second,
            )),
            replace(self.transaction, inputs=(
                replace(first, previous_output=OutPoint(self.first.record_id, 1)), second,
            )),
            replace(self.transaction, outputs=(change, payment)),
            replace(self.transaction, outputs=(
                replace(payment, owner_key=self.bob.public_key), change,
            )),
            replace(self.transaction, outputs=(replace(payment, amount=69), change)),
            replace(self.transaction, outputs=(payment,)),
        )
        for changed in variants:
            with self.subTest(changed=changed):
                # Check signature coverage separately from missing-output checks.
                self.assertFalse(verify(
                    self.alice.public_key, first.signature, changed.signing_message(0)
                ))
                self.assertFalse(verify_transaction(changed, self.unspent))

    def test_signatures_are_bound_to_input_positions_and_purpose(self) -> None:
        same_owner = replace(self.second, owner_key=self.alice.public_key)
        references = (self.references[0], OutPoint(same_owner.record_id))
        unspent = {references[0]: self.first, references[1]: same_owner}
        transaction = create_transaction(references, self.outputs, (self.alice, self.alice))
        first, second = transaction.inputs
        swapped = replace(transaction, inputs=(
            replace(first, signature=second.signature),
            replace(second, signature=first.signature),
        ))
        self.assertFalse(verify_transaction(swapped, unspent))
        signature = self.alice.sign(transaction.signing_message(0).replace(
            b"transaction/v1", b"another-purpose/v1"
        ))
        changed = replace(transaction, inputs=(replace(first, signature=signature), second))
        self.assertFalse(verify_transaction(changed, unspent))

    def test_unknown_output_and_missing_index_are_rejected(self) -> None:
        for reference in (OutPoint("a" * 64), OutPoint(self.second.record_id, 1)):
            with self.subTest(reference=reference):
                transaction = create_transaction(
                    (self.references[0], reference), self.outputs, (self.alice, self.bob)
                )
                self.assertFalse(verify_transaction(transaction, self.unspent))

    def test_failed_later_input_does_not_consume_earlier_input(self) -> None:
        invalid = create_transaction(
            self.references, self.outputs, (self.alice, self.carol)
        )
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
        output = TransactionOutput(self.alice.public_key, 20)
        split = create_transaction((self.references[0],), (output, output), (self.alice,))
        self.assertEqual(_apply(self.unspent, split), 0)
        for index in (0, 1):
            spend = create_transaction(
                (OutPoint(split.record_id, index),),
                (TransactionOutput(self.bob.public_key, 20),), (self.alice,),
            )
            self.assertEqual(_apply(self.unspent, spend), 0)

    def test_signed_identifier_includes_every_signature(self) -> None:
        first, second = self.transaction.inputs
        for inputs in ((replace(first, signature=b"bad"), second),
                       (first, replace(second, signature=b"bad"))):
            self.assertNotEqual(
                replace(self.transaction, inputs=inputs).record_id, self.transaction.record_id
            )

    def test_duplicate_inputs_are_rejected_before_signing(self) -> None:
        item = self.transaction.inputs[0]
        with self.assertRaises(ValueError):
            Transaction((item, item), self.outputs)
        with self.assertRaises(ValueError):
            create_transaction((self.references[0],) * 2, self.outputs, (self.alice,) * 2)

    def test_malformed_records_and_signing_arguments_are_rejected(self) -> None:
        invalid: tuple[Any, ...] = (None, True, -1, 1.5, "0", [], {})
        for index in invalid:
            with self.subTest(index=index), self.assertRaises(ValueError):
                OutPoint(self.first.record_id, index)
        for digest in ("", "a" * 63, "A" * 64, "x" * 64, None):
            with self.subTest(digest=digest), self.assertRaises(ValueError):
                OutPoint(cast(str, digest))
        for amount in (0, -1, True, False, 1.5, "1", None):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                TransactionOutput(self.alice.public_key, cast(int, amount))
        # These calls intentionally cross the annotated API's runtime boundary.
        cases: tuple[tuple[Any, ...], ...] = (
            (TransactionInput, "bad"),
            (TransactionInput, self.references[0], bytearray(b"signature")),
            (TransactionOutput, bytearray(self.alice.public_key), 1),
            (Transaction, [], self.outputs),
            (Transaction, (), self.outputs),
            (Transaction, (None,), self.outputs),
            (Transaction, self.transaction.inputs, []),
            (Transaction, self.transaction.inputs, ()),
            (Transaction, self.transaction.inputs, (None,)),
            (create_transaction, list(self.references), self.outputs, (self.alice, self.bob)),
            (create_transaction, (None,), self.outputs, (self.alice,)),
            (create_transaction, self.references, self.outputs, (self.alice,)),
            (create_transaction, self.references, self.outputs, [self.alice, self.bob]),
            (create_transaction, self.references, self.outputs, (None, self.bob)),
        )
        for constructor, *arguments in cases:
            with self.subTest(constructor=constructor, arguments=arguments):
                with self.assertRaises(ValueError):
                    cast(Any, constructor)(*arguments)

    def test_invalid_receiving_keys_fail_signing_and_verification(self) -> None:
        for key in (b"", b"not a key", b"\x02" + b"\xff" * 32):
            outputs = (TransactionOutput(key, 1),)
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    create_transaction(self.references, outputs, (self.alice, self.bob))
                changed = replace(self.transaction, outputs=outputs)
                signed = replace(changed, inputs=tuple(
                    replace(item, signature=wallet.sign(changed.signing_message(index)))
                    for index, (item, wallet) in enumerate(zip(
                        changed.inputs, (self.alice, self.bob)
                    ))
                ))
                self.assertFalse(verify_transaction(signed, self.unspent))

    def test_signing_index_must_identify_an_input(self) -> None:
        for index in (-1, 2, True, 0.0, "0", None):
            with self.subTest(index=index), self.assertRaises(ValueError):
                self.transaction.signing_message(cast(int, index))

    def test_all_new_records_are_immutable(self) -> None:
        for record, field, value in (
            (self.references[0], "output_index", 1),
            (self.transaction.inputs[0], "signature", b"changed"),
            (self.outputs[0], "amount", 1),
            (self.transaction, "outputs", ()),
        ):
            with self.subTest(record=record), self.assertRaises(FrozenInstanceError):
                setattr(record, field, value)


class MultiOutputNetworkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.alice, self.bob, self.carol = Wallet(), Wallet(), Wallet()
        self.anchors = (
            OwnershipAnchor("first", self.alice.public_key, 40),
            OwnershipAnchor("second", self.alice.public_key, 60),
        )
        self.a, self.b = self.node(), self.node()
        self.payment = self.combine()

    def node(self) -> Node:
        return Node(self.anchors, target=MAX_TARGET)

    def combine(self) -> Transaction:
        return create_transaction(
            tuple(OutPoint(anchor.record_id) for anchor in self.anchors),
            (TransactionOutput(self.bob.public_key, 70),
             TransactionOutput(self.alice.public_key, 28)),
            (self.alice, self.alice),
        )

    def child(self, index: int) -> Transaction:
        return create_transaction(
            (OutPoint(self.payment.record_id, index),),
            (TransactionOutput(self.carol.public_key, self.payment.outputs[index].amount - 1),),
            (self.bob if index == 0 else self.alice,),
        )

    def block(
        self, spends: tuple[Spend, ...], parent: NetworkBlock | None = None,
        *, timestamp: int = 0, reward: int = BLOCK_SUBSIDY,
    ) -> NetworkBlock:
        coinbase = Coinbase(
            parent.coinbase.height + 1 if parent else 1,
            parent.block_hash if parent else ZERO_HASH, self.carol.public_key, reward,
        )
        work = mine_block(
            parent.work if parent else None,
            (coinbase.record_id,) + tuple(spend.record_id for spend in spends),
            timestamp=timestamp, target=MAX_TARGET, max_attempts=1,
        )
        return NetworkBlock(work, spends, coinbase)

    def test_peers_confirm_payment_change_and_fees(self) -> None:
        self.assertEqual(broadcast_transfer(self.payment, (self.a, self.b)), (True, True))
        self.assertFalse(self.a.receive_transfer(self.payment))
        block = self.a.mine_pending(self.carol.public_key, timestamp=0)
        self.assertEqual(block.coinbase.amount, BLOCK_SUBSIDY + 2)
        self.assertTrue(self.b.receive_block(block))
        for index in (0, 1):
            self.assertEqual(broadcast_transfer(self.child(index), (self.a, self.b)), (True, True))
        following = self.a.mine_pending(self.carol.public_key, timestamp=1)
        self.assertEqual(following.coinbase.amount, BLOCK_SUBSIDY + 2)
        self.assertTrue(self.b.receive_block(following))
        self.assertEqual(self.a.chain, self.b.chain)

    def test_pool_dependencies_can_be_confirmed_in_one_block(self) -> None:
        child = self.child(1)
        self.assertFalse(self.a.receive_transfer(child))
        self.assertTrue(self.a.receive_transfer(self.payment))
        self.assertTrue(self.a.receive_transfer(child))
        block = self.a.mine_pending(self.carol.public_key, timestamp=0)
        self.assertEqual(block.transfers, (self.payment, child))
        self.assertEqual(block.coinbase.amount, BLOCK_SUBSIDY + 3)
        self.assertTrue(self.b.receive_block(block))

    def test_legacy_and_new_spends_share_consumption_in_both_orders(self) -> None:
        legacy = create_transfer(self.anchors[0], self.bob.public_key, self.alice)
        self.assertTrue(self.a.receive_transfer(legacy))
        self.assertFalse(self.a.receive_transfer(self.payment))
        self.assertTrue(self.b.receive_transfer(self.payment))
        self.assertFalse(self.b.receive_transfer(legacy))

    def test_new_transaction_can_spend_legacy_transfer(self) -> None:
        legacy = create_transfer(self.anchors[0], self.bob.public_key, self.alice, fee=1)
        following = create_transaction(
            (OutPoint(legacy.record_id),),
            (TransactionOutput(self.carol.public_key, 38),), (self.bob,),
        )
        self.assertTrue(self.a.receive_transfer(legacy))
        self.assertTrue(self.a.receive_transfer(following))
        block = self.a.mine_pending(self.carol.public_key, timestamp=0)
        self.assertEqual(block.coinbase.amount, BLOCK_SUBSIDY + 2)
        self.assertTrue(self.b.receive_block(block))

    def test_new_transaction_combines_coinbase_rewards(self) -> None:
        node = Node((), target=MAX_TARGET)
        first = node.mine_pending(self.alice.public_key, timestamp=0)
        second = node.mine_pending(self.alice.public_key, timestamp=1)
        transaction = create_transaction(
            (OutPoint(first.coinbase.record_id), OutPoint(second.coinbase.record_id)),
            (TransactionOutput(self.bob.public_key, 99),), (self.alice, self.alice),
        )
        self.assertTrue(node.receive_transfer(transaction))
        block = node.mine_pending(self.carol.public_key, timestamp=2)
        self.assertEqual(block.coinbase.amount, BLOCK_SUBSIDY + 1)

    def test_legacy_transfer_spends_only_new_output_zero(self) -> None:
        self.assertTrue(self.a.receive_transfer(self.payment))
        unsigned = Transfer(self.payment.record_id, self.carol.public_key, b"", 69)
        legacy = replace(unsigned, signature=self.bob.sign(unsigned.signing_message()))
        self.assertTrue(self.a.receive_transfer(legacy))
        self.assertFalse(self.a.receive_transfer(self.child(0)))
        self.assertTrue(self.a.receive_transfer(self.child(1)))
        block = self.a.mine_pending(self.carol.public_key, timestamp=0)
        self.assertEqual(block.coinbase.amount, BLOCK_SUBSIDY + 4)
        self.assertTrue(self.b.receive_block(block))

    def test_new_transaction_cannot_spend_its_blocks_coinbase(self) -> None:
        # This attempted fee-free spend references the exact containing reward.
        coinbase = Coinbase(1, ZERO_HASH, self.carol.public_key, BLOCK_SUBSIDY)
        transaction = create_transaction(
            (OutPoint(coinbase.record_id),),
            (TransactionOutput(self.bob.public_key, BLOCK_SUBSIDY),), (self.carol,),
        )
        block = self.block((transaction,))
        self.assertEqual(block.coinbase, coinbase)
        self.assertFalse(self.a.receive_block(block))
        self.assertEqual(self.a.chain, ())

    def test_block_body_commitment_includes_complete_signed_transaction(self) -> None:
        block = self.block((self.payment,))
        changed = replace(self.payment, outputs=(TransactionOutput(self.bob.public_key, 99),))
        self.assertFalse(self.a.receive_block(replace(block, transfers=(changed,))))
        self.assertTrue(self.a.receive_block(block))

    def test_inflated_reward_is_rejected_after_new_transaction_fees(self) -> None:
        invalid = self.block((self.payment,), reward=BLOCK_SUBSIDY + 3)
        self.assertFalse(self.a.receive_block(invalid))
        valid = self.block((self.payment,), reward=BLOCK_SUBSIDY + 2)
        self.assertTrue(self.a.receive_block(valid))

    def test_bad_blocks_leave_pool_and_chain_unchanged(self) -> None:
        self.assertTrue(self.a.receive_transfer(self.payment))
        for spends in (
            (self.child(0), self.payment),
            (self.payment, self.payment),
            (self.payment, create_transfer(self.anchors[0], self.bob.public_key, self.alice)),
        ):
            with self.subTest(spends=spends):
                self.assertFalse(self.a.receive_block(self.block(spends)))
                self.assertEqual(self.a.chain, ())
                self.assertEqual(self.a.mempool, (self.payment,))
        self.assertTrue(self.a.receive_block(self.block((self.payment,))))

    def test_reorganization_restores_split_and_both_children(self) -> None:
        old = self.block((self.payment,))
        self.assertTrue(self.a.receive_block(old))
        children = (self.child(0), self.child(1))
        for child in children:
            self.assertTrue(self.a.receive_transfer(child))
        fork = self.block((), timestamp=1)
        extension = self.block((), fork, timestamp=2)
        self.assertTrue(self.a.receive_block(fork))
        self.assertTrue(self.a.receive_block(extension))
        self.assertEqual(self.a.mempool, (self.payment,) + children)
        recovered = self.a.mine_pending(self.carol.public_key, timestamp=3)
        self.b.synchronize(self.a)
        self.assertEqual(self.b.chain, self.a.chain)
        self.assertEqual(recovered.transfers, (self.payment,) + children)

    def test_reorganization_drops_multi_input_conflict_and_children(self) -> None:
        old = self.block((self.payment,))
        self.assertTrue(self.a.receive_block(old))
        self.assertTrue(self.a.receive_transfer(self.child(0)))
        self.assertTrue(self.a.receive_transfer(self.child(1)))
        conflict = create_transfer(self.anchors[1], self.carol.public_key, self.alice)
        fork = self.block((conflict,), timestamp=1)
        extension = self.block((), fork, timestamp=2)
        self.assertTrue(self.a.receive_block(fork))
        self.assertTrue(self.a.receive_block(extension))
        self.assertEqual(self.a.mempool, ())
        # The nonconflicting input remains available after recovery attempts fail.
        independent = create_transfer(self.anchors[0], self.bob.public_key, self.alice)
        self.assertTrue(self.a.receive_transfer(independent))

    def test_merkle_proof_and_confirmation_count_use_transaction_id(self) -> None:
        block = self.block((self.payment,))
        self.assertTrue(self.a.receive_block(block))
        extension = self.block((), block, timestamp=1)
        self.assertTrue(self.a.receive_block(extension))
        proof = create_merkle_proof(block.work.record_ids, 1)
        self.assertEqual(payment_confirmations(
            self.payment.record_id, proof, (item.work.header for item in self.a.chain),
            block_hash=block.block_hash, expected_tip=self.a.tip, expected_target=MAX_TARGET,
        ), 2)


if __name__ == "__main__":
    unittest.main()
