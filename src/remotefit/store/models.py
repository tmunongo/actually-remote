"""SQLAlchemy 2 catalog and personal tables, using SQLite STRICT storage types.

Timestamps and JSON are TEXT; booleans are checked INTEGERs. No personal data
repository may omit the requesting user_id from its interface or row predicates.
"""

from sqlalchemy import (
    REAL,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
)

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_name)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)


def table(name: str, *columns):
    return Table(name, metadata, *columns, sqlite_strict=True)


def pk():
    return Column("id", Integer, primary_key=True)


def text(name: str, *, required: bool = False, default: str | None = None):
    return Column(name, Text, nullable=not required, server_default=default)


def integer(name: str, *, required: bool = False, default: str | None = None):
    return Column(name, Integer, nullable=not required, server_default=default)


def real(name: str):
    return Column(name, REAL)


def user_id(*, primary: bool = False):
    return Column(
        "user_id",
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=primary,
        nullable=False,
    )


def job_id(*, primary: bool = False):
    return Column("job_id", Integer, ForeignKey("jobs.id"), primary_key=primary, nullable=False)


companies = table(
    "companies",
    pk(),
    text("name", required=True),
    text("slug", required=True),
    text("website"),
    text("domain"),
    text("careers_url"),
    text("hq_country"),
    text("discovered_via"),
    text("first_seen_at", required=True),
    text("notes"),
    text("suppressed_at"),
    text("suppression_reason"),
    UniqueConstraint("slug"),
)
company_ats = table(
    "company_ats",
    pk(),
    Column("company_id", Integer, ForeignKey("companies.id"), nullable=False),
    text("ats", required=True),
    text("board_token", required=True),
    text("board_url"),
    text("status", required=True),
    text("last_ok_at"),
    text("etag"),
    text("last_modified"),
    text("snapshot_ids_json"),
    text("retry_at"),
    UniqueConstraint("ats", "board_token"),
)
jobs = table(
    "jobs",
    pk(),
    Column("company_id", Integer, ForeignKey("companies.id"), nullable=False),
    Column("board_id", Integer, ForeignKey("company_ats.id")),
    integer("missing_runs", required=True, default="0"),
    text("source", required=True),
    text("external_id", required=True),
    text("url", required=True),
    text("apply_url"),
    text("title", required=True),
    text("department"),
    text("location_raw"),
    text("workplace_type"),
    text("description_text"),
    text("description_html_safe"),
    real("salary_min"),
    real("salary_max"),
    text("salary_currency"),
    text("salary_period"),
    text("employment_type"),
    text("role_family"),
    text("seniority"),
    text("tags_json"),
    text("posted_at"),
    text("first_seen_at", required=True),
    text("last_seen_at", required=True),
    text("closed_at"),
    text("suppressed_at"),
    text("content_hash", required=True),
    UniqueConstraint("source", "external_id"),
)
job_raw = table(
    "job_raw",
    job_id(),
    text("fetched_at", required=True),
    Column("payload_zstd", LargeBinary, nullable=False),
)
board_raw = table(
    "board_raw",
    pk(),
    Column("board_id", Integer, ForeignKey("company_ats.id"), nullable=False),
    text("fetched_at", required=True),
    Column("payload_zstd", LargeBinary, nullable=False),
)
signals = table(
    "signals",
    pk(),
    text("subject_type", required=True),
    integer("subject_id", required=True),
    text("kind", required=True),
    integer("polarity", required=True),
    Column("weight", REAL, nullable=False),
    text("scope_json"),
    text("snippet"),
    text("source_url"),
    text("extractor", required=True),
    text("extractor_version", required=True),
    text("observed_at", required=True),
)
assessments = table(
    "assessments",
    pk(),
    text("subject_type", required=True),
    integer("subject_id", required=True),
    text("model_version", required=True),
    integer("explicit", required=True),
    real("p_intl"),
    text("scope_json", required=True),
    text("signal_ids_json"),
    text("computed_at", required=True),
    CheckConstraint("explicit IN (0,1)"),
    CheckConstraint("p_intl IS NULL OR (p_intl > 0 AND p_intl < 1)"),
)

