"""Behavioral checks for ordered commitments and compact proof retention."""

import hashlib
import unittest
from dataclasses import FrozenInstanceError, replace
from typing import cast

from bitcoin_whitepaper.crypto import Wallet
from bitcoin_whitepaper.merkle import (
    MerkleProof,
    create_merkle_proof,
    merkle_root,
    verify_merkle_proof,
)
from bitcoin_whitepaper.network import Node, broadcast_block
from bitcoin_whitepaper.pow import MAX_TARGET, verify_work
from support import make_payment


class MerkleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ids = tuple(hashlib.sha256(str(i).encode()).hexdigest() for i in range(9))
        self.proof = create_merkle_proof(self.ids, 2)
        self.root = merkle_root(self.ids)

    def test_every_position_in_single_even_odd_and_multilevel_batches(self) -> None:
        for size in (1, 2, 3, 4, 5, 8, 9):
            ids = self.ids[:size]
            for index, record_id in enumerate(ids):
                with self.subTest(size=size, index=index):
                    proof = create_merkle_proof(ids, index)
                    self.assertTrue(verify_merkle_proof(
                        record_id, proof, expected_root=merkle_root(ids)
                    ))
                    self.assertEqual(len(proof.siblings), (size - 1).bit_length())

    def test_known_two_record_encoding(self) -> None:
        left = hashlib.sha256(b"\x00" + bytes.fromhex(self.ids[0])).digest()
        right = hashlib.sha256(b"\x00" + bytes.fromhex(self.ids[1])).digest()
        pair = hashlib.sha256(b"\x01" + left + right).digest()
        expected = hashlib.sha256(b"\x022:" + pair).hexdigest()
        self.assertEqual(merkle_root(self.ids[:2]), expected)

    def test_singleton_needs_no_siblings(self) -> None:
        proof = create_merkle_proof(self.ids[:1], 0)
        self.assertEqual(proof.siblings, ())
        self.assertTrue(verify_merkle_proof(
            self.ids[0], proof, expected_root=merkle_root(self.ids[:1])
        ))

    def test_duplicate_records_can_be_proved_at_each_position(self) -> None:
        ids = (self.ids[0],) * 3
        for index in range(3):
            self.assertTrue(verify_merkle_proof(
                ids[index], create_merkle_proof(ids, index), expected_root=merkle_root(ids)
            ))

    def test_record_count_is_part_of_commitment(self) -> None:
        ids = self.ids[:3]
        self.assertNotEqual(merkle_root(ids), merkle_root(ids + ids[-1:]))
        proof = replace(create_merkle_proof(ids, 2), record_count=4)
        self.assertFalse(verify_merkle_proof(ids[2], proof, expected_root=merkle_root(ids)))

    def test_reordering_changes_root(self) -> None:
        self.assertNotEqual(self.root, merkle_root(self.ids[::-1]))

    def test_changed_record_or_root_fails(self) -> None:
        self.assertFalse(verify_merkle_proof(self.ids[3], self.proof, expected_root=self.root))
        self.assertFalse(verify_merkle_proof(self.ids[2], self.proof, expected_root="0" * 64))

    def test_changed_or_reordered_siblings_fail(self) -> None:
        changed = replace(self.proof, siblings=("0" * 64,) + self.proof.siblings[1:])
        reordered = replace(self.proof, siblings=self.proof.siblings[::-1])
        for proof in (changed, reordered):
            self.assertFalse(verify_merkle_proof(self.ids[2], proof, expected_root=self.root))

    def test_changed_index_fails(self) -> None:
        proof = replace(self.proof, leaf_index=3)
        self.assertFalse(verify_merkle_proof(self.ids[2], proof, expected_root=self.root))

    def test_missing_and_extra_siblings_fail(self) -> None:
        for siblings in (self.proof.siblings[:-1], self.proof.siblings + (self.root,)):
            proof = replace(self.proof, siblings=siblings)
            self.assertFalse(verify_merkle_proof(self.ids[2], proof, expected_root=self.root))

    def test_unpaired_level_requires_duplicated_current_hash(self) -> None:
        ids = self.ids[:3]
        proof = replace(create_merkle_proof(ids, 2), siblings=("0" * 64, self.root))
        self.assertFalse(verify_merkle_proof(ids[2], proof, expected_root=merkle_root(ids)))

    def test_malformed_batches_fail_construction(self) -> None:
        for ids in ((), [], list(self.ids), ("bad",), ("A" * 64,), (None,)):
            with self.subTest(ids=ids):
                with self.assertRaises(ValueError):
                    merkle_root(cast(tuple[str, ...], ids))
                with self.assertRaises(ValueError):
                    create_merkle_proof(cast(tuple[str, ...], ids), 0)

    def test_invalid_indices_fail_construction(self) -> None:
        for index in (-1, len(self.ids), True, False, 1.5, "0", None):
            with self.subTest(index=index):
                with self.assertRaises(ValueError):
                    create_merkle_proof(self.ids, cast(int, index))
                with self.assertRaises(ValueError):
                    replace(self.proof, leaf_index=index)

    def test_invalid_counts_fail_construction(self) -> None:
        for count in (0, -1, True, False, 1.5, "9", None):
            with self.subTest(count=count):
                with self.assertRaises(ValueError):
                    replace(self.proof, record_count=count)

    def test_invalid_siblings_fail_construction(self) -> None:
        for siblings in ([], list(self.proof.siblings), ("bad",), (None,), ("A" * 64,)):
            with self.subTest(siblings=siblings):
                with self.assertRaises(ValueError):
                    replace(self.proof, siblings=siblings)

    def test_malformed_verifier_inputs_return_false(self) -> None:
        for value in (None, 1, "bad", "A" * 64):
            self.assertFalse(verify_merkle_proof(
                cast(str, value), self.proof, expected_root=self.root
            ))
            self.assertFalse(verify_merkle_proof(
                self.ids[2], self.proof, expected_root=cast(str, value)
            ))
        self.assertFalse(verify_merkle_proof(
            self.ids[2], cast(MerkleProof, None), expected_root=self.root
        ))

    def test_proof_is_immutable(self) -> None:
        with self.assertRaises(FrozenInstanceError):
            setattr(self.proof, "leaf_index", 1)

    def test_network_header_verifies_retained_payment_without_other_bodies(self) -> None:
        alice, bob = Wallet(), Wallet()
        alice_key, bob_key = alice.new_receiving_key(), bob.new_receiving_key()
        node, peer = Node(target=MAX_TARGET), Node(target=MAX_TARGET)
        funding = node.mine_pending(alice_key, timestamp=0)
        peer.synchronize(node)
        payment = make_payment(funding.coinbase, alice, bob_key)
        self.assertTrue(node.receive_transaction(payment))
        block = node.mine_pending(alice_key, timestamp=1)
        self.assertEqual(broadcast_block(block, (peer,)), (True,))
        header = block.work.header
        proof = create_merkle_proof(block.work.record_ids, 1)
        root = header.timestamp_header.content_hash
        self.assertEqual(root, merkle_root(block.work.record_ids))
        del block, node, peer, funding
        self.assertTrue(verify_work(header, expected_target=MAX_TARGET))
        self.assertTrue(verify_merkle_proof(payment.record_id, proof, expected_root=root))
        altered = replace(payment, outputs=(replace(payment.outputs[0], amount=49),))
        self.assertFalse(verify_merkle_proof(altered.record_id, proof, expected_root=root))


if __name__ == "__main__":
    unittest.main()
