"""Host-only minimization, record integrity and subprocess replay checks."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from fuzzer.educational_fixtures import EXPECTED_DIAGNOSTICS, FIXTURE_IDS
from fuzzer.fixture_minimization import build_record, replay_record, run_sequence, save_records


class FixtureMinimizationTests(unittest.TestCase):
    def check_record(self, fixture_id):
        record = build_record(fixture_id, enabled=True)
        self.assertEqual(record, build_record(fixture_id, enabled=True))
        self.assertEqual(record["fixture_id"], fixture_id)
        self.assertEqual(record["original_length"], 7)
        self.assertEqual(record["reduced_length"], 1)
        self.assertEqual(record["reduced_sequence"], [{"name": "fixture", "args": [fixture_id]}])
        self.assertEqual(record["expected_diagnostic"], EXPECTED_DIAGNOSTICS[fixture_id])
        self.assertEqual(record["observed_diagnostic"], record["expected_diagnostic"])
        evidence = record["reproducibility"]
        self.assertEqual(evidence["status"], "PASS")
        self.assertTrue(evidence["failure_identity_preserved"])
        self.assertTrue(evidence["deterministic"])
        self.assertTrue(evidence["one_deletion_minimal"])
        self.assertEqual(len(evidence["original_observations"]), 3)
        self.assertEqual(len(evidence["reduced_observations"]), 3)
        saved = deepcopy(record)
        replay = replay_record(record, enabled=True)
        self.assertEqual(record, saved)
        self.assertEqual(replay["status"], "PASS")
        self.assertFalse(replay["kernel_bug_reproduction"])
        # Removing the target makes the decoy detectable. Reduction must not
        # mistake that different synthetic failure for the original identity.
        without_target = [step for step in record["original_sequence"]
                          if step != record["reduced_sequence"][0]]
        decoy = run_sequence(without_target, enabled=True)
        self.assertIsNotNone(decoy)
        self.assertNotEqual(decoy.fixture_id, fixture_id)
        self.assertIsNone(run_sequence([], enabled=True))

    def test_edu001_poison_minimization(self):
        self.check_record("EDU001")

    def test_edu002_bounds_minimization(self):
        self.check_record("EDU002")

    def test_edu003_duplicate_release_minimization(self):
        self.check_record("EDU003")

    def test_edu004_arithmetic_minimization(self):
        self.check_record("EDU004")

    def test_edu005_imbalance_minimization(self):
        self.check_record("EDU005")

    def test_disabled_defaults_and_invalid_sequences(self):
        for callback, args in ((build_record, ("EDU001",)), (run_sequence, ([],)),
                               (replay_record, ({},))):
            with self.subTest(callback=callback), self.assertRaises(ValueError):
                callback(*args)
        for sequence in (None, "fixture", [{"name": "fixture", "args": ["EDU999"]}],
                         [{"name": "noop", "args": [1]}], [{"name": "fork", "args": []}],
                         [{"name": "noop", "args": []}] * 257):
            with self.subTest(sequence_type=type(sequence)), self.assertRaises(ValueError):
                run_sequence(sequence, enabled=True)
        for repeats in (True, 0, 1, 101, 3.0):
            with self.subTest(repeats=repeats), self.assertRaises(ValueError):
                build_record("EDU001", enabled=True, repetitions=repeats)

    def test_replay_rejects_tampered_identity_diagnostics_and_evidence(self):
        pristine = build_record("EDU001", enabled=True)
        changes = [
            ("fixture_id", "EDU002"), ("expected_diagnostic", "invented"),
            ("observed_diagnostic", "invented"), ("original_length", 100),
            ("reduced_length", True), ("origin", "qemu"), ("schema_version", True),
            ("reduced_sequence", []),
            ("reduced_sequence", [{"name": "fixture", "args": ["EDU002"]}]),
            ("reduced_sequence", [{"name": "fixture", "args": ["EDU003"]}]),
        ]
        for key, value in changes:
            altered = deepcopy(pristine)
            altered[key] = value
            if key == "reduced_sequence":
                altered["reduced_length"] = len(value)
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                replay_record(altered, enabled=True)
        for key, value in (("status", "FAIL"), ("failure_identity_preserved", False),
                           ("failure_identity_preserved", 1), ("deterministic", False),
                           ("repetitions_per_sequence", True), ("original_observations", [])):
            altered = deepcopy(pristine)
            altered["reproducibility"][key] = value
            with self.subTest(evidence_key=key), self.assertRaises(ValueError):
                replay_record(altered, enabled=True)

    def test_saved_records_and_replay_are_deterministic_from_other_cwd(self):
        script = Path(__file__).resolve().parents[1] / "scripts/replay_bug.sh"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "fixture records with spaces"
            paths = save_records(output, enabled=True)
            first_contents = {path: path.read_bytes() for path in paths}
            second_paths = save_records(output, enabled=True)
            self.assertTrue(set(paths).isdisjoint(second_paths))
            self.assertEqual([path.read_bytes() for path in second_paths], list(first_contents.values()))
            for path in paths:
                outputs = []
                for _ in range(2):
                    result = subprocess.run(["bash", str(script), str(path)], cwd=root,
                                            capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn('"failure_identity_preserved": true', result.stdout)
                    self.assertIn('"kernel_bug_reproduction": false', result.stdout)
                    self.assertIn('"fixture_id": "' + path.stem + '"', result.stdout)
                    self.assertIn("not actual kernel bug reproduction", result.stdout)
                    outputs.append(result.stdout)
                self.assertEqual(outputs[0], outputs[1])
                self.assertEqual(path.read_bytes(), first_contents[path])

    def test_replay_cli_fails_closed_for_bad_records_and_legacy_identity(self):
        script = Path(__file__).resolve().parents[1] / "scripts/replay_bug.sh"
        with tempfile.TemporaryDirectory() as directory:
            case = Path(directory) / "case.json"
            record = build_record("EDU001", enabled=True)
            record["observed_diagnostic"] = "wrong diagnostic"
            for payload in (record, {"origin": "synthetic_fixture"},
                            {"case_id": "not-reproduced", "operations": []}):
                case.write_text(json.dumps(payload), encoding="utf-8")
                result = subprocess.run(["bash", str(script), str(case)], capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Replay failed:", result.stderr)
            case.write_text("{broken", encoding="utf-8")
            result = subprocess.run(["bash", str(script), str(case)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
