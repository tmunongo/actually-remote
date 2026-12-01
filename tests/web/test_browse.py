import hashlib
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from selectolax.lexbor import LexborHTMLParser
from sqlalchemy import delete, event, func, insert, select, update

from remotefit.auth.models import AuthSession
from remotefit.domain.search import SearchParams
from remotefit.ingest.sanitize import sanitize
from remotefit.settings import Settings
from remotefit.store.maintenance import reindex
from remotefit.store.migrate import migrate
from remotefit.store.models import applications, companies, jobs, metadata, user_job_state
from remotefit.web.app import create_app

BASE = "https://testserver"
ORIGIN = {"Origin": BASE}


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/browse.db")
    monkeypatch.setenv("BASE_URL", BASE)
    migrate()
    app = create_app(Settings())
    now = datetime.now(UTC)
    with app.state.engine.begin() as conn:
        conn.execute(
            insert(companies),
            [
                {
                    "id": 1,
                    "name": "Acme",
                    "slug": "acme",
                    "first_seen_at": now.isoformat(),
                    "suppressed_at": None,
                },
                {
                    "id": 2,
                    "name": "Suppressed Company",
                    "slug": "suppressed",
                    "first_seen_at": now.isoformat(),
                    "suppressed_at": now.isoformat(),
                },
            ],
        )
        fixtures = [
            (
                1,
                "Senior Python Engineer",
                "remote",
                "greenhouse",
                "engineering",
                "senior",
                "USD",
                120000,
                "year",
                1,
            ),
            (
                2,
                "Product Designer",
                "remote",
                "lever",
                "design",
                "unknown",
                "GBP",
                100000,
                "year",
                2,
            ),
            (3, "Data Engineer", "hybrid", "ashby", "data", "unknown", None, None, None, 3),
            (
                4,
                "Closed Python Job",
                "remote",
                "greenhouse",
                "engineering",
                "senior",
                None,
                None,
                None,
                1,
            ),
            (
                5,
                "Suppressed Python Job",
                "remote",
                "greenhouse",
                "engineering",
                "unknown",
                None,
                None,
                None,
                1,
            ),
            (
                6,
                "Suppressed Company Job",
                "remote",
                "lever",
                "engineering",
                "unknown",
                None,
                None,
                None,
                1,
            ),
            (
                7,
                "Sales Account Executive",
                "remote",
                "ashby",
                "sales",
                "unknown",
                "USD",
                110,
                "hour",
                3,
            ),
            (
                8,
                "Engineering Manager",
                "remote",
                "greenhouse",
                "engineering",
                "manager",
                "EUR",
                140000,
                "year",
                4,
            ),
            (
                9,
                "Documentation Writer",
                "unknown",
                "lever",
                "other",
                "unknown",
                None,
                None,
                None,
                5,
            ),
            (10, "Customer Support", "remote", "lever", "support", "unknown", None, None, None, 45),
        ]
        for (
            id,
            title,
            workplace,
            source,
            role,
            seniority,
            currency,
            salary,
            period,
            days,
        ) in fixtures:
            conn.execute(
                insert(jobs).values(
                    id=id,
                    company_id=2 if id == 6 else 1,
                    source=source,
                    external_id=str(id),
                    url=f"https://example.org/jobs/{id}",
                    apply_url=f"https://example.org/apply/{id}",
                    title=title,
                    workplace_type=workplace,
                    role_family=role,
                    seniority=seniority,
                    location_raw="Worldwide" if id == 2 else "Remote — employer restrictions apply",
                    salary_currency=currency,
                    salary_max=salary,
                    salary_period=period,
                    description_text="Working with Python and distributed teams.",
                    description_html_safe="<p>Working with Python and distributed teams.</p>",
                    first_seen_at=now.isoformat(),
                    last_seen_at=now.isoformat(),
                    posted_at=(now - timedelta(days=days)).isoformat(),
                    content_hash=str(id),
                    closed_at=now.isoformat() if id == 4 else None,
                    suppressed_at=now.isoformat() if id == 5 else None,
                )
            )
        conn.execute(
            insert(metadata.tables["job_scope"]).values(
                job_id=2, kind="worldwide", explicit=1, p_intl=0.97
            )
        )
    with TestClient(app, base_url=BASE) as client:
        yield app, client


