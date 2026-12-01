from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from starlette.datastructures import QueryParams
from starlette.responses import RedirectResponse

from remotefit.auth.models import User
from remotefit.auth.security import client_ip
from remotefit.services.catalog import SearchParams, parse_search
from remotefit.web.deps import get_audience, require_user

CurrentUser = Annotated[User, Depends(require_user)]
router = APIRouter()


def fragment(request: Request) -> bool:
    return (
        request.headers.get("HX-Request") == "true"
        and request.headers.get("HX-History-Restore-Request") != "true"
    )


def identity(request: Request) -> int | None:
    return request.app.state.workspace.owner().id


def query_from(request: Request) -> SearchParams:
    return parse_search(request.query_params)


def problem(request: Request, message: str, status: int):
    return request.app.state.renderer.response(
        request,
        "BrowseError" if fragment(request) else "ErrorPage",
        message=message,
        status_code=status,
    )


@router.get("/")
def browse(request: Request):
    if not request.app.state.limiter.allow("search-ip", client_ip(request), 300, 60):
        return problem(request, "Please pause briefly before searching again.", 429)
    user_id = identity(request)
    try:
        if not (set(request.query_params) - {"country"}):
            query = request.app.state.catalog.initial(
                user_id, request.query_params.get("country", "")
            )
        else:
            query = query_from(request)
        if (
            fragment(request)
            and request.headers.get("HX-Target") == "detail-panel"
            and query.selected
        ):
            detail = request.app.state.catalog.detail(
                query.selected, query, user_id=user_id, audience=get_audience(request)
            )
            return request.app.state.renderer.response(
                request, "JobDetail", job=detail, query=query, standalone=False
            )
        result = request.app.state.catalog.browse(
            query, user_id=user_id, audience=get_audience(request)
        )
    except PermissionError as exc:
        return problem(request, str(exc), 401)
    except (ValidationError, ValueError) as exc:
        message = "Check your filters, currency and page link. " + (
            str(exc) if not isinstance(exc, ValidationError) else "Use valid filter values."
        )
        return problem(request, message, 422)
    return request.app.state.renderer.response(
        request, "WorkspaceFragment" if fragment(request) else "BrowsePage", browse=result
    )


@router.get("/jobs/{job_id}")
def detail(request: Request, job_id: int):
    try:
        query = query_from(request)
    except ValueError, ValidationError:
        return problem(request, "Check your search parameters.", 422)
    job = request.app.state.catalog.detail(
        job_id, query, user_id=identity(request), audience=get_audience(request)
    )
    if job is None:
        return problem(
            request, "This job is no longer available. Return to the current listings.", 404
        )
    return request.app.state.renderer.response(
        request,
        "JobDetail" if fragment(request) else "DetailPage",
        job=job,
        query=query,
        standalone=True,
        **(
            {"canonical_url": f"{request.app.state.settings.base_url.rstrip('/')}/jobs/{job_id}"}
            if not fragment(request)
            else {}
        ),
    )


@router.get("/catalog/status")
def catalog_status(request: Request, watch: bool = False):
    status = request.app.state.refresh.status()
    busy = status["state"] in {"running", "busy"}
    response = request.app.state.renderer.response(
        request, "RefreshStatus", refresh=status, watch=watch and busy
    )
    if watch and not busy:
        response.headers["HX-Trigger-After-Swap"] = "catalogRefetched"
    return response


@router.post("/catalog/refresh")
async def refetch_catalog(request: Request, user: CurrentUser):
    form = await request.form()
    try:
        query = parse_search(QueryParams(str(form.get("query_string", ""))))
    except ValueError:
        return problem(request, "Check your search parameters.", 422)
    request.app.state.refresh.request_refetch()
    if fragment(request):
        return catalog_status(request, watch=True)
    return RedirectResponse(query.url(), status_code=303)


@router.post("/jobs/{job_id}/match")
async def calculate_match(request: Request, job_id: int, user: CurrentUser):
    form = await request.form()
    try:
        query = parse_search(QueryParams(str(form.get("query_string", ""))))
    except ValidationError, ValueError:
        return problem(request, "Check your search parameters.", 422)
    row = request.app.state.catalog.index.detail(job_id, user_id=user.id)
    if row is None:
        return problem(request, "This job is no longer available.", 404)
    error = ""
    try:
        await request.app.state.matching.calculate(user.id, row)
    except ValueError as exc:
        error = str(exc)
    job = request.app.state.catalog.detail(
        job_id, query, user_id=user.id, audience=get_audience(request)
    )
    if job is None:
        return problem(request, "This job is no longer available.", 404)
    if not fragment(request) and not error:
        return RedirectResponse(job.detail_url, status_code=303)
    return request.app.state.renderer.response(
        request,
        "JobMatch" if fragment(request) else "DetailPage",
        job=job,
        query=query,
        status_code=422 if error else 200,
        **({"error": error} if fragment(request) else {"match_error": error}),
    )


@router.post("/jobs/{job_id}/state")
async def set_state(request: Request, job_id: int, user: CurrentUser):
    form = await request.form()
    try:
        query = parse_search(QueryParams(str(form.get("query_string", ""))))
        request.app.state.catalog.validate_page(query, user.id, get_audience(request))
        if "status" not in form:
            raise ValueError("Choose a job state")
        status = str(form["status"])
        note = str(form["note"]) if "note" in form else None
        updated = request.app.state.catalog.set_state(user.id, job_id, status, note)
        if not updated:
            raise HTTPException(404, "This job is no longer available")
    except ValidationError, ValueError:
        return problem(request, "Choose a valid state and keep notes under 4,000 characters.", 422)
    standalone = form.get("view") == "detail"
    if not fragment(request):
        return RedirectResponse(
            query.url(f"/jobs/{job_id}", selected=None) if standalone else query.url(),
            status_code=303,
        )
    if standalone:
        job = request.app.state.catalog.detail(
            job_id, query, user_id=user.id, audience=get_audience(request)
        )
        return request.app.state.renderer.response(
            request, "JobDetail", job=job, query=query, standalone=True
        )
    return request.app.state.renderer.response(
        request,
        "WorkspaceFragment",
        browse=request.app.state.catalog.browse(
            query, user_id=user.id, audience=get_audience(request)
        ),
    )


@router.get("/searches")
def saved_searches(request: Request, user: CurrentUser):
    return request.app.state.renderer.response(
        request, "SavedSearches", searches=request.app.state.catalog.searches(user.id)
    )


@router.post("/searches")
async def save_search(request: Request, user: CurrentUser):
    form = await request.form()
    try:
        query = parse_search(QueryParams(str(form.get("query_string", ""))))
        request.app.state.catalog.save_search(user.id, str(form.get("name", "")), query)
    except ValidationError, ValueError:
        return problem(
            request,
            "Use a name of 1–80 characters and valid filters. You can save up to 50 searches.",
            422,
        )
    return RedirectResponse("/searches", status_code=303)


@router.get("/searches/{search_id}")
def open_search(request: Request, search_id: int, user: CurrentUser):
    url = request.app.state.catalog.open_search(user.id, search_id)
    if url is None:
        raise HTTPException(404, "Saved search not found")
    return RedirectResponse(url, status_code=303)


@router.post("/searches/{search_id}/delete")
def delete_search(request: Request, search_id: int, user: CurrentUser):
    if not request.app.state.catalog.delete_search(user.id, search_id):
        raise HTTPException(404, "Saved search not found")
    return RedirectResponse("/searches", status_code=303)


@router.get("/shortcuts")
def shortcuts(request: Request):
    return request.app.state.renderer.response(request, "ShortcutPage")
