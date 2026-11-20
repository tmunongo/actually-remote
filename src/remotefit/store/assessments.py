"""Append-only facts and their current SQL projection, committed atomically."""

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine, delete, select
from sqlalchemy.dialects.sqlite import insert

from remotefit.domain.eligibility import Assessment
from remotefit.store.models import assessments, metadata, signals


def canonical(value: Any) -> str:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")

    def ordered(item):
        if isinstance(item, dict):
            return {k: ordered(v) for k, v in item.items()}
        if isinstance(item, list):
            return sorted((ordered(v) for v in item), key=lambda v: json.dumps(v, sort_keys=True))
        return item

    return json.dumps(ordered(value), sort_keys=True, separators=(",", ":"))


def latest(conn, job_id: int) -> Assessment | None:
    row = (
        conn.execute(
            select(assessments)
            .where(assessments.c.subject_type == "job", assessments.c.subject_id == job_id)
            .order_by(assessments.c.id.desc())
            .limit(1)
        )
        .mappings()
        .first()
    )
    if row is None:
        return None
    ids = json.loads(row["signal_ids_json"] or "[]")
    ledger = []
    if ids:
        for signal in conn.execute(
            select(signals).where(signals.c.id.in_(ids)).order_by(signals.c.id)
        ).mappings():
            ledger.append(
                {
                    **dict(signal),
                    "scope": json.loads(signal["scope_json"]) if signal["scope_json"] else None,
                }
            )
    return Assessment.model_validate(
        {**dict(row), "scope": json.loads(row["scope_json"]), "signals": ledger}
    )


def save(engine: Engine, job_id: int, assessment: Assessment) -> bool:
    now = datetime.now(UTC).isoformat()
    with engine.begin() as conn:
        previous = latest(conn, job_id)
        if previous is not None and canonical(previous) == canonical(assessment):
            return False
        ids = []
        for signal in assessment.signals:
            data = signal.model_dump(exclude={"scope"})
            result = conn.execute(
                signals.insert().values(
                    **data,
                    subject_type="job",
                    subject_id=job_id,
                    scope_json=canonical(signal.scope) if signal.scope else None,
                    observed_at=now,
                )
            )
            assert result.inserted_primary_key is not None
            ids.append(result.inserted_primary_key[0])
        scope = assessment.scope
        conn.execute(
            assessments.insert().values(
                subject_type="job",
                subject_id=job_id,
                model_version=assessment.model_version,
                explicit=int(assessment.explicit),
                p_intl=assessment.p_intl,
                scope_json=canonical(scope),
                signal_ids_json=json.dumps(ids),
                computed_at=now,
            )
        )
        projection = metadata.tables["job_scope"]
        data = dict(
            job_id=job_id,
            kind=scope.kind,
            explicit=int(assessment.explicit),
            p_intl=assessment.p_intl,
            utc_offset_min=scope.utc_offset_min,
            utc_offset_max=scope.utc_offset_max,
            hiring_mode=scope.hiring_mode,
            requires_work_auth=scope.requires_work_authorization,
            timezone_approximate=int(scope.timezone_approximate),
        )
        conn.execute(
            insert(projection)
            .values(**data)
            .on_conflict_do_update(index_elements=["job_id"], set_=data)
        )
        for suffix, countries in (
            ("country", scope.countries),
            ("excluded", scope.excluded_countries),
        ):
            table = metadata.tables[f"job_scope_{suffix}"]
            conn.execute(delete(table).where(table.c.job_id == job_id))
            if countries:
                conn.execute(
                    table.insert(), [{"job_id": job_id, "country": c} for c in sorted(countries)]
                )
    return True