def sign_in(app, client, email="alice@example.org"):
    return AuthSession(app.state.workspace.owner(), "", csrf(client))


def csrf(client, path="/profile"):
    node = LexborHTMLParser(client.get(path).text).css_first('input[name="csrf_token"]')
    assert node is not None
    return node.attributes.get("value") or ""


def ids(response):
    assert response.status_code == 200, response.text[:500]
    return [
        int(node.attributes["data-job-row"] or "0")
        for node in LexborHTMLParser(response.text).css("[data-job-row]")
    ]


def test_search_filter_combinations_scope_and_url_state(site):
    app, client = site
    assert set(ids(client.get("/?workplace=remote"))) == {1, 2, 7, 8, 10}
    assert set(ids(client.get("/?workplace=any"))) == {1, 2, 3, 7, 8, 9, 10}
    assert ids(
        client.get("/?q=Python&role=engineering&seniority=senior&source=greenhouse&days=7")
    ) == [1]
    assert ids(client.get("/?scope=worldwide")) == [2]
    assert ids(client.get("/?source=lever&salary=1&currency=GBP")) == [2]
    assert ids(client.get("/?min_salary=100000&currency=USD&sort=salary")) == [1]
    assert client.get("/?sort=salary").status_code == 422
    assert client.get("/?status=saved").status_code == 200
    response = client.get("/?workplace=hybrid&role=data&seniority=unknown&sort=newest&country=ZW")
    assert ids(response) == [3]
    tree = LexborHTMLParser(response.text)
    assert tree.css_first('option[value="hybrid"][selected]') is not None
    assert tree.css_first('input[name="role"][value="data"][checked]') is not None
    assert "UTC+2" in response.text and "Confirmed 97%" not in response.text


@pytest.mark.parametrize(
    "column,forward,reverse",
    [
        ("title", [3, 2, 1], [1, 2, 3]),
        ("company", [3, 1, 2], [2, 3, 1]),
        ("eligibility", [2, 1, 3], [1, 3, 2]),
        ("scope", [3, 1, 2], [2, 3, 1]),
        ("location", [1, 2, 3], [2, 1, 3]),
        ("workplace", [3, 2, 1], [2, 1, 3]),
        ("pay", [1, 2, 3], [2, 1, 3]),
        ("newest", [1, 2, 3], [3, 2, 1]),
        ("status", [2, 1, 3], [1, 2, 3]),
    ],
)
def test_column_links_toggle_filtered_results_across_pages(
    site, monkeypatch, column, forward, reverse
):
    app, client = site
    monkeypatch.setattr("remotefit.store.search.PAGE_SIZE", 1)
    owner = app.state.workspace.owner().id
    app.state.catalog.set_state(owner, 1, "saved", None)
    app.state.catalog.set_state(owner, 2, "applied", None)
    with app.state.engine.begin() as conn:
        conn.execute(
            companies.insert().values(id=3, name="Zenith", slug="zenith", first_seen_at="now")
        )
        conn.execute(update(jobs).where(jobs.c.id.in_([1, 2, 3])).values(source="example"))
        conn.execute(update(jobs).where(jobs.c.id == 3).values(location_raw=None))
        conn.execute(
            update(jobs)
            .where(jobs.c.id == 2)
            .values(
                company_id=3,
                salary_currency="USD",
                salary_period="annual",
                title="product designer",
            )
        )
    url = "/?source=example&workplace=any&sort=relevance&q=Python"
    if column != "scope":
        url += "&country=ZW"
    page = client.get(url)
    for expected in (forward, reverse):
        link = LexborHTMLParser(page.text).css_first(f"#sort-{column}")
        assert link is not None
        href = link.attributes["href"]
        assert href and "cursor=" not in href and "source=example" in href
        page = client.get(href)
        actual = ids(page)
        active = LexborHTMLParser(page.text).css_first(f'#sort-{column}[aria-current="true"]')
        assert active is not None
        while next_link := LexborHTMLParser(page.text).css_first('.pagination a[href*="cursor="]'):
            page = client.get(next_link.attributes["href"] or "")
            actual.extend(ids(page))
        assert actual == expected


def test_pay_column_groups_currency_and_period_before_amount(site):
    _, client = site
    # EUR/year, GBP/year, USD/hour, USD/year, then undisclosed pay.
    assert ids(client.get("/?sort=pay")) == [8, 2, 7, 1, 10]


