from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.responses import RedirectResponse

from remotefit.auth.models import User
from remotefit.web.deps import require_admin

router = APIRouter(prefix="/admin")
Administrator = Annotated[User, Depends(require_admin)]


@router.get("/health")
def health(request: Request, user: Administrator):
    return request.app.state.renderer.response(
        request, "AdminHealth", health=request.app.state.admin.health(user.id), message=""
    )


@router.post("/suppress")
async def suppress(request: Request, user: Administrator):
    form = await request.form()
    try:
        subject_id = int(str(form.get("subject_id", "")))
        result = request.app.state.admin.suppress(
            user.id, str(form.get("subject", "")), subject_id, str(form.get("reason", ""))
        )
        if not result:
            raise HTTPException(404, "Catalog entry not found")
    except ValueError:
        raise HTTPException(422, "Choose a job/company ID and reason of 1–500 characters") from None
    return RedirectResponse("/admin/health", status_code=303)
