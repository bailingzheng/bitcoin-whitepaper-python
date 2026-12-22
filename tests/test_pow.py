"""Functional checks for ordinary mining and fixed-target chain validation."""

import unittest
from collections.abc import Iterable
from dataclasses import replace
from typing import cast
from unittest.mock import PropertyMock, patch

from bitcoin_whitepaper.pow import (
    DEMO_TARGET,
    MAX_TARGET,
    WorkBlock,
    WorkHeader,
    mine_block,
    verify_mined_chain,
    verify_work,
)
from bitcoin_whitepaper.timestamps import ZERO_HASH, create_timestamp_block


class ProofOfWorkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.first = mine_block(
            None, ("a" * 64,), timestamp=1_700_000_000,
            target=MAX_TARGET, max_attempts=1,
        )
        self.second = mine_block(
            self.first, ("b" * 64,), timestamp=1_700_000_060,
            target=MAX_TARGET, max_attempts=1,
        )
        self.tip = self.second.block_hash

    def check_chain(
        self, blocks: Iterable[WorkBlock], *, tip: str | None = None
    ) -> bool:
        return verify_mined_chain(
            blocks, expected_tip=self.tip if tip is None else tip,
            expected_target=MAX_TARGET,
        )

    def test_mining_starts_at_zero_and_preserves_inputs(self) -> None:
        self.assertEqual(self.first.header.nonce, 0)
        self.assertEqual(self.first.record_ids, ("a" * 64,))
        self.assertEqual(self.first.header.timestamp_header.timestamp, 1_700_000_000)
        self.assertTrue(verify_work(self.first.header, expected_target=MAX_TARGET))

    def test_two_mined_blocks_verify(self) -> None:
        self.assertTrue(self.check_chain((self.first, self.second)))
        self.assertEqual(
            self.second.header.timestamp_header.previous_hash, self.first.block_hash
        )

    def test_streamed_chain_verifies(self) -> None:
        history = (block for block in (self.first, self.second))
        self.assertTrue(self.check_chain(history))

    def test_attempt_limit_excludes_next_nonce(self) -> None:
        # With the Section 7 commitment, the first qualifying nonce is 130.
        with self.assertRaisesRegex(RuntimeError, "130 attempts"):
            mine_block(None, ("a" * 64,), timestamp=1_700_000_000, max_attempts=130)
        block = mine_block(
            None, ("a" * 64,), timestamp=1_700_000_000, max_attempts=131
        )
        self.assertEqual(block.header.nonce, 130)
        self.assertEqual(block.header.target, DEMO_TARGET)
        self.assertTrue(verify_work(block.header))

    def test_nonqualifying_header_is_rejected(self) -> None:
        header = replace(self.first.header, target=DEMO_TARGET)
        self.assertFalse(verify_work(header))

    def test_declared_target_must_match_verifier(self) -> None:
        self.assertFalse(verify_work(self.first.header))
        self.assertFalse(
            verify_mined_chain(
                (self.first, self.second), expected_tip=self.tip
            )
        )

    def test_target_comparison_is_inclusive(self) -> None:
        header = replace(self.first.header, target=DEMO_TARGET)
        with patch.object(WorkHeader, "block_hash", new_callable=PropertyMock) as hashed:
            hashed.return_value = f"{DEMO_TARGET:064x}"
            self.assertTrue(verify_work(header))
            hashed.return_value = f"{DEMO_TARGET + 1:064x}"
            self.assertFalse(verify_work(header))

    def test_nonce_and_target_are_committed_in_hash(self) -> None:
        self.assertNotEqual(
            self.first.block_hash, replace(self.first.header, nonce=1).block_hash
        )
        self.assertNotEqual(
            self.first.block_hash,
            replace(self.first.header, target=DEMO_TARGET).block_hash,
        )

    def test_changed_contents_fail_even_with_valid_work(self) -> None:
        changed = replace(self.first, record_ids=("c" * 64,))
        self.assertTrue(verify_work(changed.header, expected_target=MAX_TARGET))
        self.assertFalse(self.check_chain((changed, self.second)))

    def test_parent_must_be_mined_hash_not_plain_timestamp_hash(self) -> None:
        plain = self.first.header.timestamp_header.block_hash
        timestamp_header = replace(
            self.second.header.timestamp_header, previous_hash=plain
        )
        changed = replace(
            self.second,
            header=replace(self.second.header, timestamp_header=timestamp_header),
        )
        self.assertTrue(verify_work(changed.header, expected_target=MAX_TARGET))
        self.assertFalse(self.check_chain((self.first, changed), tip=changed.block_hash))

    def test_changed_previous_nonce_breaks_link(self) -> None:
        changed = replace(self.first, header=replace(self.first.header, nonce=1))
        self.assertFalse(self.check_chain((changed, self.second)))

    def test_changed_final_nonce_fails_expected_tip(self) -> None:
        changed = replace(self.second, header=replace(self.second.header, nonce=1))
        self.assertFalse(self.check_chain((self.first, changed)))

    def test_first_parent_must_be_zero(self) -> None:
        timestamp_header = replace(
            self.first.header.timestamp_header, previous_hash="c" * 64
        )
        changed = replace(
            self.first,
            header=replace(self.first.header, timestamp_header=timestamp_header),
        )
        self.assertFalse(self.check_chain((changed,), tip=changed.block_hash))

    def test_every_block_requires_expected_target(self) -> None:
        changed = replace(
            self.second, header=replace(self.second.header, target=DEMO_TARGET)
        )
        self.assertFalse(self.check_chain((self.first, changed), tip=changed.block_hash))

    def test_empty_chain_fails(self) -> None:
        self.assertFalse(self.check_chain((), tip=ZERO_HASH))

    def test_missing_first_block_fails(self) -> None:
        self.assertFalse(self.check_chain((self.second,)))

    def test_missing_last_block_fails(self) -> None:
        self.assertFalse(self.check_chain((self.first,)))

    def test_reordered_blocks_fail(self) -> None:
        self.assertFalse(self.check_chain((self.second, self.first)))

    def test_wrong_tip_fails(self) -> None:
        self.assertFalse(self.check_chain((self.first, self.second), tip="f" * 64))
        self.assertFalse(self.check_chain((self.first, self.second), tip="bad hash"))

    def test_invalid_nonces_are_rejected(self) -> None:
        for value in (-1, True, False, 1.5, "0"):
            with self.subTest(nonce=value):
                with self.assertRaises(ValueError):
                    replace(self.first.header, nonce=value)

    def test_invalid_targets_are_rejected(self) -> None:
        for value in (0, -1, MAX_TARGET + 1, True, False, 1.5, "1"):
            with self.subTest(target=value):
                with self.assertRaises(ValueError):
                    replace(self.first.header, target=value)

    def test_invalid_verifier_target_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            verify_work(self.first.header, expected_target=0)
        with self.assertRaises(ValueError):
            verify_mined_chain((), expected_tip=ZERO_HASH, expected_target=0)

    def test_invalid_mining_limits_are_rejected(self) -> None:
        for value in (0, -1, True, False, 1.5, "1"):
            with self.subTest(limit=value):
                with self.assertRaises(ValueError):
                    mine_block(
                        None, ("a" * 64,), timestamp=0,
                        max_attempts=cast(int, value),
                    )

    def test_invalid_mining_target_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            mine_block(None, ("a" * 64,), timestamp=0, target=0)

    def test_existing_timestamp_validation_is_retained(self) -> None:
        with self.assertRaises(ValueError):
            mine_block(None, (), timestamp=0)
        with self.assertRaises(ValueError):
            mine_block(None, ("bad hash",), timestamp=0)
        with self.assertRaises(ValueError):
            mine_block(None, ("a" * 64,), timestamp=-1)
        with self.assertRaises(ValueError):
            replace(self.first, record_ids=list(self.first.record_ids))

    def test_invalid_nested_headers_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            replace(self.first.header, timestamp_header={})
        with self.assertRaises(ValueError):
            replace(self.first, header={})

    def test_underlying_timestamp_format_is_preserved(self) -> None:
        plain = create_timestamp_block(
            None, ("a" * 64,), timestamp=1_700_000_000
        )
        self.assertEqual(self.first.header.timestamp_header, plain.header)


if __name__ == "__main__":
    unittest.main()