def test_long_location_keeps_page_url_short_and_detects_an_edited_anchor(site, monkeypatch):
    app, client = site
    monkeypatch.setattr("remotefit.store.search.PAGE_SIZE", 1)
    location = "Amsterdam " + hashlib.shake_256(b"location").hexdigest(1600)
    with app.state.engine.begin() as conn:
        conn.execute(update(jobs).where(jobs.c.id == 2).values(location_raw=location))
    page = client.get("/?source=lever&sort=location")
    assert ids(page) == [2]
    link = LexborHTMLParser(page.text).css_first('.pagination a[href*="cursor="]')
    assert link is not None
    next_url = link.attributes["href"]
    assert next_url and len(next_url) < 1024
    assert ids(client.get(next_url)) == [10]
    with app.state.engine.begin() as conn:
        conn.execute(update(jobs).where(jobs.c.id == 2).values(location_raw="Zurich"))
    assert client.get(next_url).status_code == 422


def test_initial_browse_renders_profile_defaults_for_local_filter_restore(site):
    from remotefit.store.models import profiles

    app, client = site
    user = app.state.workspace.owner()
    with app.state.engine.begin() as conn:
        conn.execute(
            update(profiles)
            .where(profiles.c.user_id == user.id)
            .values(keywords_json='["Python"]', role_families_json='["engineering"]')
        )
    # The bare entry must reach the browser before redirecting to explicit defaults,
    # so its script can distinguish a fresh visit from a shared search URL.
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 200
    tree = LexborHTMLParser(response.text)
    assert tree.css_first('#search[value="Python"]') is not None
    workspace = tree.css_first("#workspace")
    assert workspace is not None
    assert "role=engineering" in (workspace.attributes["data-filter-query"] or "")
    assert "Search: Python" not in client.get("/?workplace=remote").text
    assert ids(client.get("/?country=ZW", follow_redirects=False)) == [1, 8]


def test_full_page_fragments_and_history_restore(site):
    _, client = site
    url = "/?workplace=remote&q=python&sort=relevance"
    full = client.get(url)
    fragment = client.get(url, headers={"HX-Request": "true"})
    restored = client.get(url, headers={"HX-Request": "true", "HX-History-Restore-Request": "true"})
    assert "<!doctype html>" in full.text and "<!doctype html>" in restored.text
    assert "<!doctype" not in fragment.text and 'id="workspace"' in fragment.text
    assert ids(full) == ids(fragment) == ids(restored)
    selected = client.get(
        url + "&selected=1", headers={"HX-Request": "true", "HX-Target": "detail-panel"}
    )
    assert selected.status_code == 200 and 'id="detail-panel"' in selected.text
    assert 'id="workspace"' not in selected.text and "Senior Python Engineer" in selected.text
    assert 'aria-current="true"' in client.get(url + "&selected=1").text
    standalone = LexborHTMLParser(
        client.get("/jobs/1?q=python&source=greenhouse&sort=relevance").text
    )
    search_input = standalone.css_first("#search")
    assert search_input is not None and search_input.attributes["value"] == "python"
    assert (
        standalone.css_first('#search-hidden input[name="source"][value="greenhouse"]') is not None
    )


@pytest.mark.parametrize("term", ['"', "title:python OR *", "'; DROP TABLE jobs;--", "🛰️"])
def test_search_input_cannot_become_fts_syntax_or_sql(site, term):
    app, client = site
    response = client.get("/", params={"q": term, "workplace": "any"})
    assert response.status_code == 200
    with app.state.engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(jobs)).scalar_one() == 10


def test_fts_tracks_job_change_company_rename_ownership_delete_and_rebuild(site):
    app, _ = site
    index = app.state.catalog.index

    def search(word):
        return {
            row["id"]
            for row in index.search(SearchParams(q=word, workplace="any"), user_id=None)["rows"]
        }

    assert 1 in search("Python")
    with app.state.engine.begin() as conn:
        conn.execute(
            update(jobs)
            .where(jobs.c.id == 1)
            .values(title="UniqueRustRole", description_text=None, tags_json=None)
        )
        conn.execute(update(companies).where(companies.c.id == 1).values(name="RenamedCompany"))
    assert 1 in search("UniqueRustRole") and 1 not in search("Python")
    assert search("RenamedCompany") and not search("Acme")
    with app.state.engine.begin() as conn:
        conn.execute(update(jobs).where(jobs.c.id == 1).values(company_id=2))
    assert 1 not in search("UniqueRustRole")
    with app.state.engine.begin() as conn:
        conn.execute(delete(jobs).where(jobs.c.id == 1))
    reindex(app.state.engine)
    reindex(app.state.engine)
    assert 1 not in search("UniqueRustRole")


