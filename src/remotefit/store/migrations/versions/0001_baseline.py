"""Initial STRICT catalog, account tables and contentless FTS5 index.

Frozen DDL: intentionally independent of future model changes.
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE assessments (
            id INTEGER NOT NULL,
            subject_type TEXT NOT NULL,
            subject_id INTEGER NOT NULL,
            model_version TEXT NOT NULL,
            explicit INTEGER NOT NULL,
            p_intl REAL,
            scope_json TEXT NOT NULL,
            signal_ids_json TEXT,
            computed_at TEXT NOT NULL,
            CONSTRAINT pk_assessments PRIMARY KEY (id),
            CHECK (explicit IN (0,1)),
            CHECK (p_intl IS NULL OR (p_intl > 0 AND p_intl < 1))
        )
         STRICT
    """)
    op.execute("""
        CREATE INDEX ix_assessments_subject ON assessments (subject_type, subject_id, computed_at)
    """)
    op.execute("""
        CREATE TABLE companies (
            id INTEGER NOT NULL,
            name TEXT NOT NULL,
            slug TEXT NOT NULL,
            website TEXT,
            domain TEXT,
            careers_url TEXT,
            hq_country TEXT,
            discovered_via TEXT,
            first_seen_at TEXT NOT NULL,
            notes TEXT,
            suppressed_at TEXT,
            suppression_reason TEXT,
            CONSTRAINT pk_companies PRIMARY KEY (id),
            CONSTRAINT uq_companies_slug UNIQUE (slug)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE fetch_runs (
            id INTEGER NOT NULL,
            source TEXT,
            started_at TEXT,
            finished_at TEXT,
            status TEXT,
            stats_json TEXT,
            error TEXT,
            CONSTRAINT pk_fetch_runs PRIMARY KEY (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE login_tokens (
            token_hash TEXT NOT NULL,
            email TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            used_at TEXT,
            CONSTRAINT pk_login_tokens PRIMARY KEY (token_hash)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE signals (
            id INTEGER NOT NULL,
            subject_type TEXT NOT NULL,
            subject_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            polarity INTEGER NOT NULL,
            weight REAL NOT NULL,
            scope_json TEXT,
            snippet TEXT,
            source_url TEXT,
            extractor TEXT NOT NULL,
            extractor_version TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            CONSTRAINT pk_signals PRIMARY KEY (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE INDEX ix_signals_subject ON signals (subject_type, subject_id)
    """)
    op.execute("""
        CREATE TABLE users (
            id INTEGER NOT NULL,
            email TEXT COLLATE "NOCASE" NOT NULL,
            email_verified_at TEXT,
            is_admin INTEGER DEFAULT '0' NOT NULL,
            status TEXT DEFAULT 'active' NOT NULL,
            created_at TEXT NOT NULL,
            last_login_at TEXT,
            CONSTRAINT pk_users PRIMARY KEY (id),
            CHECK (is_admin IN (0,1)),
            CHECK (status IN ('active','disabled')),
            CONSTRAINT uq_users_email UNIQUE (email)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE audit_log (
            id INTEGER NOT NULL,
            user_id INTEGER,
            action TEXT NOT NULL,
            at TEXT NOT NULL,
            meta_json TEXT,
            CONSTRAINT pk_audit_log PRIMARY KEY (id),
            CONSTRAINT fk_audit_log_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE company_ats (
            id INTEGER NOT NULL,
            company_id INTEGER NOT NULL,
            ats TEXT NOT NULL,
            board_token TEXT NOT NULL,
            board_url TEXT,
            status TEXT NOT NULL,
            last_ok_at TEXT,
            CONSTRAINT pk_company_ats PRIMARY KEY (id),
            CONSTRAINT uq_company_ats_ats UNIQUE (ats, board_token),
            CONSTRAINT fk_company_ats_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE company_scope (
            company_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            explicit INTEGER NOT NULL,
            p_intl REAL,
            utc_offset_min REAL,
            utc_offset_max REAL,
            hiring_mode TEXT,
            requires_work_auth INTEGER,
            CONSTRAINT pk_company_scope PRIMARY KEY (company_id),
            CHECK (explicit IN (0,1)),
            CONSTRAINT fk_company_scope_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE company_scope_country (
            company_id INTEGER NOT NULL,
            country TEXT NOT NULL,
            CONSTRAINT pk_company_scope_country PRIMARY KEY (company_id, country),
            CONSTRAINT fk_company_scope_country_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE company_scope_excluded (
            company_id INTEGER NOT NULL,
            country TEXT NOT NULL,
            CONSTRAINT pk_company_scope_excluded PRIMARY KEY (company_id, country),
            CONSTRAINT fk_company_scope_excluded_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE jobs (
            id INTEGER NOT NULL,
            company_id INTEGER NOT NULL,
            source TEXT NOT NULL,
            external_id TEXT NOT NULL,
            url TEXT NOT NULL,
            apply_url TEXT,
            title TEXT NOT NULL,
            department TEXT,
            location_raw TEXT,
            workplace_type TEXT,
            description_text TEXT,
            description_html_safe TEXT,
            salary_min REAL,
            salary_max REAL,
            salary_currency TEXT,
            salary_period TEXT,
            employment_type TEXT,
            role_family TEXT,
            seniority TEXT,
            tags_json TEXT,
            posted_at TEXT,
            first_seen_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            closed_at TEXT,
            suppressed_at TEXT,
            content_hash TEXT NOT NULL,
            CONSTRAINT pk_jobs PRIMARY KEY (id),
            CONSTRAINT uq_jobs_source UNIQUE (source, external_id),
            CONSTRAINT fk_jobs_company_id_companies FOREIGN KEY(company_id) REFERENCES companies (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE INDEX ix_jobs_company_id ON jobs (company_id)
    """)
    op.execute("""
        CREATE INDEX ix_jobs_liveness ON jobs (closed_at, last_seen_at)
    """)
    op.execute("""
        CREATE TABLE oauth_identities (
            provider TEXT NOT NULL,
            subject TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            CONSTRAINT pk_oauth_identities PRIMARY KEY (provider, subject),
            CONSTRAINT fk_oauth_identities_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE profiles (
            user_id INTEGER NOT NULL,
            resident_country TEXT,
            timezone TEXT,
            max_tz_difference_hours REAL DEFAULT '4' NOT NULL,
            work_authorizations_json TEXT DEFAULT '[]' NOT NULL,
            accepted_hiring_modes_json TEXT DEFAULT '["employee","contractor","eor"]' NOT NULL,
            role_families_json TEXT,
            seniority_json TEXT,
            keywords_json TEXT,
            min_salary REAL,
            salary_currency TEXT,
            default_min_label TEXT DEFAULT 'likely' NOT NULL,
            digest_frequency TEXT DEFAULT 'off' NOT NULL,
            share_outcomes INTEGER DEFAULT '0' NOT NULL,
            updated_at TEXT NOT NULL,
            CONSTRAINT pk_profiles PRIMARY KEY (user_id),
            CHECK (share_outcomes IN (0,1)),
            CHECK (max_tz_difference_hours >= 0 AND max_tz_difference_hours <= 24),
            CHECK (digest_frequency IN ('off','weekly','daily')),
            CONSTRAINT fk_profiles_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE saved_searches (
            id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            query_string TEXT NOT NULL,
            created_at TEXT NOT NULL,
            CONSTRAINT pk_saved_searches PRIMARY KEY (id),
            CONSTRAINT fk_saved_searches_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE sessions (
            id_hash TEXT NOT NULL,
            user_id INTEGER NOT NULL,
            csrf_token TEXT NOT NULL,
            created_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            user_agent TEXT,
            CONSTRAINT pk_sessions PRIMARY KEY (id_hash),
            CONSTRAINT fk_sessions_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
        )
         STRICT
    """)
    op.execute("""
        CREATE INDEX ix_sessions_expires_at ON sessions (expires_at)
    """)
    op.execute("""
        CREATE INDEX ix_sessions_user_id ON sessions (user_id)
    """)
    op.execute("""
        CREATE TABLE applications (
            id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            job_id INTEGER NOT NULL,
            applied_at TEXT,
            outcome TEXT,
            outcome_at TEXT,
            notes TEXT,
            CONSTRAINT pk_applications PRIMARY KEY (id),
            CHECK (outcome IS NULL OR outcome IN ('no_response','rejected_location','rejected_other','interview','offer')),
            CONSTRAINT fk_applications_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
            CONSTRAINT fk_applications_job_id_jobs FOREIGN KEY(job_id) REFERENCES jobs (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE gold_jobs (
            job_id INTEGER NOT NULL,
            true_scope_json TEXT NOT NULL,
            labeled_by INTEGER,
            labeled_at TEXT,
            CONSTRAINT pk_gold_jobs PRIMARY KEY (job_id),
            CONSTRAINT fk_gold_jobs_job_id_jobs FOREIGN KEY(job_id) REFERENCES jobs (id),
            CONSTRAINT fk_gold_jobs_labeled_by_users FOREIGN KEY(labeled_by) REFERENCES users (id) ON DELETE SET NULL
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE job_raw (
            job_id INTEGER NOT NULL,
            fetched_at TEXT NOT NULL,
            payload_zstd BLOB NOT NULL,
            CONSTRAINT fk_job_raw_job_id_jobs FOREIGN KEY(job_id) REFERENCES jobs (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE job_scope (
            job_id INTEGER NOT NULL,
            kind TEXT NOT NULL,
            explicit INTEGER NOT NULL,
            p_intl REAL,
            utc_offset_min REAL,
            utc_offset_max REAL,
            hiring_mode TEXT,
            requires_work_auth INTEGER,
            CONSTRAINT pk_job_scope PRIMARY KEY (job_id),
            CHECK (explicit IN (0,1)),
            CONSTRAINT fk_job_scope_job_id_jobs FOREIGN KEY(job_id) REFERENCES jobs (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE job_scope_country (
            job_id INTEGER NOT NULL,
            country TEXT NOT NULL,
            CONSTRAINT pk_job_scope_country PRIMARY KEY (job_id, country),
            CONSTRAINT fk_job_scope_country_job_id_jobs FOREIGN KEY(job_id) REFERENCES jobs (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE INDEX ix_job_scope_country_country ON job_scope_country (country)
    """)
    op.execute("""
        CREATE TABLE job_scope_excluded (
            job_id INTEGER NOT NULL,
            country TEXT NOT NULL,
            CONSTRAINT pk_job_scope_excluded PRIMARY KEY (job_id, country),
            CONSTRAINT fk_job_scope_excluded_job_id_jobs FOREIGN KEY(job_id) REFERENCES jobs (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE TABLE user_job_state (
            user_id INTEGER NOT NULL,
            job_id INTEGER NOT NULL,
            status TEXT NOT NULL,
            note TEXT,
            updated_at TEXT NOT NULL,
            CONSTRAINT pk_user_job_state PRIMARY KEY (user_id, job_id),
            CHECK (status IN ('saved','applied','hidden')),
            CONSTRAINT fk_user_job_state_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
            CONSTRAINT fk_user_job_state_job_id_jobs FOREIGN KEY(job_id) REFERENCES jobs (id)
        )
         STRICT
    """)
    op.execute("""
        CREATE VIRTUAL TABLE jobs_fts USING fts5(
         title, company_name, description_text, tags,
         content='', tokenize='porter unicode61'
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE jobs_fts")
    op.execute("DROP TABLE user_job_state")
    op.execute("DROP TABLE job_scope_excluded")
    op.execute("DROP TABLE job_scope_country")
    op.execute("DROP TABLE job_scope")
    op.execute("DROP TABLE job_raw")
    op.execute("DROP TABLE gold_jobs")
    op.execute("DROP TABLE applications")
    op.execute("DROP TABLE sessions")
    op.execute("DROP TABLE saved_searches")
    op.execute("DROP TABLE profiles")
    op.execute("DROP TABLE oauth_identities")
    op.execute("DROP TABLE jobs")
    op.execute("DROP TABLE company_scope_excluded")
    op.execute("DROP TABLE company_scope_country")
    op.execute("DROP TABLE company_scope")
    op.execute("DROP TABLE company_ats")
    op.execute("DROP TABLE audit_log")
    op.execute("DROP TABLE users")
    op.execute("DROP TABLE signals")
    op.execute("DROP TABLE login_tokens")
    op.execute("DROP TABLE fetch_runs")
    op.execute("DROP TABLE companies")
    op.execute("DROP TABLE assessments")
