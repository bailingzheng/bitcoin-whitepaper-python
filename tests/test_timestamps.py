"""Structural validation and commitments of timestamp headers used in mining."""

from dataclasses import FrozenInstanceError, replace
import unittest

from bitcoin_whitepaper.merkle import merkle_root
from bitcoin_whitepaper.pow import MAX_TARGET, mine_block, verify_mined_chain
from bitcoin_whitepaper.timestamps import ZERO_HASH, TimestampHeader


class TimestampHeaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.header = TimestampHeader(ZERO_HASH, 100, merkle_root(("a" * 64,)))

    def test_parent_time_and_commitment_all_affect_hash(self) -> None:
        for changed in (
            replace(self.header, previous_hash="b" * 64),
            replace(self.header, timestamp=101),
            replace(self.header, content_hash=merkle_root(("b" * 64,))),
        ):
            self.assertNotEqual(changed.block_hash, self.header.block_hash)

    def test_malformed_hashes_are_rejected(self) -> None:
        for field in ("previous_hash", "content_hash"):
            for value in ("", "x" * 64, "A" * 64, "a" * 63, None, 1):
                with self.subTest(field=field,value=value), self.assertRaises(ValueError):
                    replace(self.header, **{field: value})

    def test_timestamp_must_be_nonnegative_integer(self) -> None:
        for value in (-1, True, False, 1.5, "100", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                replace(self.header, timestamp=value)

    def test_header_is_immutable(self) -> None:
        with self.assertRaises(FrozenInstanceError):
            setattr(self.header, 'timestamp', 101)

    def test_batch_identifiers_and_container_are_validated(self) -> None:
        first = mine_block(None, ("a" * 64,), timestamp=0, target=MAX_TARGET)
        for ids in ((), ("bad",), ("A" * 64,), (123,), ["a" * 64]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                replace(first, record_ids=ids)

    def test_batch_order_changes_commitment(self) -> None:
        first = mine_block(None, ("a" * 64, "b" * 64), timestamp=0, target=MAX_TARGET)
        second = mine_block(None, first.record_ids[::-1], timestamp=0, target=MAX_TARGET)
        self.assertNotEqual(first.header.timestamp_header.content_hash, second.header.timestamp_header.content_hash)

    def test_links_do_not_require_increasing_clock_labels(self) -> None:
        first = mine_block(None, ("a" * 64,), timestamp=100, target=MAX_TARGET)
        second = mine_block(first, ("b" * 64,), timestamp=0, target=MAX_TARGET)
        self.assertTrue(verify_mined_chain(
            (first,second), expected_tip=second.block_hash, expected_target=MAX_TARGET,
        ))


if __name__ == '__main__':
    unittest.main()