for subject in ("job", "company"):
    target = "jobs" if subject == "job" else "companies"
    id_name = f"{subject}_id"
    table(
        f"{subject}_scope",
        Column(id_name, Integer, ForeignKey(f"{target}.id"), primary_key=True),
        text("kind", required=True),
        integer("explicit", required=True),
        real("p_intl"),
        real("utc_offset_min"),
        real("utc_offset_max"),
        text("hiring_mode"),
        integer("requires_work_auth"),
        integer("timezone_approximate", required=True, default="0"),
        CheckConstraint("explicit IN (0,1)"),
    )
    for suffix in ("country", "excluded"):
        table(
            f"{subject}_scope_{suffix}",
            Column(id_name, Integer, ForeignKey(f"{target}.id"), primary_key=True),
            Column("country", Text, primary_key=True),
        )

fetch_runs = table(
    "fetch_runs",
    pk(),
    text("source"),
    text("started_at"),
    text("finished_at"),
    text("status"),
    text("stats_json"),
    text("error"),
)
users = table(
    "users",
    pk(),
    Column("email", Text(collation="NOCASE"), nullable=False, unique=True),
    text("email_verified_at"),
    integer("is_admin", required=True, default="0"),
    text("status", required=True, default="active"),
    text("created_at", required=True),
    text("last_login_at"),
    CheckConstraint("is_admin IN (0,1)"),
    CheckConstraint("status IN ('active','disabled')"),
)
profiles = table(
    "profiles",
    user_id(primary=True),
    text("resident_country"),
    text("timezone"),
    Column("max_tz_difference_hours", REAL, nullable=False, server_default="4"),
    text("work_authorizations_json", required=True, default="[]"),
    text("accepted_hiring_modes_json", required=True, default='["employee","contractor","eor"]'),
    text("role_families_json"),
    text("seniority_json"),
    text("keywords_json"),
    real("min_salary"),
    text("salary_currency"),
    text("default_min_label", required=True, default="likely"),
    text("digest_frequency", required=True, default="off"),
    integer("share_outcomes", required=True, default="0"),
    text("updated_at", required=True),
    CheckConstraint("share_outcomes IN (0,1)"),
    CheckConstraint("max_tz_difference_hours >= 0 AND max_tz_difference_hours <= 24"),
    CheckConstraint("digest_frequency IN ('off','weekly','daily')"),
)
sessions = table(
    "sessions",
    Column("id_hash", Text, primary_key=True),
    user_id(),
    text("csrf_token", required=True),
    text("created_at", required=True),
    text("last_seen_at", required=True),
    text("expires_at", required=True),
    text("user_agent"),
)
login_tokens = table(
    "login_tokens",
    Column("token_hash", Text, primary_key=True),
    text("email", required=True),
    text("created_at", required=True),
    text("expires_at", required=True),
    text("used_at"),
)
oauth_identities = table(
    "oauth_identities",
    Column("provider", Text, primary_key=True),
    Column("subject", Text, primary_key=True),
    user_id(),
)
user_job_state = table(
    "user_job_state",
    user_id(primary=True),
    job_id(primary=True),
    text("status", required=True),
    text("note"),
    text("updated_at", required=True),
    CheckConstraint("status IN ('saved','applied','hidden')"),
)
applications = table(
    "applications",
    pk(),
    user_id(),
    job_id(),
    text("applied_at"),
    text("outcome"),
    text("outcome_at"),
    text("notes"),
    CheckConstraint(
        "outcome IS NULL OR outcome IN "
        "('no_response','rejected_location','rejected_other','interview','offer')"
    ),
)
saved_searches = table(
    "saved_searches",
    pk(),
    user_id(),
    text("name", required=True),
    text("query_string", required=True),
    text("created_at", required=True),
)
gold_jobs = table(
    "gold_jobs",
    job_id(primary=True),
    text("true_scope_json", required=True),
    Column("labeled_by", Integer, ForeignKey("users.id", ondelete="SET NULL")),
    text("labeled_at"),
)
audit_log = table(
    "audit_log",
    pk(),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="SET NULL")),
    text("action", required=True),
    text("at", required=True),
    text("meta_json"),
)

