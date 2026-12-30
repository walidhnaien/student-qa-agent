#!/usr/bin/env python3
"""Deterministic helpers for relative User Story estimation."""

import json
from datetime import datetime, timezone
from pathlib import Path

AUTHORIZED_POINTS = {1, 2, 3, 5}
ADJUSTMENT_POINTS = {1, 2}
NEW_POINTS = {3, 5}
SCORE_BY_COMPLEXITY = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BASELINE_FILE = PROJECT_ROOT / "config" / "estimation-baseline.json"
HISTORY_FILE = PROJECT_ROOT / "config" / "estimation-history.json"


def validate_category(category):
    if category not in ("ADJUSTMENT", "NEW"):
        raise ValueError("Category must be ADJUSTMENT or NEW")


def validate_points(category, points):
    validate_category(category)
    points = int(points)
    if points not in AUTHORIZED_POINTS:
        raise ValueError(f"Unauthorized Story Point value: {points}")
    allowed = ADJUSTMENT_POINTS if category == "ADJUSTMENT" else NEW_POINTS
    if points not in allowed:
        raise ValueError(
            f"Invalid combination: category {category} cannot use {points} SP"
        )
    return points


def complexity_score(dependency, scope, unit_testing):
    values = (dependency, scope, unit_testing)
    unknown = [value for value in values if value not in SCORE_BY_COMPLEXITY]
    if unknown:
        raise ValueError(f"Invalid complexity dimensions: {unknown}")
    return sum(SCORE_BY_COMPLEXITY[value] for value in values)


def initial_points(category, score):
    validate_category(category)
    if not 3 <= int(score) <= 9:
        raise ValueError("Internal complexity score must be between 3 and 9")
    if category == "ADJUSTMENT":
        return 1 if score <= 5 else 2
    return 3 if score <= 5 else 5


def load_json(path, default):
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def get_baseline():
    data = load_json(
        BASELINE_FILE,
        {"version": 1, "references": [], "updated_at": None},
    )
    return data


def get_history():
    return load_json(HISTORY_FILE, {"version": 1, "events": []})


def estimate_reference(reference):
    validate_category(reference["category"])
    score = complexity_score(
        reference["dependency_complexity"],
        reference["scope_complexity"],
        reference["unit_testing_complexity"],
    )
    initial = initial_points(reference["category"], score)
    final_points = validate_points(reference["category"], reference.get("final_points", initial))
    return {
        "jira_issue_key": reference["jira_issue_key"],
        "title": reference["title"],
        "category": reference["category"],
        "functional_operation": reference["functional_operation"],
        "acceptance_criteria": reference.get("acceptance_criteria", ""),
        "repository": reference.get("repository", ""),
        "branch": reference.get("branch", ""),
        "analyzed_commit_sha": reference.get("analyzed_commit_sha"),
        "impacted_components": reference.get("impacted_components", []),
        "estimated_lines_to_analyze": reference.get("estimated_lines_to_analyze"),
        "estimated_lines_to_add": reference.get("estimated_lines_to_add"),
        "estimated_lines_to_modify": reference.get("estimated_lines_to_modify"),
        "estimated_lines_to_delete": reference.get("estimated_lines_to_delete"),
        "dependency_complexity": reference["dependency_complexity"],
        "scope_complexity": reference["scope_complexity"],
        "unit_testing_complexity": reference["unit_testing_complexity"],
        "internal_complexity_score": score,
        "initial_story_points": initial,
        "current_story_points": final_points,
        "estimation_rationale": reference.get("estimation_rationale", ""),
        "comparison_references": reference.get("comparison_references", []),
        "confidence": reference.get("confidence", "LOW"),
        "estimation_date": datetime.now(timezone.utc).isoformat(),
        "estimation_status": reference.get("estimation_status", "PROPOSED"),
        "estimation_history": reference.get("estimation_history", []),
    }


def save_reference(reference):
    estimated = estimate_reference(reference)
    baseline = get_baseline()
    references = baseline["references"]
    existing = next(
        (
            item
            for item in references
            if item["jira_issue_key"] == estimated["jira_issue_key"]
        ),
        None,
    )
    if existing:
        references.remove(existing)
    references.append(estimated)
    baseline["updated_at"] = datetime.now(timezone.utc).isoformat()
    save_json(BASELINE_FILE, baseline)
    return estimated


def propose_recalibration(candidate, references):
    candidate = estimate_reference(candidate)
    proposals = []
    for previous in references:
        if previous["category"] != candidate["category"]:
            continue
        score_delta = (
            candidate["internal_complexity_score"]
            - previous["internal_complexity_score"]
        )
        if abs(score_delta) < 3:
            continue
        if score_delta > 0:
            if candidate["category"] == "ADJUSTMENT":
                previous_new = 1
                candidate_points = 2
            else:
                previous_new = 3
                candidate_points = 5
            candidate_points = validate_points(
                candidate["category"], candidate_points
            )
            if previous["current_story_points"] > previous_new:
                proposals.append({
                    "jira_issue_key": previous["jira_issue_key"],
                    "previous_story_points": previous["current_story_points"],
                    "proposed_story_points": previous_new,
                    "reason":
                        f"{candidate['jira_issue_key']} is significantly "
                        "more complex within the same category.",
                    "technical_evidence":
                        f"Internal score {candidate['internal_complexity_score']} "
                        f"vs {previous['internal_complexity_score']}.",
                })
        if len(proposals) == 0 and candidate["internal_complexity_score"] >= 6:
            candidate_points = validate_points(
                candidate["category"],
                2 if candidate["category"] == "ADJUSTMENT" else 5,
            )
    return proposals


def add_history_event(event):
    required = {
        "jira_issue_key",
        "previous_points",
        "new_points",
        "triggering_issue",
        "reason",
        "technical_evidence",
        "approval_status",
        "jira_update_status",
    }
    missing = sorted(required - event.keys())
    if missing:
        raise ValueError(f"Missing history fields: {missing}")
    history = get_history()
    history["events"].append({
        **event,
        "date": datetime.now(timezone.utc).isoformat(),
    })
    save_json(HISTORY_FILE, history)
    return history["events"][-1]


def print_estimation(reference):
    estimated = estimate_reference(reference)
    print(json.dumps(estimated, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    print_estimation({
        "jira_issue_key": "EXAMPLE-1",
        "title": "Example",
        "category": "ADJUSTMENT",
        "functional_operation": "UPDATE",
        "dependency_complexity": "LOW",
        "scope_complexity": "LOW",
        "unit_testing_complexity": "LOW",
    })
