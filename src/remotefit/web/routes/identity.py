from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from starlette.datastructures import QueryParams
from starlette.responses import JSONResponse, RedirectResponse

from remotefit.auth.models import User
from remotefit.services.catalog import parse_search
from remotefit.services.profiles import (
    COUNTRIES,
    DEFAULT_ZONES,
    TIMEZONES,
    ProfileInput,
    form_values,
    summary,
)
from remotefit.web.deps import require_user

CurrentUser = Annotated[User, Depends(require_user)]

router = APIRouter()


@router.get("/profile")
def profile(request: Request, user: CurrentUser):
    values = request.app.state.profiles.get(user.id)
    return request.app.state.renderer.response(
        request,
        "Profile",
        profile=values,
        summary=summary(values),
        timezones=TIMEZONES,
        errors=[],
        saved=request.query_params.get("saved") == "1",
    )


def errors_for(error: ValidationError) -> list[str]:
    return [f"{e['loc'][0] if e['loc'] else 'Profile'}: {e['msg']}" for e in error.errors()]


@router.post("/profile")
async def save_profile(request: Request, user: CurrentUser):
    values = form_values(await request.form())
    try:
        valid = ProfileInput.model_validate(values)
    except ValidationError as exc:
        display = values | {
            name: ", ".join(values[name]) for name in ("role_families", "seniority", "keywords")
        }
        return request.app.state.renderer.response(
            request,
            "Profile",
            profile=display,
            summary=summary({}),
            timezones=TIMEZONES,
            errors=errors_for(exc),
            saved=False,
            status_code=422,
        )
    request.app.state.profiles.save(user.id, valid)
    return RedirectResponse("/profile?saved=1", status_code=303)


@router.post("/profile/preview")
async def preview_profile(request: Request, user: CurrentUser):
    try:
        profile = ProfileInput.model_validate(form_values(await request.form()))
        text = summary(profile.model_dump())
    except ValidationError as exc:
        text = "; ".join(errors_for(exc))
    return request.app.state.renderer.response(request, "ProfileSummary", summary=text)


@router.get("/profile/export")
def export(request: Request, user: CurrentUser):
    return JSONResponse(
        request.app.state.profiles.export(user.id),
        headers={"Content-Disposition": 'attachment; filename="actually-remote-data.json"'},
    )


@router.post("/country")
async def country(request: Request):
    form = await request.form()
    value = str(form.get("country", "")).upper()
    if value not in COUNTRIES:
        raise HTTPException(422, "Choose a valid country")
    try:
        query = parse_search(QueryParams(str(form.get("query_string", ""))))
    except ValueError, ValidationError:
        raise HTTPException(422, "Invalid search context") from None
    response = RedirectResponse(query.url(country=value, cursor="", selected=None), status_code=303)
    request.app.state.profiles.store.save_profile(
        request.app.state.workspace.owner().id,
        {"resident_country": value, "timezone": DEFAULT_ZONES.get(value, "UTC")},
    )
    return response
