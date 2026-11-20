from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import ValidationError
from starlette.datastructures import QueryParams
from starlette.responses import JSONResponse, RedirectResponse

from remotefit.auth.login import GENERIC_RESPONSE
from remotefit.auth.models import User
from remotefit.auth.security import COOKIE, client_ip
from remotefit.services.catalog import parse_search
from remotefit.services.profiles import COUNTRIES, TIMEZONES, ProfileInput, form_values, summary
from remotefit.web.deps import require_admin, require_user

CurrentUser = Annotated[User, Depends(require_user)]
Administrator = Annotated[User, Depends(require_admin)]

router = APIRouter()


@router.get("/signin")
def signin(request: Request):
    return request.app.state.renderer.response(request, "SignIn", message="")


@router.post("/signin")
async def request_link(request: Request, tasks: BackgroundTasks):
    form = await request.form()
    tasks.add_task(
        request.app.state.login.request_link, str(form.get("email", "")), client_ip(request)
    )
    return request.app.state.renderer.response(request, "SignIn", message=GENERIC_RESPONSE)


@router.get("/signin/confirm")
def confirmation(request: Request, token: str = ""):
    # Never look up or consume the token on GET: mail scanners can visit safely.
    return request.app.state.renderer.response(request, "Confirm", token=token[:256], error="")


@router.post("/signin/confirm")
async def complete_signin(request: Request):
    if not request.app.state.limiter.allow("confirm", client_ip(request), 30, 60):
        raise HTTPException(429, "Too many attempts. Try again shortly.")
    form = await request.form()
    token = str(form.get("token", ""))
    result = (
        request.app.state.auth_store.redeem(
            token, request.headers.get("user-agent", ""), request.cookies.get(COOKIE)
        )
        if len(token) <= 256
        else None
    )
    if result is None:
        return request.app.state.renderer.response(
            request,
            "Confirm",
            token="",
            error="This link is invalid or expired. Request a new sign-in link.",
            status_code=400,
        )
    raw, _auth = result
    request.state.new_session = raw
    return RedirectResponse("/profile", status_code=303)


@router.post("/logout")
def logout(request: Request, user: CurrentUser):
    request.app.state.auth_store.revoke(user.id, request.state.auth.session_hash)
    request.state.clear_session = True
    return RedirectResponse("/", status_code=303)


@router.post("/sessions/revoke")
def revoke_all(request: Request, user: CurrentUser):
    request.app.state.auth_store.revoke(user.id)
    request.state.clear_session = True
    return RedirectResponse("/signin", status_code=303)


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


@router.post("/profile/delete")
async def delete_account(request: Request, user: CurrentUser):
    form = await request.form()
    if form.get("confirmation") != "DELETE":
        raise HTTPException(422, "Type DELETE to confirm account deletion")
    request.app.state.profiles.delete(user.id)
    request.state.clear_session = True
    return RedirectResponse("/", status_code=303)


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
    response.set_cookie(
        "country", value, max_age=365 * 86400, samesite="lax", secure=True, httponly=True, path="/"
    )
    return response


@router.get("/admin")
def administration(request: Request, user: Administrator):
    return request.app.state.renderer.response(request, "Admin")
