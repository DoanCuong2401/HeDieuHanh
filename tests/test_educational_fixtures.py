"""Independent deterministic checks of five safe synthetic fixtures."""

import unittest

from fuzzer.educational_fixtures import FIXTURE_IDS, run_fixture


class EducationalFixtureTests(unittest.TestCase):
    def check_fixture(self, fixture_id, expected):
        first = run_fixture(fixture_id, enabled=True)
        self.assertEqual(first.fixture_id, fixture_id)
        self.assertTrue(first.detected)
        self.assertEqual(first.origin, "synthetic_fixture")
        self.assertEqual(first.diagnostic, expected)
        # Executing every OTHER fixture must not affect repeated results.
        for other in reversed(FIXTURE_IDS):
            if other != fixture_id:
                run_fixture(other, enabled=True)
        self.assertEqual(run_fixture(fixture_id, enabled=True), first)

    def test_edu001_mock_poison_mismatch(self):
        self.check_fixture("EDU001", "EDU001 mock poison mismatch offset=63 expected=0xdf observed=0x00")

    def test_edu002_mock_bounds_validation(self):
        self.check_fixture("EDU002", "EDU002 mock bounds rejected requested=65 capacity=64")

    def test_edu003_duplicate_release_bookkeeping(self):
        self.check_fixture("EDU003", "EDU003 duplicate release rejected resource=mock-resource")

    def test_edu004_checked_arithmetic(self):
        self.check_fixture("EDU004", "EDU004 checked multiplication overflow count=9223372036854775809 size=2")

    def test_edu005_accounting_imbalance(self):
        self.check_fixture("EDU005", "EDU005 resource imbalance allocated=2 released=1 expected_delta=0 outstanding=1")

    def test_disabled_by_default_and_unknown_id(self):
        self.assertEqual(len(set(FIXTURE_IDS)), 5)
        for fixture_id in FIXTURE_IDS:
            with self.subTest(fixture_id=fixture_id), self.assertRaises(ValueError):
                run_fixture(fixture_id)
        with self.assertRaises(ValueError):
            run_fixture("EDU999", enabled=True)
        with self.assertRaises(ValueError):
            run_fixture("EDU001", enabled=1)


if __name__ == "__main__":
    unittest.main()
