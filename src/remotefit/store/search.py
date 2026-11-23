"""SQLite FTS, facets and keyset pagination behind one replaceable interface."""

import re
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import REAL, Engine, Integer, and_, func, literal, or_, select, text, union_all

from remotefit.domain.audience import Audience
from remotefit.domain.eligibility import Policy
from remotefit.domain.search import SearchParams
from remotefit.store.assessments import latest
from remotefit.store.eligibility_sql import projection
from remotefit.store.models import companies, jobs, metadata, user_job_state

PAGE_SIZE = 25
ANNUAL = ("year", "yearly", "annual", "annually", "per-year", "1 year")


def search_terms(value: str) -> str:
    return " AND ".join('"' + term + '"' for term in re.findall(r"[^\W_]+", value, re.UNICODE))


class SearchIndex(Protocol):
    def search(
        self,
        query: SearchParams,
        *,
        user_id: int | None,
        after: dict[str, Any] | None = None,
        audience: Audience | None = None,
    ) -> dict[str, Any]: ...
    def detail(
        self, job_id: int, *, user_id: int | None, audience: Audience | None = None
    ) -> dict[str, Any] | None: ...


class SQLiteSearchIndex:
    def __init__(self, engine: Engine, policy: Policy | None = None):
        self.engine = engine
        self.policy = policy or Policy()

    def _base(
        self,
        query: SearchParams,
        user_id: int | None,
        exclude: str = "",
        *,
        include_hidden: bool = False,
        audience: Audience | None = None,
        eligibility=None,
    ):
        scope = metadata.tables["job_scope"]
        kind = func.coalesce(scope.c.kind, "unknown")
        state = user_job_state.c.status if user_id is not None else literal(None)
        source = jobs.join(companies).outerjoin(scope, scope.c.job_id == jobs.c.id)
        if user_id is not None:
            source = source.outerjoin(
                user_job_state,
                and_(user_job_state.c.job_id == jobs.c.id, user_job_state.c.user_id == user_id),
            )
        filters = [
            jobs.c.closed_at.is_(None),
            jobs.c.suppressed_at.is_(None),
            companies.c.suppressed_at.is_(None),
        ]
        rank = literal(0.0)
        terms = search_terms(query.q)
        if query.q:
            if terms:
                matches = (
                    text(
                        "SELECT rowid AS job_id, bm25(jobs_fts,10,5,1,2) AS score "
                        "FROM jobs_fts WHERE jobs_fts MATCH :terms"
                    )
                    .columns(job_id=Integer, score=REAL)
                    .bindparams(terms=terms)
                    .subquery("matches")
                )
                source = source.join(matches, matches.c.job_id == jobs.c.id)
                rank = matches.c.score
            else:
                filters.append(literal(False))
        if exclude != "workplace" and query.workplace != "any":
            filters.append(func.coalesce(jobs.c.workplace_type, "unknown") == query.workplace)
        if exclude != "scope" and query.scope:
            filters.append(kind == query.scope)
        if exclude != "source" and query.source:
            filters.append(jobs.c.source == query.source)
        if exclude != "role" and query.role:
            filters.append(jobs.c.role_family.in_(query.role))
        if exclude != "seniority" and query.seniority:
            filters.append(jobs.c.seniority.in_(query.seniority))
        salary = func.coalesce(jobs.c.salary_max, jobs.c.salary_min, -1)
        if query.salary:
            filters.append(salary >= 0)
        if query.currency:
            filters.append(jobs.c.salary_currency == query.currency)
        if query.min_salary is not None or query.sort == "salary":
            filters.append(func.lower(jobs.c.salary_period).in_(ANNUAL))
        if query.min_salary is not None:
            filters.append(salary >= query.min_salary)
        if query.days:
            filters.append(
                func.coalesce(jobs.c.posted_at, jobs.c.first_seen_at)
                >= (datetime.now(UTC) - timedelta(days=query.days)).isoformat()
            )
        if user_id is not None:
            if exclude != "status" and query.status:
                filters.append(state == query.status)
            elif exclude != "status" and not include_hidden:
                filters.append(or_(state.is_(None), state != "hidden"))
        if eligibility is not None:
            source = source.outerjoin(eligibility, eligibility.c.job_id == jobs.c.id)
            label = func.coalesce(eligibility.c.label, "unclear")
            probability = eligibility.c.probability
            eligibility_rank = func.coalesce(eligibility.c.rank, 2)
        else:
            label, probability, eligibility_rank = literal(None), literal(None), literal(2)
        if exclude != "label" and query.label and audience is not None:
            filters.append(label.in_(query.label))
        columns = {
            "label": label,
            "probability": probability,
            "eligibility": eligibility_rank,
            "scope": kind,
            "source": jobs.c.source,
            "workplace": func.coalesce(jobs.c.workplace_type, "unknown"),
            "role": jobs.c.role_family,
            "seniority": jobs.c.seniority,
            "status": state,
            "rank": rank,
            "salary": salary,
            "newest": func.coalesce(jobs.c.posted_at, jobs.c.first_seen_at),
        }
        return source, filters, columns

    def search(
        self,
        query: SearchParams,
        *,
        user_id: int | None,
        after: dict[str, Any] | None = None,
        audience: Audience | None = None,
    ) -> dict[str, Any]:
        eligibility = projection(audience, self.policy) if audience else None
        source, filters, columns = self._base(
            query, user_id, audience=audience, eligibility=eligibility
        )
        order_value = columns["rank" if query.sort == "relevance" else query.sort]
        state = user_job_state.c.status if user_id is not None else literal(None)
        statement = (
            select(
                jobs,
                companies.c.name.label("company_name"),
                columns["scope"].label("scope_kind"),
                state.label("personal_status"),
                columns["label"].label("eligibility_label"),
                columns["probability"].label("eligibility_probability"),
                order_value.label("order_value"),
                columns["newest"].label("order_date"),
            )
            .select_from(source)
            .where(*filters)
        )
        if after:
            comparison = (
                order_value > after["value"]
                if query.sort in {"relevance", "eligibility"}
                else order_value < after["value"]
            )
            tie = jobs.c.id < after["id"]
            if query.sort == "eligibility":
                tie = or_(
                    columns["newest"] < after["date"],
                    and_(columns["newest"] == after["date"], tie),
                )
            statement = statement.where(or_(comparison, and_(order_value == after["value"], tie)))
        statement = statement.order_by(
            order_value.asc() if query.sort in {"relevance", "eligibility"} else order_value.desc(),
            *([columns["newest"].desc()] if query.sort == "eligibility" else []),
            jobs.c.id.desc(),
        ).limit(PAGE_SIZE + 1)
        with self.engine.connect() as conn:
            rows = [dict(row) for row in conn.execute(statement).mappings()]
            aggregates = [
                select(literal("__total"), literal(""), func.count())
                .select_from(source)
                .where(*filters)
            ]
            for name in ("label", "scope", "source", "workplace", "role", "seniority", "status"):
                if (name == "status" and user_id is None) or (name == "label" and audience is None):
                    continue
                facet_source, facet_filters, facet_columns = self._base(
                    query, user_id, name, audience=audience, eligibility=eligibility
                )
                column = facet_columns[name]
                aggregates.append(
                    select(literal(name), column, func.count())
                    .select_from(facet_source)
                    .where(*facet_filters)
                    .group_by(column)
                )
            facets = {}
            total = 0
            for name, value, count in conn.execute(union_all(*aggregates)):
                if name == "__total":
                    total = count
                elif value is not None:
                    facets.setdefault(name, {})[value] = count
        return {
            "rows": rows[:PAGE_SIZE],
            "more": len(rows) > PAGE_SIZE,
            "total": total,
            "facets": facets,
        }

    def detail(
        self, job_id: int, *, user_id: int | None, audience: Audience | None = None
    ) -> dict[str, Any] | None:
        query = SearchParams(workplace="any")
        source, filters, columns = self._base(
            query, user_id, include_hidden=True, audience=audience
        )
        state = user_job_state.c.status if user_id is not None else literal(None)
        note = user_job_state.c.note if user_id is not None else literal(None)
        with self.engine.connect() as conn:
            row = (
                conn.execute(
                    select(
                        jobs,
                        companies.c.name.label("company_name"),
                        companies.c.website.label("company_website"),
                        columns["scope"].label("scope_kind"),
                        state.label("personal_status"),
                        note.label("personal_note"),
                    )
                    .select_from(source)
                    .where(*filters, jobs.c.id == job_id)
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return None
            assessment = latest(conn, job_id)
            return dict(row) | {"assessment": assessment}
