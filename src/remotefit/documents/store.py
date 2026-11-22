"""Snapshot documents and compare-and-swap edits; all access uses the local owner."""

import json

from sqlalchemy import Engine, insert, select, update

from remotefit.career.models import CareerProfile
from remotefit.career.store import Conflict
from remotefit.documents.composing import compose_resume
from remotefit.store.clock import instant
from remotefit.store.models import application_drafts as drafts
from remotefit.store.models import document_revisions as revisions
from remotefit.store.models import document_runs as runs


class DocumentStore:
    def __init__(self, engine: Engine):
        self.engine = engine

    def create(self, owner: int, job: dict, profile: CareerProfile, paper: str) -> int:
        now = instant()
        with self.engine.begin() as conn:
            draft_id = conn.execute(
                insert(drafts)
                .values(
                    user_id=owner,
                    job_id=job.get("id"),
                    company=job["company"],
                    title=job["title"],
                    job_snapshot_json=json.dumps(job),
                    career_snapshot_json=profile.model_dump_json(),
                    created_at=now,
                    updated_at=now,
                )
                .returning(drafts.c.id)
            ).scalar_one()
            conn.execute(
                insert(revisions).values(
                    draft_id=draft_id,
                    number=1,
                    resume_md=compose_resume(profile),
                    cover_md=f"# {profile.name}\n\nDear Hiring Manager,\n\n",
                    paper=paper,
                    kind="initial",
                    created_at=now,
                )
            )
        return draft_id

    def get(self, owner: int, draft_id: int) -> dict:
        with self.engine.connect() as conn:
            row = (
                conn.execute(
                    select(drafts).where(drafts.c.id == draft_id, drafts.c.user_id == owner)
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            raise LookupError("Application not found")
        return dict(row)

    def revision(self, owner: int, draft_id: int, number: int | None = None) -> dict:
        draft = self.get(owner, draft_id)
        with self.engine.connect() as conn:
            row = (
                conn.execute(
                    select(revisions).where(
                        revisions.c.draft_id == draft_id,
                        revisions.c.number == (number or draft["current_revision"]),
                    )
                )
                .mappings()
                .one_or_none()
            )
        if row is None:
            raise LookupError("Revision not found")
        return dict(row)

    def history(self, owner: int, draft_id: int) -> list[dict]:
        self.get(owner, draft_id)
        with self.engine.connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    select(revisions)
                    .where(revisions.c.draft_id == draft_id)
                    .order_by(revisions.c.number.desc())
                ).mappings()
            ]

    def list(self, owner: int) -> list[dict]:
        with self.engine.connect() as conn:
            return [
                dict(r)
                for r in conn.execute(
                    select(drafts)
                    .where(drafts.c.user_id == owner)
                    .order_by(drafts.c.updated_at.desc())
                ).mappings()
            ]

    def save(
        self,
        owner: int,
        draft_id: int,
        expected: int,
        resume: str,
        cover: str,
        paper: str,
        *,
        kind: str = "edit",
        sources: list | None = None,
        candidate: bool = False,
    ) -> int:
        if paper not in {"A4", "Letter"} or max(len(resume), len(cover)) > 100_000:
            raise ValueError("Choose A4 or Letter and keep each document under 100,000 characters")
        self.get(owner, draft_id)
        with self.engine.begin() as conn:
            sequence = conn.execute(
                update(drafts)
                .where(
                    drafts.c.id == draft_id,
                    drafts.c.user_id == owner,
                    drafts.c.current_revision == expected,
                )
                .values(sequence=drafts.c.sequence + 1, updated_at=instant())
                .returning(drafts.c.sequence)
            ).scalar_one_or_none()
            if sequence is None:
                raise Conflict(
                    "This application changed in another tab. Copy your edits before reloading."
                )
            if sources is None:
                sources = json.loads(
                    conn.execute(
                        select(revisions.c.sources_json).where(
                            revisions.c.draft_id == draft_id, revisions.c.number == expected
                        )
                    ).scalar_one()
                )
            conn.execute(
                insert(revisions).values(
                    draft_id=draft_id,
                    number=sequence,
                    resume_md=resume,
                    cover_md=cover,
                    paper=paper,
                    sources_json=json.dumps(sources),
                    kind=kind,
                    created_at=instant(),
                )
            )
            if not candidate:
                conn.execute(
                    update(drafts).where(drafts.c.id == draft_id).values(current_revision=sequence)
                )
        return sequence

    def mark_applied(self, owner: int, draft_id: int) -> None:
        self.get(owner, draft_id)
        with self.engine.begin() as conn:
            conn.execute(
                update(drafts)
                .where(drafts.c.id == draft_id, drafts.c.user_id == owner)
                .values(status="applied", updated_at=instant())
            )

    def recover_runs(self):
        with self.engine.begin() as conn:
            conn.execute(
                update(runs)
                .where(runs.c.status.in_(["queued", "running"]))
                .values(
                    status="interrupted",
                    message="The app restarted. Your saved documents are safe; retry when ready.",
                    updated_at=instant(),
                )
            )
