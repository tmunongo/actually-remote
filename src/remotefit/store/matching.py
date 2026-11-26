"""One saved match per owner and job, valid only for its exact inputs."""

from sqlalchemy import Engine, select
from sqlalchemy.dialects.sqlite import insert

from remotefit.domain.matching import MatchRating
from remotefit.store.clock import instant
from remotefit.store.models import job_matches


class MatchStore:
    def __init__(self, engine: Engine):
        self.engine = engine

    def get(self, owner: int, job_id: int, fingerprint: str) -> MatchRating | None:
        with self.engine.connect() as conn:
            result = conn.execute(
                select(job_matches.c.result_json).where(
                    job_matches.c.user_id == owner,
                    job_matches.c.job_id == job_id,
                    job_matches.c.fingerprint == fingerprint,
                )
            ).scalar_one_or_none()
        return MatchRating.model_validate_json(result) if result else None

    def save(self, owner: int, job_id: int, fingerprint: str, rating: MatchRating) -> None:
        values = {
            "fingerprint": fingerprint,
            "result_json": rating.model_dump_json(),
            "computed_at": instant(),
        }
        with self.engine.begin() as conn:
            conn.execute(
                insert(job_matches)
                .values(user_id=owner, job_id=job_id, **values)
                .on_conflict_do_update(index_elements=["user_id", "job_id"], set_=values)
            )
