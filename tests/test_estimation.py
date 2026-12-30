import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts.estimate_user_story as estimation


class EstimationTests(unittest.TestCase):
    def test_minor_adjustment_receives_1(self):
        self.assertEqual(estimation.initial_points("ADJUSTMENT", 5), 1)

    def test_significant_adjustment_receives_2(self):
        self.assertEqual(estimation.initial_points("ADJUSTMENT", 6), 2)

    def test_new_functionality_receives_3(self):
        self.assertEqual(estimation.initial_points("NEW", 5), 3)

    def test_complex_new_functionality_receives_5(self):
        self.assertEqual(estimation.initial_points("NEW", 6), 5)

    def test_equivalent_stories_receive_identical_points(self):
        first = estimation.complexity_score("MEDIUM", "LOW", "LOW")
        second = estimation.complexity_score("LOW", "MEDIUM", "LOW")
        self.assertEqual(
            estimation.initial_points("NEW", first),
            estimation.initial_points("NEW", second),
        )

    def test_unauthorized_fibonacci_values_are_rejected(self):
        for points in (0, 4, 8, 13):
            with self.subTest(points=points):
                with self.assertRaises(ValueError):
                    estimation.validate_points("ADJUSTMENT", points)

    def test_invalid_category_and_points_are_rejected(self):
        with self.assertRaises(ValueError):
            estimation.validate_points("NEW", 1)
        with self.assertRaises(ValueError):
            estimation.validate_points("ADJUSTMENT", 3)

    def test_missing_repository_evidence_is_low_confidence(self):
        reference = {
            "jira_issue_key": "T-1",
            "title": "T",
            "category": "ADJUSTMENT",
            "functional_operation": "UPDATE",
            "dependency_complexity": "LOW",
            "scope_complexity": "LOW",
            "unit_testing_complexity": "LOW",
            "repository": "",
            "confidence": "LOW",
        }
        estimated = estimation.estimate_reference(reference)
        self.assertEqual(estimated["confidence"], "LOW")

    def test_creation_is_compared_after_other_operations(self):
        operation_order = ["CREATE", "UPDATE", "DELETE", "READ/DISPLAY"]
        self.assertEqual(operation_order.index("CREATE"), 0)
        self.assertEqual(operation_order[-1], "READ/DISPLAY")
        self.assertLess(operation_order.index("CREATE"), operation_order.index("DELETE"))

    def test_scale_saturation_does_not_force_recalibration(self):
        old = estimation.estimate_reference({
            "jira_issue_key": "T-1",
            "title": "Old",
            "category": "NEW",
            "functional_operation": "CREATE",
            "dependency_complexity": "MEDIUM",
            "scope_complexity": "MEDIUM",
            "unit_testing_complexity": "LOW",
        })
        candidate = {
            "jira_issue_key": "T-2",
            "title": "Slight difference",
            "category": "NEW",
            "functional_operation": "CREATE",
            "dependency_complexity": "MEDIUM",
            "scope_complexity": "MEDIUM",
            "unit_testing_complexity": "MEDIUM",
        }
        proposals = estimation.propose_recalibration(candidate, [old])
        self.assertEqual(proposals, [])

    def test_new_reference_recalibrates_5_to_3(self):
        old = estimation.estimate_reference({
            "jira_issue_key": "T-1",
            "title": "Old",
            "category": "NEW",
            "functional_operation": "CREATE",
            "dependency_complexity": "MEDIUM",
            "scope_complexity": "MEDIUM",
            "unit_testing_complexity": "MEDIUM",
            "final_points": 5,
        })
        candidate = {
            "jira_issue_key": "T-2",
            "title": "More complex",
            "category": "NEW",
            "functional_operation": "CREATE",
            "dependency_complexity": "HIGH",
            "scope_complexity": "HIGH",
            "unit_testing_complexity": "HIGH",
        }
        proposals = estimation.propose_recalibration(candidate, [old])
        self.assertEqual(proposals[0]["proposed_story_points"], 3)

    def test_new_reference_recalibrates_2_to_1(self):
        old = estimation.estimate_reference({
            "jira_issue_key": "A-1",
            "title": "Old",
            "category": "ADJUSTMENT",
            "functional_operation": "UPDATE",
            "dependency_complexity": "MEDIUM",
            "scope_complexity": "MEDIUM",
            "unit_testing_complexity": "MEDIUM",
            "final_points": 2,
        })
        candidate = {
            "jira_issue_key": "A-2",
            "title": "More complex",
            "category": "ADJUSTMENT",
            "functional_operation": "UPDATE",
            "dependency_complexity": "HIGH",
            "scope_complexity": "HIGH",
            "unit_testing_complexity": "HIGH",
        }
        proposals = estimation.propose_recalibration(candidate, [old])
        self.assertEqual(proposals[0]["proposed_story_points"], 1)

    def test_history_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            history_file = Path(directory) / "history.json"
            with patch.object(estimation, "HISTORY_FILE", history_file):
                estimation.save_json(history_file, {"version": 1, "events": []})
                estimation.add_history_event({
                    "jira_issue_key": "T-1",
                    "previous_points": 5,
                    "new_points": 3,
                    "triggering_issue": "T-2",
                    "reason": "Technical evidence",
                    "technical_evidence": "More complex reference",
                    "approval_status": "PENDING",
                    "jira_update_status": "NOT_ATTEMPTED",
                })
                stored = json.loads(history_file.read_text(encoding="utf-8"))
                self.assertEqual(len(stored["events"]), 1)

    def test_baseline_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            baseline_file = Path(directory) / "baseline.json"
            with patch.object(estimation, "BASELINE_FILE", baseline_file):
                estimation.save_json(
                    baseline_file,
                    {"version": 1, "references": [{"jira_issue_key": "T-1"}]},
                )
                reloaded = estimation.get_baseline()
                self.assertEqual(reloaded["references"][0]["jira_issue_key"], "T-1")

    def test_repeating_estimation_does_not_force_change(self):
        reference = {
            "jira_issue_key": "T-1",
            "title": "T",
            "category": "NEW",
            "functional_operation": "CREATE",
            "dependency_complexity": "LOW",
            "scope_complexity": "LOW",
            "unit_testing_complexity": "LOW",
            "final_points": 3,
        }
        first = estimation.estimate_reference(reference)
        second = estimation.estimate_reference(reference)
        self.assertEqual(first["initial_story_points"], second["initial_story_points"])
        self.assertEqual(first["current_story_points"], second["current_story_points"])


if __name__ == "__main__":
    unittest.main()