Index("ix_jobs_company_id", jobs.c.company_id)
Index("ix_jobs_liveness", jobs.c.closed_at, jobs.c.last_seen_at)
Index("ix_signals_subject", signals.c.subject_type, signals.c.subject_id)
Index(
    "ix_assessments_subject",
    assessments.c.subject_type,
    assessments.c.subject_id,
    assessments.c.computed_at,
)
Index("ix_job_scope_country_country", metadata.tables["job_scope_country"].c.country)
Index("ix_sessions_user_id", sessions.c.user_id)
Index("ix_sessions_expires_at", sessions.c.expires_at)

Index("ix_jobs_browse", jobs.c.workplace_type, jobs.c.closed_at, jobs.c.suppressed_at, jobs.c.id)
Index("ix_applications_user_job", applications.c.user_id, applications.c.job_id)

catalog_revision = table(
    "catalog_revision",
    Column("id", Integer, primary_key=True),
    integer("value", required=True, default="0"),
    CheckConstraint("id=1"),
)

Index("ix_audit_user_action_at", audit_log.c.user_id, audit_log.c.action, audit_log.c.at)

career_profiles = table(
    "career_profiles",
    user_id(primary=True),
    integer("revision", required=True, default="0"),
    text("data_json", required=True, default="{}"),
    text("pending_json"),
    text("sources_json", required=True, default="{}"),
)
writing_settings = table(
    "writing_settings",
    user_id(primary=True),
    text("data_json", required=True, default="{}"),
    text("key_ciphertext"),
    text("groq_key_ciphertext"),
    text("lm_studio_key_ciphertext"),
)

job_matches = table(
    "job_matches",
    user_id(primary=True),
    Column("job_id", Integer, ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
    text("fingerprint", required=True),
    text("result_json", required=True),
    text("computed_at", required=True),
)

application_drafts = table(
    "application_drafts",
    pk(),
    user_id(),
    Column("job_id", Integer, ForeignKey("jobs.id", ondelete="SET NULL")),
    text("company", required=True),
    text("title", required=True),
    text("job_snapshot_json", required=True),
    text("career_snapshot_json", required=True),
    integer("current_revision", required=True, default="1"),
    integer("sequence", required=True, default="1"),
    text("status", required=True, default="draft"),
    text("created_at", required=True),
    text("updated_at", required=True),
)
Index(
    "ix_application_drafts_user_updated",
    application_drafts.c.user_id,
    application_drafts.c.updated_at,
)
document_revisions = table(
    "document_revisions",
    Column(
        "draft_id",
        Integer,
        ForeignKey("application_drafts.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("number", Integer, primary_key=True),
    text("resume_md", required=True),
    text("cover_md", required=True),
    text("paper", required=True),
    text("sources_json", required=True, default="[]"),
    text("kind", required=True, default="edit"),
    text("created_at", required=True),
)
document_runs = table(
    "document_runs",
    pk(),
    Column(
        "draft_id", Integer, ForeignKey("application_drafts.id", ondelete="CASCADE"), nullable=False
    ),
    text("mode", required=True),
    text("status", required=True),
    integer("input_revision", required=True),
    text("snapshot_json", required=True),
    integer("candidate_revision"),
    text("message"),
    text("created_at", required=True),
    text("updated_at", required=True),
)

Index(
    "ux_document_runs_active",
    document_runs.c.draft_id,
    unique=True,
    sqlite_where=document_runs.c.status.in_(["queued", "running"]),
)
