from fastapi import HTTPException, Request

from remotefit.auth.models import Anonymous, User
from remotefit.services.profiles import COUNTRIES, Audience, audience


def get_current_user(request: Request) -> User | Anonymous:
    return request.state.auth.user if request.state.auth else Anonymous()


def require_user(request: Request) -> User:
    user = get_current_user(request)
    if isinstance(user, Anonymous):
        raise HTTPException(401, "Sign in to use this page")
    return user


def require_admin(request: Request) -> User:
    user = require_user(request)
    if not user.is_admin:
        raise HTTPException(403, "Administrator access required")
    return user


def get_audience(request: Request) -> Audience | None:
    if hasattr(request.state, "audience"):
        return request.state.audience
    user = get_current_user(request)
    if isinstance(user, User):
        request.state.audience = audience(request.app.state.profiles.get(user.id))
        return request.state.audience
    country = request.query_params.get("country", request.cookies.get("country", "")).upper()
    if country and country not in COUNTRIES:
        raise HTTPException(400, "Choose a valid country")
    return audience({"resident_country": country})
