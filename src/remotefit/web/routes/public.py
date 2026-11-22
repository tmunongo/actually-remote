from fastapi import APIRouter, Request
from starlette.responses import PlainTextResponse

from remotefit.services.policies import PAGES

router = APIRouter()


@router.get("/robots.txt")
def robots(request: Request):
    return PlainTextResponse("User-agent: *\nDisallow: /\n")


def policy(request: Request):
    key = request.url.path.strip("/")
    title, sections = PAGES[key]
    return request.app.state.renderer.response(
        request,
        "Policy",
        title=title,
        sections=sections,
        contact=str(request.app.state.settings.contact_email or ""),
    )


# Explicit public routes cannot shadow admin, profile or future catalog paths.
for name in ("estimates",):
    router.add_api_route(f"/{name}", policy, methods=["GET"], name=name)
