import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from remotefit.auth.models import User
from remotefit.web.deps import require_user

router = APIRouter()
CurrentUser = Annotated[User, Depends(require_user)]


@router.get("/import")
def import_form(request: Request, user: CurrentUser):
    return request.app.state.renderer.response(request, "Import", message="", error="")


@router.post("/import")
async def import_url(request: Request, user: CurrentUser):
    form = await request.form()
    try:
        value = str(form.get("url", ""))
        if len(value) > 2048:
            raise ValueError("URL too long")
        result = await request.app.state.imports.import_url(user.id, value)
        return request.app.state.renderer.response(
            request,
            "Import",
            message=f"Verified {result['seen']} open jobs on the employer’s board.",
            error="",
        )
    except PermissionError:
        return request.app.state.renderer.response(
            request,
            "Import",
            message="",
            error="Daily import limit reached. Try again tomorrow.",
            status_code=429,
        )
    except Exception as exc:
        logging.getLogger("remotefit.import").warning(
            "import_failed", extra={"error_type": type(exc).__name__}
        )
        return request.app.state.renderer.response(
            request,
            "Import",
            message="",
            error=(
                "Could not verify this posting. Use an open job or board "
                "on Greenhouse, Lever or Ashby."
            ),
            status_code=422,
        )
