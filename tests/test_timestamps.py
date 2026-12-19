"""Functional checks for timestamp commitments and complete-history verification."""

import unittest
from dataclasses import FrozenInstanceError, replace

from bitcoin_whitepaper.timestamps import (
    ZERO_HASH,
    create_timestamp_block,
    verify_timestamp_chain,
)


class TimestampTests(unittest.TestCase):
    def setUp(self) -> None:
        self.first = create_timestamp_block(
            None, ("a" * 64, "b" * 64), timestamp=1_700_000_000
        )
        self.second = create_timestamp_block(
            self.first, ("c" * 64,), timestamp=1_700_000_060
        )
        self.third = create_timestamp_block(
            self.second, ("d" * 64,), timestamp=1_700_000_120
        )
        self.published_tip = self.third.block_hash

    def test_two_batches_verify_against_published_tip(self) -> None:
        self.assertTrue(
            verify_timestamp_chain(
                (self.first, self.second), expected_tip=self.second.block_hash
            )
        )

    def test_single_batch_verifies(self) -> None:
        self.assertTrue(
            verify_timestamp_chain((self.first,), expected_tip=self.first.block_hash)
        )

    def test_streamed_history_verifies(self) -> None:
        history = (block for block in (self.first, self.second, self.third))
        self.assertTrue(verify_timestamp_chain(history, expected_tip=self.published_tip))

    def test_changed_batch_contents_fail(self) -> None:
        changed = replace(self.first, record_ids=("e" * 64,))
        self.assertFalse(
            verify_timestamp_chain(
                (changed, self.second, self.third), expected_tip=self.published_tip
            )
        )

    def test_record_order_affects_commitment(self) -> None:
        reordered = create_timestamp_block(
            None, self.first.record_ids[::-1], timestamp=self.first.header.timestamp
        )
        self.assertNotEqual(
            self.first.header.content_hash, reordered.header.content_hash
        )
        self.assertFalse(
            verify_timestamp_chain((reordered,), expected_tip=self.first.block_hash)
        )

    def test_header_with_incorrect_content_commitment_fails(self) -> None:
        changed = replace(
            self.first, header=replace(self.first.header, content_hash="f" * 64)
        )
        self.assertFalse(
            verify_timestamp_chain((changed,), expected_tip=changed.block_hash)
        )

    def test_changed_intermediate_timestamp_breaks_parent_link(self) -> None:
        changed = replace(
            self.second,
            header=replace(self.second.header, timestamp=1_700_000_061),
        )
        self.assertFalse(
            verify_timestamp_chain(
                (self.first, changed, self.third), expected_tip=self.published_tip
            )
        )

    def test_changed_final_timestamp_fails_external_tip_check(self) -> None:
        changed = replace(
            self.third, header=replace(self.third.header, timestamp=1_700_000_121)
        )
        self.assertFalse(
            verify_timestamp_chain(
                (self.first, self.second, changed), expected_tip=self.published_tip
            )
        )

    def test_first_batch_requires_zero_parent(self) -> None:
        changed = replace(
            self.first, header=replace(self.first.header, previous_hash="e" * 64)
        )
        self.assertFalse(
            verify_timestamp_chain((changed,), expected_tip=changed.block_hash)
        )

    def test_changed_parent_reference_fails(self) -> None:
        changed = replace(
            self.second, header=replace(self.second.header, previous_hash=ZERO_HASH)
        )
        self.assertFalse(
            verify_timestamp_chain(
                (self.first, changed), expected_tip=changed.block_hash
            )
        )

    def test_missing_first_batch_fails(self) -> None:
        self.assertFalse(
            verify_timestamp_chain(
                (self.second, self.third), expected_tip=self.published_tip
            )
        )

    def test_missing_middle_batch_fails(self) -> None:
        self.assertFalse(
            verify_timestamp_chain(
                (self.first, self.third), expected_tip=self.published_tip
            )
        )

    def test_missing_final_batch_fails_external_tip_check(self) -> None:
        self.assertFalse(
            verify_timestamp_chain(
                (self.first, self.second), expected_tip=self.published_tip
            )
        )

    def test_reordered_batches_fail(self) -> None:
        self.assertFalse(
            verify_timestamp_chain(
                (self.second, self.first, self.third), expected_tip=self.published_tip
            )
        )

    def test_unrelated_batch_fails(self) -> None:
        unrelated = create_timestamp_block(None, ("e" * 64,), timestamp=0)
        self.assertFalse(
            verify_timestamp_chain(
                (unrelated, self.second, self.third), expected_tip=self.published_tip
            )
        )

    def test_wrong_published_tip_fails(self) -> None:
        self.assertFalse(
            verify_timestamp_chain((self.first, self.second), expected_tip="f" * 64)
        )

    def test_empty_chain_fails_even_for_zero_tip(self) -> None:
        self.assertFalse(verify_timestamp_chain((), expected_tip=ZERO_HASH))

    def test_malformed_expected_tip_fails(self) -> None:
        self.assertFalse(verify_timestamp_chain((self.first,), expected_tip="bad hash"))

    def test_malformed_header_hashes_are_rejected(self) -> None:
        for field in ("previous_hash", "content_hash"):
            for value in ("", "x" * 64, "A" * 64, "a" * 63):
                with self.subTest(field=field, value=value):
                    with self.assertRaises(ValueError):
                        replace(self.first.header, **{field: value})

    def test_invalid_timestamps_are_rejected(self) -> None:
        for value in (-1, True, False, 1.5, "1700000000"):
            with self.subTest(timestamp=value):
                with self.assertRaises(ValueError):
                    replace(self.first.header, timestamp=value)

    def test_invalid_record_identifiers_are_rejected(self) -> None:
        for value in ("", "x" * 64, "A" * 64, "a" * 63, 123):
            with self.subTest(record_id=value):
                with self.assertRaises(ValueError):
                    replace(self.first, record_ids=(value,))

    def test_empty_batches_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            create_timestamp_block(None, (), timestamp=0)

    def test_mutable_batch_containers_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            replace(self.first, record_ids=list(self.first.record_ids))

    def test_invalid_header_container_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            replace(self.first, header={"timestamp": 0})

    def test_header_and_block_cannot_be_mutated(self) -> None:
        with self.assertRaises(FrozenInstanceError):
            setattr(self.first.header, "timestamp", 1)
        with self.assertRaises(FrozenInstanceError):
            setattr(self.first, "record_ids", ())

    def test_links_do_not_assert_clock_accuracy(self) -> None:
        earlier_label = create_timestamp_block(
            self.first, ("c" * 64,), timestamp=0
        )
        self.assertTrue(
            verify_timestamp_chain(
                (self.first, earlier_label), expected_tip=earlier_label.block_hash
            )
        )


if __name__ == "__main__":
    unittest.main()