@pytest.mark.parametrize("sort", ["newest", "relevance", "salary", "eligibility"])
def test_keyset_pages_are_complete_without_duplicates_and_bound_to_query(site, sort):
    app, client = site
    now = datetime.now(UTC).isoformat()
    with app.state.engine.begin() as conn:
        for n in range(11, 91):
            conn.execute(
                insert(jobs).values(
                    id=n,
                    company_id=1,
                    source="greenhouse",
                    external_id=str(n),
                    title=f"Python developer {n}",
                    workplace_type="remote",
                    first_seen_at=now,
                    last_seen_at=now,
                    content_hash=str(n),
                    url="https://example.org",
                    description_text="Python developer team",
                    salary_max=100000,
                    salary_currency="USD",
                    salary_period="year",
                )
            )
    query = SearchParams(q="developer", sort=sort, currency="USD" if sort == "salary" else "")
    cache = app.state.catalog.index
    raw = cache.search(query, user_id=None)
    assert raw["more"] and all("order_date" in row for row in raw["rows"])
    # Browse must also be able to build a cursor from a warm cached page.
    with patch.object(cache.index, "search", side_effect=AssertionError("Expected a cache hit")):
        result = app.state.catalog.browse(query, user_id=None)
    seen = [job.id for job in result.rows]
    first_next = result.next_url
    from starlette.datastructures import QueryParams

    from remotefit.services.catalog import parse_search

    next_query = parse_search(QueryParams(urlsplit(first_next).query))
    old_cursor = app.state.catalog.signer.loads(next_query.cursor)
    del old_cursor["date"]
    legacy_query = next_query.model_copy(
        update={"cursor": app.state.catalog.signer.dumps(old_cursor)}
    )
    if sort == "eligibility":
        # The old eligibility ordering cannot be resumed without its date tie-break.
        with patch.object(cache, "search", side_effect=AssertionError("Validate before searching")):
            with pytest.raises(ValueError, match="page link"):
                app.state.catalog.browse(legacy_query, user_id=None)
    else:
        # Other sorts still use the original value/id cursor and remain compatible.
        assert app.state.catalog.browse(legacy_query, user_id=None).rows
    while result.next_url:
        result = app.state.catalog.browse(
            parse_search(QueryParams(urlsplit(result.next_url).query)), user_id=None
        )
        seen.extend(job.id for job in result.rows)
    assert len(seen) == len(set(seen)) == 80
    assert client.get(first_next.replace("q=developer", "q=changed")).status_code == 422
    assert client.get("/?cursor=forged").status_code == 422


def test_state_requires_auth_csrf_and_live_unsuppressed_job(site):
    app, client = site
    assert client.post("/jobs/1/state", data={}, headers=ORIGIN).status_code == 403
    sign_in(app, client)
    assert client.post("/jobs/1/state", data={"status": "saved"}, headers=ORIGIN).status_code == 403
    for id in (4, 5, 6, 1000):
        assert client.get(f"/jobs/{id}").status_code == 404
        response = client.post(
            f"/jobs/{id}/state",
            data={"status": "saved", "csrf_token": csrf(client)},
            headers=ORIGIN,
        )
        assert response.status_code == 404
    assert client.get("/?selected=4").status_code == 200
    assert "Job no longer available" in client.get("/?selected=4").text


def test_escaped_descriptions_policy_and_single_safe_component(site):
    app, client = site
    safe, plain = sanitize(
        "<p>Allowed content</p><script>evil()</script><img src=x onerror=evil()>"
    )
    with app.state.engine.begin() as conn:
        conn.execute(
            update(jobs)
            .where(jobs.c.id == 1)
            .values(description_html_safe=safe, description_text=plain)
        )
    response = client.get("/jobs/1")
    assert "Excerpt" in response.text and "evil()" not in response.text
    app.state.catalog.policies["greenhouse"]["display_policy"] = "full"
    assert "<p>Allowed content</p>" in client.get("/jobs/1").text
    app.state.catalog.policies["greenhouse"]["display_policy"] = "link_only"
    assert "Allowed content" not in client.get("/jobs/1").text
    from pathlib import Path

    templates = Path("src/remotefit/web/components")
    assert sum(path.read_text().count("| safe") for path in templates.glob("*.jinja")) == 1


