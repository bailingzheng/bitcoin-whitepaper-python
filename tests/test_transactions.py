"""Functional authorization checks for Section 2's ownership model."""

from dataclasses import FrozenInstanceError, replace
import unittest

from bitcoin_whitepaper.crypto import Wallet, verify
from bitcoin_whitepaper.transactions import (
    OwnershipAnchor,
    create_transfer,
    verify_chain,
    verify_transfer,
)


class OwnershipTests(unittest.TestCase):
    def setUp(self) -> None:
        self.alice, self.bob, self.carol = Wallet(), Wallet(), Wallet()
        self.anchor = OwnershipAnchor("test-coin", self.alice.public_key)
        self.first = create_transfer(self.anchor, self.bob.public_key, self.alice)
        self.second = create_transfer(self.first, self.carol.public_key, self.bob)

    def test_two_successive_transfers_verify(self) -> None:
        self.assertTrue(verify_chain(self.anchor, (self.first, self.second)))
        self.assertTrue(verify_transfer(self.first, self.second))

    def test_changed_recipient_invalidates_signature(self) -> None:
        changed = replace(self.first, owner_key=self.carol.public_key)
        self.assertFalse(verify_chain(self.anchor, (changed,)))

    def test_changed_previous_reference_is_rejected(self) -> None:
        changed = replace(self.first, previous_id="0" * 64)
        self.assertFalse(verify_transfer(self.anchor, changed))

    def test_previous_reference_is_covered_by_signature(self) -> None:
        other = OwnershipAnchor("other-coin", self.alice.public_key)
        changed = replace(self.first, previous_id=other.record_id)
        self.assertFalse(verify_transfer(other, changed))

    def test_signature_from_another_wallet_is_rejected(self) -> None:
        changed = replace(
            self.first,
            signature=self.carol.sign(self.first.signing_message()),
        )
        self.assertFalse(verify_transfer(self.anchor, changed))

    def test_second_transfer_requires_new_owners_signature(self) -> None:
        changed = replace(
            self.second,
            signature=self.alice.sign(self.second.signing_message()),
        )
        self.assertFalse(verify_chain(self.anchor, (self.first, changed)))

    def test_signing_helper_rejects_another_wallet(self) -> None:
        with self.assertRaises(ValueError):
            create_transfer(self.anchor, self.bob.public_key, self.carol)

    def test_unrelated_coin_anchor_is_rejected(self) -> None:
        other = OwnershipAnchor("other-coin", self.alice.public_key)
        self.assertFalse(verify_chain(other, (self.first, self.second)))

    def test_unrelated_initial_owner_is_rejected(self) -> None:
        other = replace(self.anchor, owner_key=self.carol.public_key)
        self.assertFalse(verify_chain(other, (self.first, self.second)))

    def test_missing_intermediate_transfer_is_rejected(self) -> None:
        self.assertFalse(verify_chain(self.anchor, (self.second,)))

    def test_reordered_chain_is_rejected(self) -> None:
        self.assertFalse(verify_chain(self.anchor, (self.second, self.first)))

    def test_missing_signature_is_rejected(self) -> None:
        unsigned = replace(self.first, signature=b"")
        self.assertFalse(verify_transfer(self.anchor, unsigned))

    def test_malformed_signatures_are_rejected(self) -> None:
        for signature in (b"not DER", self.first.signature[:-1]):
            with self.subTest(signature_length=len(signature)):
                changed = replace(self.first, signature=signature)
                self.assertFalse(verify_chain(self.anchor, (changed,)))

    def test_malformed_receiving_keys_are_rejected(self) -> None:
        for public_key in (b"", b"not a key", b"\x02" + b"\xff" * 32):
            with self.subTest(key_length=len(public_key)):
                changed = replace(self.first, owner_key=public_key)
                changed = replace(
                    changed, signature=self.alice.sign(changed.signing_message())
                )
                self.assertFalse(verify_transfer(self.anchor, changed))
                with self.assertRaises(ValueError):
                    create_transfer(self.anchor, public_key, self.alice)

    def test_malformed_initial_key_is_rejected(self) -> None:
        malformed = replace(self.anchor, owner_key=b"not a key")
        self.assertFalse(verify_chain(malformed, ()))
        self.assertFalse(verify_chain(malformed, (self.first,)))

    def test_malformed_references_fail_at_construction(self) -> None:
        for reference in ("", "x" * 64, "A" * 64, "a" * 63):
            with self.subTest(reference=reference):
                with self.assertRaises(ValueError):
                    replace(self.first, previous_id=reference)

    def test_mutable_fields_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            replace(self.first, owner_key=bytearray(self.bob.public_key))
        with self.assertRaises(ValueError):
            replace(self.first, signature=bytearray(self.first.signature))

    def test_transfer_cannot_be_mutated(self) -> None:
        with self.assertRaises(FrozenInstanceError):
            setattr(self.first, "owner_key", self.carol.public_key)

    def test_record_identifier_commits_to_signature(self) -> None:
        changed = replace(self.first, signature=b"")
        self.assertNotEqual(self.first.record_id, changed.record_id)

    def test_purpose_tag_is_part_of_signed_message(self) -> None:
        changed = replace(
            self.first,
            signature=self.alice.sign(
                self.first.signing_message().replace(
                    b"ownership-transfer/v1", b"another-purpose/v1"
                )
            ),
        )
        self.assertFalse(verify_transfer(self.anchor, changed))

    def test_verification_accepts_a_streamed_history(self) -> None:
        history = (transfer for transfer in (self.first, self.second))
        self.assertTrue(verify_chain(self.anchor, history))

    def test_empty_history_only_checks_anchor(self) -> None:
        self.assertTrue(verify_chain(self.anchor, ()))


class SignatureTests(unittest.TestCase):
    def test_compressed_public_key_can_verify_ownership_signature(self) -> None:
        wallet = Wallet()
        message = b"test ownership authorization"
        self.assertEqual(len(wallet.public_key), 33)
        self.assertTrue(verify(wallet.public_key, wallet.sign(message), message))

    def test_modified_message_is_rejected(self) -> None:
        wallet = Wallet()
        signature = wallet.sign(b"original message")
        self.assertFalse(verify(wallet.public_key, signature, b"changed message"))

    def test_malformed_signing_key_is_rejected(self) -> None:
        self.assertFalse(verify(b"not a key", b"not a signature", b"message"))


if __name__ == "__main__":
    unittest.main()
