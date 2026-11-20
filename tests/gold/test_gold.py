import json
from pathlib import Path

import pytest
from sqlalchemy import select

from remotefit.domain.audience import Audience
from remotefit.domain.eligibility import LABELS, Assessment, EligibilityScope, verdict
from remotefit.domain.extraction import extract
from remotefit.services.eligibility_config import load_gazetteer, load_policy
from remotefit.services.evaluation import read_gold, reference_audiences, report
from remotefit.store.assessments import latest, save
from remotefit.store.database import build_engine
from remotefit.store.eligibility_sql import projection
from remotefit.store.models import assessments, companies, jobs, metadata, signals

GOLD = Path(__file__).with_name("jobs.jsonl")


def test_recorded_gold_provenance_and_regression():
    rows = read_gold(GOLD)
    assert len(rows) == 150 and len({r["id"] for r in rows}) == 150
    for row in rows:
        assert (
            row["label_provenance"] == "agent-reviewed recorded ATS excerpt; not human-adjudicated"
        )
        for quote in row["evidence_quotes"]:
            assert quote in row["description_text"] or quote in (row["location_raw"] or "")
    result = report(GOLD)
    baseline = json.loads(GOLD.with_name("baseline.json").read_text())
    assert result["confirmed_predictions"] >= 100
    for counts in result["by_audience"].values():
        assert counts["confirmed"] > 0
        assert counts["correct"] / counts["confirmed"] >= 0.90
    assert result["confirmed_precision"] >= max(0.90, baseline["confirmed_precision"] - 0.02)
    assert result["scope_accuracy"] >= baseline["scope_accuracy"] - 0.05
    assert result["brier_score"] <= baseline["brier_score"] + 0.02


@pytest.fixture
def projected(tmp_path):
    engine = build_engine(f"sqlite:///{tmp_path}/parity.db")
    metadata.create_all(engine)
    gazetteer, policy = load_gazetteer(), load_policy()
    values = {}
    with engine.begin() as conn:
        conn.execute(companies.insert().values(id=1, name="Gold", slug="gold", first_seen_at="now"))
    for i, row in enumerate(read_gold(GOLD)):
        truth = EligibilityScope.model_validate(row["true_scope"])
        truth = truth.model_copy(
            update={"countries": gazetteer.expand(truth.regions, truth.countries)}
        )
        for n, assessment in enumerate(
            [
                Assessment(explicit=truth.kind != "unknown", scope=truth),
                extract(row, gazetteer, policy),
            ]
        ):
            job_id = i * 2 + n + 1
            with engine.begin() as conn:
                conn.execute(
                    jobs.insert().values(
                        id=job_id,
                        company_id=1,
                        source="gold",
                        external_id=str(job_id),
                        url=row["url"],
                        title=row["title"],
                        first_seen_at="now",
                        last_seen_at="now",
                        content_hash="gold",
                    )
                )
            save(engine, job_id, assessment)
            values[job_id] = assessment
    # Synthetic boundary values and modes supplement the geographically skewed gold set.
    for p in [None, 0.03, 0.09999, 0.1, 0.34999, 0.35, 0.64999, 0.65, 0.9, 0.97]:
        for mode in ["unknown", "employee", "contractor", "eor"]:
            job_id = len(values) + 1
            with engine.begin() as conn:
                conn.execute(
                    jobs.insert().values(
                        id=job_id,
                        company_id=1,
                        source="gold",
                        external_id=str(job_id),
                        url="https://example.org",
                        title="Boundary",
                        first_seen_at="now",
                        last_seen_at="now",
                        content_hash="gold",
                    )
                )
            assessment = Assessment(
                explicit=False,
                scope=EligibilityScope.model_validate({"hiring_mode": mode}),
                p_intl=p,
            )
            save(engine, job_id, assessment)
            values[job_id] = assessment
    for scope in [
        EligibilityScope(kind="timezone", utc_offset_min=-3, utc_offset_max=3),
        EligibilityScope(kind="timezone", timezone_approximate=True),
        EligibilityScope(
            kind="worldwide", excluded_countries=frozenset({"ZW"}), hiring_mode="employee"
        ),
        EligibilityScope(kind="worldwide", timezone_approximate=True),
    ]:
        job_id = len(values) + 1
        with engine.begin() as conn:
            conn.execute(
                jobs.insert().values(
                    id=job_id,
                    company_id=1,
                    source="gold",
                    external_id=str(job_id),
                    url="https://example.org",
                    title="Boundary",
                    first_seen_at="now",
                    last_seen_at="now",
                    content_hash="gold",
                )
            )
        assessment = Assessment(explicit=True, scope=scope)
        save(engine, job_id, assessment)
        values[job_id] = assessment
    yield engine, values
    engine.dispose()


def test_sql_python_labels_probability_and_filter_parity(projected):
    engine, values = projected
    audiences = reference_audiences() + [
        Audience(
            resident_country="ZW",
            utc_offset=10,
            max_tz_difference_hours=0,
            accepted_hiring_modes=frozenset({"contractor"}),
        ),
        Audience(resident_country="IN", utc_offset=5.5, max_tz_difference_hours=4),
    ]
    with engine.connect() as conn:
        for audience in audiences:
            projected_scope = projection(audience, load_policy())
            label, p, rank = (
                projected_scope.c.label,
                projected_scope.c.probability,
                projected_scope.c.rank,
            )
            rows = conn.execute(select(projected_scope.c.job_id, label, p, rank)).all()
            for job_id, actual, probability, order in rows:
                expected = verdict(values[job_id], audience, load_policy())
                assert actual == expected.label, (job_id, audience)
                assert probability == expected.probability
                assert order == LABELS.index(expected.label)
            for minimum in range(len(LABELS)):
                chosen = set(LABELS[: minimum + 1])
                filtered = set(
                    conn.execute(
                        select(projected_scope.c.job_id).where(label.in_(chosen))
                    ).scalars()
                )
                assert filtered == {
                    job_id
                    for job_id, a in values.items()
                    if verdict(a, audience, load_policy()).label in chosen
                }


def test_assessments_append_only_and_idempotent(projected):
    engine, values = projected
    original = values[1]
    with engine.connect() as conn:
        before = conn.execute(select(assessments.c.id).order_by(assessments.c.id)).scalars().all()
        ledger = conn.execute(select(signals.c.id)).scalars().all()
    assert save(engine, 1, original) is False
    revised = original.model_copy(update={"model_version": "next-version"})
    assert save(engine, 1, revised) is True
    with engine.connect() as conn:
        assert latest(conn, 1) == revised
        assert (
            conn.execute(select(assessments.c.id).order_by(assessments.c.id)).scalars().all()[:-1]
            == before
        )
        assert (
            conn.execute(select(signals.c.id).where(signals.c.id.in_(ledger))).scalars().all()
            == ledger
        )