def test_query_count_is_bounded_independent_of_row_count(site):
    app, client = site
    sign_in(app, client)
    statements = []

    def count(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(app.state.engine, "before_cursor_execute", count)
    try:
        assert client.get("/?workplace=remote").status_code == 200
        many = len(statements)
        statements.clear()
        assert client.get("/?q=Senior&workplace=remote").status_code == 200
        few = len(statements)
    finally:
        event.remove(app.state.engine, "before_cursor_execute", count)
    assert many == few and many <= 12


def test_no_inline_content_and_keyboard_file_size(site):
    _, client = site
    response = client.get("/?selected=1")
    tree = LexborHTMLParser(response.text)
    assert not tree.css("style,[style],[onclick],[onload]")
    assert all(script.attributes.get("src") for script in tree.css("script"))
    from pathlib import Path

    assert len(Path("src/remotefit/web/static/js/keys.js").read_text().splitlines()) < 100


def test_relevance_weights_prefer_title_to_description(site):
    app, _ = site
    with app.state.engine.begin() as conn:
        conn.execute(
            update(jobs)
            .where(jobs.c.id == 1)
            .values(title="Distinctivekeyword Engineer", description_text="Generic work.")
        )
        conn.execute(
            update(jobs)
            .where(jobs.c.id == 2)
            .values(title="Generic Work", description_text="Distinctivekeyword work.")
        )
    result = app.state.catalog.browse(
        SearchParams(q="Distinctivekeyword", sort="relevance"), user_id=None
    )
    assert [row.id for row in result.rows] == [1, 2]


def test_bad_return_cursor_cannot_mutate_state(site):
    app, client = site
    auth = sign_in(app, client)
    response = client.post(
        "/jobs/1/state",
        data={
            "csrf_token": csrf(client),
            "status": "saved",
            "query_string": "workplace=remote&cursor=forged",
        },
        headers=ORIGIN,
    )
    assert response.status_code == 422
    with app.state.engine.connect() as conn:
        assert (
            conn.execute(
                select(func.count())
                .select_from(user_job_state)
                .where(user_job_state.c.user_id == auth.user.id)
            ).scalar_one()
            == 0
        )


def assess_browse_fixture(app):
    from remotefit.domain.eligibility import Assessment, EligibilityScope, Signal
    from remotefit.store.assessments import save

    for job_id, scope, quote in [
        (1, EligibilityScope(kind="countries", countries=frozenset({"US"})), "US only"),
        (2, EligibilityScope(kind="worldwide"), 'Worldwide <img src=x onerror="alert(1)">'),
    ]:
        save(
            app.state.engine,
            job_id,
            Assessment(
                explicit=True,
                scope=scope,
                signals=[
                    Signal(
                        kind="geography",
                        polarity=1,
                        weight=3,
                        snippet=quote,
                        source_url="javascript:alert(1)",
                        extractor="fixture",
                    )
                ],
            ),
        )


def test_personal_verdicts_filters_evidence_and_anonymous_scope(site):
    app, client = site
    assess_browse_fixture(app)
    plain = client.get("/jobs/1")
    assert "Country limits" in plain.text and "Restricted 3%" not in plain.text
    zw = client.get("/jobs/1?country=ZW")
    assert "Restricted 3%" in zw.text
    us = client.get("/jobs/1?country=US")
    assert "Confirmed 97%" in us.text
    filtered = client.get("/?country=ZW&label=confirmed&sort=eligibility")
    rows = LexborHTMLParser(filtered.text).css("[data-job-row]")
    assert [r.attributes["data-job-row"] for r in rows] == ["2"]
    all_rows = LexborHTMLParser(client.get("/?country=ZW&sort=eligibility").text).css(
        "[data-job-row]"
    )
    assert all_rows[0].attributes["data-job-row"] == "2"
    assert all_rows[-1].attributes["data-job-row"] == "1"
    detail = client.get("/jobs/2?country=ZW")
    dom = LexborHTMLParser(detail.text)
    assert dom.css_first("#evidence") is not None
    assert not dom.css("#evidence img")
    assert not dom.css("#evidence a[href^='javascript:']")
    assert "No evidence found" in client.get("/jobs/10?country=ZW").text
    fragment = client.get(
        "/?country=ZW&sort=eligibility&selected=1",
        headers={"HX-Request": "true", "HX-Target": "detail-panel"},
    )
    assert "Restricted 3%" in fragment.text and "<!doctype" not in fragment.text.lower()


def test_saved_profile_authorizations_override_country_query(site):
    from remotefit.store.models import profiles

    app, client = site
    assess_browse_fixture(app)
    user = sign_in(app, client).user
    with app.state.engine.begin() as conn:
        conn.execute(
            update(profiles)
            .where(profiles.c.user_id == user.id)
            .values(
                resident_country="ZW", timezone="Africa/Harare", work_authorizations_json='["US"]'
            )
        )
    result = client.get("/jobs/1?country=IN")
    assert "Confirmed 97%" in result.text
    assert app.state.catalog.initial(user.id).label == []
    with app.state.engine.begin() as conn:
        conn.execute(
            update(profiles).where(profiles.c.user_id == user.id).values(default_min_label="likely")
        )
    assert app.state.catalog.initial(user.id).label == ["confirmed", "likely"]


def test_personalized_pagination_cannot_reuse_another_audience_cursor(site):
    from starlette.datastructures import QueryParams

    from remotefit.services.catalog import parse_search
    from remotefit.services.evaluation import reference_audiences

    app, _ = site
    # Broad synthetic sample to exercise an eligibility rank tie over a page boundary.
    with app.state.engine.begin() as conn:
        conn.execute(
            jobs.insert(),
            [
                dict(
                    id=n,
                    company_id=1,
                    source="lever",
                    external_id=str(n),
                    url="https://example.org",
                    title="Engineer",
                    workplace_type="remote",
                    first_seen_at="now",
                    last_seen_at="now",
                    content_hash=str(n),
                )
                for n in range(20, 60)
            ],
        )
    audience = reference_audiences()[0]
    query = SearchParams(sort="eligibility", country="ZW")
    page = app.state.catalog.browse(query, user_id=None, audience=audience)
    ids = {job.id for job in page.rows}
    next_query = parse_search(QueryParams(urlsplit(page.next_url).query))
    second = app.state.catalog.browse(next_query, user_id=None, audience=audience)
    assert ids.isdisjoint({job.id for job in second.rows})
    with pytest.raises(ValueError, match="page link"):
        app.state.catalog.browse(next_query, user_id=None, audience=reference_audiences()[-1])


def test_eligibility_ties_use_posting_recency_across_pages(site):
    from starlette.datastructures import QueryParams

    from remotefit.domain.audience import Audience
    from remotefit.services.catalog import parse_search

    app, _ = site
    with app.state.engine.begin() as conn:
        conn.execute(
            jobs.insert(),
            [
                dict(
                    id=100 + n,
                    company_id=1,
                    source="lever",
                    external_id=f"recency-{n}",
                    url="https://example.org",
                    title="RecencyExample Engineer",
                    workplace_type="remote",
                    posted_at=f"2026-11-{30 - n // 2:02d}T00:00:00+00:00",
                    first_seen_at="2026-11-01T00:00:00+00:00",
                    last_seen_at="2026-11-23T00:00:00+00:00",
                    content_hash=str(n),
                )
                for n in range(1, 41)
            ],
        )
    audience = Audience(resident_country="ZW", utc_offset=2)
    query = SearchParams(q="RecencyExample", sort="eligibility")
    page = app.state.catalog.browse(query, user_id=None, audience=audience)
    ids = [job.id for job in page.rows]
    while page.next_url:
        query = parse_search(QueryParams(urlsplit(page.next_url).query))
        page = app.state.catalog.browse(query, user_id=None, audience=audience)
        ids.extend(job.id for job in page.rows)
    expected = [100 + n for n in sorted(range(1, 41), key=lambda n: (n // 2, -n))]
    assert ids == expected


def test_catalog_refresh_status_shows_partial_fetches_and_updates(site):
    from remotefit.ops.writer import writer_lock
    from remotefit.store.models import fetch_runs

    app, client = site
    assert "No jobs have been fetched yet" in client.get("/catalog/status").text
    with app.state.engine.begin() as conn:
        conn.execute(
            fetch_runs.insert().values(
                source="all",
                status="failed",
                started_at="2026-11-23T06:00:00+00:00",
                finished_at="2026-11-23T06:01:00+00:00",
                stats_json='{"boards": 56, "errors": [{"board_id": 2}]}',
            )
        )
    page = client.get("/?workplace=remote").text
    assert "56 boards checked" in page
    assert "1 unavailable; saved listings retained" in page
    assert 'hx-get="/catalog/status"' in page
    with app.state.engine.begin() as conn:
        conn.execute(fetch_runs.insert().values(source="all", status="running"))
    with writer_lock(app.state.engine):
        status = client.get("/catalog/status")
    assert status.status_code == 200
    assert "Checking employer boards" in status.text
    assert 'hx-trigger="every 15s"' in status.text
    assert "interrupted" in client.get("/catalog/status").text


def test_manual_refetch_works_with_timer_off_and_coalesces_requests(site, monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock

    app, client = site
    release = asyncio.Event()

    async def fetch(*, force):
        assert force
        await release.wait()
        return 0

    probe = AsyncMock(side_effect=fetch)
    monkeypatch.setattr(app.state.refresh, "fetch", probe)
    form = LexborHTMLParser(client.get("/?q=Python&sort=-title").text).css_first(
        'form[action="/catalog/refresh"]'
    )
    assert form is not None and "Refetch jobs" in form.text()
    data = {node.attributes["name"]: node.attributes["value"] for node in form.css("input")}
    assert client.post("/catalog/refresh", data=data).status_code == 403
    probe.assert_not_called()
    headers = ORIGIN | {"HX-Request": "true"}
    result = client.post("/catalog/refresh", data=data, headers=headers)
    assert result.status_code == 200 and "Checking employer boards" in result.text
    assert "Automatic refresh is off" in result.text and "disabled" in result.text
    assert "/catalog/status?watch=true" in result.text
    fallback = client.post("/catalog/refresh", data=data, headers=ORIGIN, follow_redirects=False)
    assert fallback.status_code == 303 and "sort=-title" in fallback.headers["location"]
    assert "q=Python" in fallback.headers["location"]
    assert client.portal is not None
    client.portal.call(release.set)
    probe.assert_awaited_once_with(force=True)
    done = client.get("/catalog/status?watch=true")
    assert done.headers["HX-Trigger-After-Swap"] == "catalogRefetched"
    assert "disabled" not in done.text


def test_p5_policies_indexing_and_canonical_url(site):
    app, client = site
    for path in ["/estimates"]:
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["content-security-policy"].startswith("default-src 'self'")
    response = client.get("/jobs/1")
    assert response.headers["X-Robots-Tag"] == "noindex"
    canonical = LexborHTMLParser(response.text).css_first('link[rel="canonical"]')
    assert canonical is not None and canonical.attributes["href"] == BASE + "/jobs/1"
    assert client.get("/jobs/1?country=ZW").headers["X-Robots-Tag"] == "noindex"
    client.cookies.set("country", "ZW")
    assert client.get("/jobs/1").headers["X-Robots-Tag"] == "noindex"
    client.cookies.clear()
    sign_in(app, client)
    assert client.get("/jobs/1").headers["X-Robots-Tag"] == "noindex"
    app.state.settings.public_job_indexing = False
    client.cookies.clear()
    assert client.get("/jobs/1").headers["X-Robots-Tag"] == "noindex"
    assert "Allow: /jobs/" not in client.get("/robots.txt").text


def test_p5_import_requires_account_csrf_and_does_not_fetch_unrecognized_hosts(site, monkeypatch):
    app, client = site
    assert client.get("/import").status_code == 200
    auth = sign_in(app, client)

    def forbidden(*args, **kwargs):
        pytest.fail("An invalid import URL must not initiate a request")

    monkeypatch.setattr("remotefit.services.importing.safe_fetch", forbidden)
    assert (
        client.post("/import", data={"url": "http://localhost/"}, headers=ORIGIN).status_code == 403
    )
    response = client.post(
        "/import",
        data={"url": "http://localhost/"},
        headers=ORIGIN | {"X-CSRF-Token": auth.csrf_token},
    )
    assert response.status_code == 422
    assert "http://localhost/" not in response.text


def test_public_cache_observes_closures_scope_changes_and_company_takedowns(site):
    from remotefit.domain.eligibility import Assessment, EligibilityScope
    from remotefit.store.assessments import save

    app, client = site
    url = "/?country=ZW&sort=eligibility&label=confirmed"
    save(app.state.engine, 1, Assessment(explicit=True, scope=EligibilityScope(kind="worldwide")))
    assert 'data-job-row="1"' in client.get(url).text
    assert 'data-job-row="1"' in client.get(url).text
    save(
        app.state.engine,
        1,
        Assessment(
            explicit=True, scope=EligibilityScope(kind="countries", countries=frozenset({"US"}))
        ),
    )
    assert 'data-job-row="1"' not in client.get(url).text
    save(app.state.engine, 1, Assessment(explicit=True, scope=EligibilityScope(kind="worldwide")))
    assert 'data-job-row="1"' in client.get(url).text
    with app.state.engine.begin() as conn:
        conn.execute(update(jobs).where(jobs.c.id == 1).values(closed_at="now"))
    assert 'data-job-row="1"' not in client.get(url).text
    with app.state.engine.begin() as conn:
        conn.execute(update(companies).where(companies.c.id == 1).values(suppressed_at="now"))
    assert (
        LexborHTMLParser(client.get("/?country=ZW&sort=eligibility").text).css("[data-job-row]")
        == []
    )


def test_link_only_source_policy_also_withholds_evidence_quotes(site):
    app, client = site
    assess_browse_fixture(app)
    app.state.catalog.policies["greenhouse"]["display_policy"] = "link_only"
    response = client.get("/jobs/1?country=ZW")
    evidence = LexborHTMLParser(response.text).css_first("#evidence")
    assert evidence is not None
    assert "link-only policy" in evidence.text()
    assert "US only" not in evidence.text()
    assert "Restricted 3%" in evidence.text()


def test_hacker_news_filter_and_original_comment_link(site):
    app, client = site
    url = "https://news.ycombinator.com/item?id=123"
    with app.state.engine.begin() as conn:
        conn.execute(
            update(jobs)
            .where(jobs.c.id == 1)
            .values(source="hn", url=url, apply_url=url, description_text="Full employer comment")
        )
    browse = LexborHTMLParser(client.get("/?source=hn").text)
    option = browse.css_first('#source-filter option[value="hn"][selected]')
    assert option is not None and "Hacker News" in option.text()
    detail = LexborHTMLParser(client.get("/jobs/1").text)
    apply = detail.css_first(".apply-link")
    assert apply is not None and apply.attributes["href"] == url
    assert "application instructions on Hacker News" in apply.text()
    description = detail.css_first(".job-description")
    assert description is not None and "Discovered on Hacker News" in description.text()
    assert "Full employer comment" not in detail.text()


def test_local_progress_notes_searches_and_applied_idempotence(site):
    app, client = site
    token = csrf(client)
    payload = {
        "csrf_token": token,
        "status": "applied",
        "note": "<script>private</script>",
        "user_id": "999",
    }
    for _ in range(2):
        assert client.post("/jobs/1/state", data=payload, headers=ORIGIN).status_code == 200
    with app.state.engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(applications)).scalar_one() == 1
    assert "&lt;script&gt;private&lt;/script&gt;" in client.get("/jobs/1").text
    assert ids(client.get("/?status=applied")) == [1]
    response = client.post(
        "/searches",
        data={"csrf_token": token, "name": "My search", "query_string": "q=Python&selected=1"},
        headers=ORIGIN,
    )
    assert response.status_code == 200
    saved = app.state.catalog.searches(app.state.workspace.owner().id)[0]
    assert client.get(f"/searches/{saved['id']}", follow_redirects=False).status_code == 303
    assert (
        client.post(f"/searches/{saved['id']}/delete", data={}, headers=ORIGIN).status_code == 403
    )
    assert (
        client.post(
            f"/searches/{saved['id']}/delete", data={"csrf_token": token}, headers=ORIGIN
        ).status_code
        == 200
    )
