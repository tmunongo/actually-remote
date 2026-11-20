"""Reproducible scope and verdict evaluation on recorded, independently labeled excerpts."""

import json
from pathlib import Path
from typing import Any

from remotefit.domain.audience import Audience
from remotefit.domain.eligibility import EligibilityScope, evaluate, verdict
from remotefit.domain.extraction import extract
from remotefit.services.eligibility_config import load_gazetteer, load_policy
from remotefit.store.assessments import canonical


def reference_audiences() -> list[Audience]:
    offsets = {"ZW": 2, "NG": 1, "KE": 3, "IN": 5.5, "BR": -3, "DE": 1, "GB": 0, "US": -5}
    return [Audience(resident_country=c, utc_offset=o) for c, o in offsets.items()] + [
        Audience(resident_country="ZW", utc_offset=2, authorized_countries=frozenset({"US", "GB"}))
    ]


def read_gold(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def report(path: Path) -> dict[str, Any]:
    gazetteer, policy = load_gazetteer(), load_policy()
    predicted = correct = scopes = scope_correct = 0
    squared = []
    bins: dict[int, list[tuple[float, int]]] = {i: [] for i in range(10)}
    errors = []
    by_country = {}
    for job in read_gold(path):
        truth = EligibilityScope.model_validate(job["true_scope"])
        truth = truth.model_copy(
            update={"countries": gazetteer.expand(truth.regions, truth.countries)}
        )
        assessment = extract(job, gazetteer, policy)
        scope = assessment.scope
        scope_ok = (
            scope.kind,
            scope.countries,
            scope.excluded_countries,
            scope.utc_offset_min,
            scope.utc_offset_max,
            scope.timezone_approximate,
        ) == (
            truth.kind,
            truth.countries,
            truth.excluded_countries,
            truth.utc_offset_min,
            truth.utc_offset_max,
            truth.timezone_approximate,
        )
        scopes += 1
        scope_correct += scope_ok
        if not scope_ok:
            errors.append(
                {
                    "id": job["id"],
                    "predicted": json.loads(canonical(scope)),
                    "expected": json.loads(canonical(truth)),
                }
            )
        for audience in reference_audiences():
            label = verdict(assessment, audience, policy)
            expected = evaluate(truth, audience)
            name = audience.resident_country + ("+auth" if audience.authorized_countries else "")
            counts = by_country.setdefault(name, {"confirmed": 0, "correct": 0})
            if label.label == "confirmed":
                predicted += 1
                correct += expected == "yes"
                counts["confirmed"] += 1
                counts["correct"] += expected == "yes"
            # Approximate and unknown truth cannot be assigned a binary outcome.
            if expected in {"yes", "no"} and label.probability is not None:
                y = int(expected == "yes")
                squared.append((label.probability - y) ** 2)
                bins[min(9, int(label.probability * 10))].append((label.probability, y))
    return {
        "provenance": (
            "Agent-reviewed development excerpts; not human-adjudicated or held-out calibration."
        ),
        "jobs": scopes,
        "scope_accuracy": scope_correct / scopes,
        "confirmed_predictions": predicted,
        "confirmed_correct": correct,
        "confirmed_precision": correct / predicted if predicted else None,
        "brier_score": sum(squared) / len(squared) if squared else None,
        "binary_observations": len(squared),
        "by_audience": by_country,
        "reliability": [
            {
                "decile": f"{i / 10:.1f}–{(i + 1) / 10:.1f}",
                "n": len(rows),
                "mean_prediction": sum(p for p, _ in rows) / len(rows) if rows else None,
                "observed_fraction": sum(y for _, y in rows) / len(rows) if rows else None,
            }
            for i, rows in bins.items()
        ],
        "scope_errors": errors,
    }
