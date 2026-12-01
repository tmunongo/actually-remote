import difflib
import io
import json
import re
import zipfile
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from starlette.responses import JSONResponse, RedirectResponse, Response

from remotefit.career.models import CareerProfile
from remotefit.career.store import Conflict
from remotefit.documents.rendering import MIN_PAGE_FILL, render_document
from remotefit.services.catalog import external_url
from remotefit.web.routes.career import owner

router = APIRouter()


def draft_for(request: Request, draft_id: int):
    try:
        return request.app.state.documents.get(owner(request), draft_id)
    except LookupError:
        raise HTTPException(404, "Application not found") from None


def runs_for(request: Request, draft_id: int):
    # Read status before the draft so a completed run includes its saved revision.
    try:
        return request.app.state.documents.runs(owner(request), draft_id)
    except LookupError:
        raise HTTPException(404, "Application not found") from None


@router.get("/applications")
def applications(request: Request):
    return request.app.state.renderer.response(
        request, "Applications", drafts=request.app.state.documents.list(owner(request)), error=""
    )


@router.get("/applications/new")
def new_application(request: Request):
    return request.app.state.renderer.response(request, "NewApplication", error="")


@router.post("/applications")
async def create_application(request: Request):
    form = await request.form()
    profile, _, _ = request.app.state.career.get(owner(request))
    if not profile.name:
        return request.app.state.renderer.response(
            request,
            "NewApplication",
            error="Save your career profile before creating an application.",
            status_code=422,
        )
    company, title, description = (
        str(form.get(k, "")).strip() for k in ("company", "title", "description")
    )
    if (
        not company
        or not title
        or not description
        or max(len(company), len(title)) > 300
        or len(description) > 100_000
    ):
        raise HTTPException(
            422, "Add a company, title and job description (up to 100,000 characters)"
        )
    settings, _ = request.app.state.career.preferences(owner(request))
    draft_id = request.app.state.documents.create(
        owner(request),
        {
            "company": company,
            "title": title,
            "description": description,
            "url": external_url(str(form.get("url", ""))),
        },
        profile,
        settings.paper,
    )
    if form.get("generate") == "1":
        request.app.state.generation.start(
            owner(request), draft_id, 1, initial=True, timezone=generation_timezone(request)
        )
    return RedirectResponse(f"/applications/{draft_id}", status_code=303)


def generation_timezone(request: Request) -> str:
    return request.app.state.profiles.get(owner(request)).get("timezone") or "Africa/Harare"


@router.post("/jobs/{job_id}/application")
async def job_application(request: Request, job_id: int):
    job = request.app.state.catalog.index.detail(job_id, user_id=owner(request))
    if not job:
        raise HTTPException(404, "Job not available")
    profile, _, _ = request.app.state.career.get(owner(request))
    if not profile.name:
        return RedirectResponse("/career", status_code=303)
    settings, _ = request.app.state.career.preferences(owner(request))
    draft_id = request.app.state.documents.create(
        owner(request),
        {
            "id": job_id,
            "source": job["source"],
            "company": job["company_name"],
            "title": job["title"],
            "description": job.get("description_text") or "",
            "url": external_url(job.get("apply_url") or job.get("url")),
        },
        profile,
        settings.paper,
    )
    request.app.state.generation.start(
        owner(request), draft_id, 1, initial=True, timezone=generation_timezone(request)
    )
    return RedirectResponse(f"/applications/{draft_id}", status_code=303)


@router.get("/applications/{draft_id}")
def editor(request: Request, draft_id: int, revision: int | None = None):
    runs = runs_for(request, draft_id)
    try:
        document = request.app.state.documents.revision(owner(request), draft_id, revision)
    except LookupError:
        raise HTTPException(404, "Revision not found") from None
    error = ""
    try:
        layout = render_document(document["resume_md"], document["paper"])
        pages, page_fill = layout.pages, layout.page_fill[0]
    except ValueError as exc:
        pages, page_fill, error = None, None, str(exc)
    draft = draft_for(request, draft_id)
    if revision is None and draft["current_revision"] != document["number"]:
        return RedirectResponse(f"/applications/{draft_id}", status_code=303)
    return request.app.state.renderer.response(
        request,
        "ApplicationEditor",
        draft=draft,
        document=document,
        history=request.app.state.documents.history(owner(request), draft_id),
        job=json.loads(draft["job_snapshot_json"]),
        career=CareerProfile.model_validate_json(draft["career_snapshot_json"]),
        pages=pages,
        page_fill=page_fill,
        underfilled=pages == 1 and (page_fill or 0) < MIN_PAGE_FILL,
        error=error,
        runs=runs,
        sources=json.loads(document["sources_json"]),
        comparison="\n".join(
            line
            for field, label in (("resume_md", "résumé"), ("cover_md", "cover letter"))
            for line in difflib.unified_diff(
                request.app.state.documents.revision(owner(request), draft_id)[field].splitlines(),
                document[field].splitlines(),
                fromfile=f"Current {label}",
                tofile=f"Proposed {label}",
                lineterm="",
            )
        )
        if revision and revision != draft["current_revision"]
        else "",
        active=revision is None or revision == draft["current_revision"],
    )


@router.get("/applications/{draft_id}/history")
def document_history(request: Request, draft_id: int, revision: int | None = None):
    draft = draft_for(request, draft_id)
    history = request.app.state.documents.history(owner(request), draft_id)
    selected = draft["current_revision"] if revision is None else revision
    if not any(version["number"] == selected for version in history):
        raise HTTPException(404, "Revision not found")
    return request.app.state.renderer.response(
        request, "DocumentHistory", draft=draft, history=history, selected=selected
    )


@router.post("/applications/{draft_id}/save")
async def save_document(request: Request, draft_id: int):
    draft_for(request, draft_id)
    form = await request.form()
    try:
        number = request.app.state.documents.save(
            owner(request),
            draft_id,
            int(str(form.get("revision", "0"))),
            str(form.get("resume_md", "")),
            str(form.get("cover_md", "")),
            str(form.get("paper", "A4")),
        )
    except Conflict as exc:
        return JSONResponse({"error": str(exc)}, status_code=409)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    if "application/json" in request.headers.get("accept", ""):
        return JSONResponse({"revision": number})
    return RedirectResponse(f"/applications/{draft_id}", status_code=303)


@router.post("/applications/{draft_id}/restore/{number}")
async def restore_document(request: Request, draft_id: int, number: int):
    draft_for(request, draft_id)
    form = await request.form()
    try:
        version = request.app.state.documents.revision(owner(request), draft_id, number)
        request.app.state.documents.save(
            owner(request),
            draft_id,
            int(str(form.get("revision", "0"))),
            version["resume_md"],
            version["cover_md"],
            version["paper"],
            kind="restore",
            sources=json.loads(version["sources_json"]),
        )
    except LookupError:
        raise HTTPException(404, "Revision not found") from None
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from None
    return RedirectResponse(f"/applications/{draft_id}", status_code=303)


@router.get("/applications/{draft_id}/page-count")
def page_count(
    request: Request, draft_id: int, revision: int, kind: Literal["resume", "cover"] = "resume"
):
    draft_for(request, draft_id)
    try:
        document = request.app.state.documents.revision(owner(request), draft_id, revision)
        result = render_document(
            document["resume_md" if kind == "resume" else "cover_md"], document["paper"], kind
        )
        return {
            "pages": result.pages,
            "revision": revision,
            "page_fill": result.page_fill[0],
            "underfilled": result.pages == 1 and result.page_fill[0] < MIN_PAGE_FILL,
        }
    except ValueError, LookupError:
        raise HTTPException(422, "Could not preview this document") from None


@router.get("/applications/{draft_id}/{kind}.pdf")
def export_pdf(
    request: Request,
    draft_id: int,
    kind: Literal["resume", "cover"],
    revision: int | None = None,
    preview: bool = False,
):
    draft = draft_for(request, draft_id)
    try:
        document = request.app.state.documents.revision(owner(request), draft_id, revision)
        result = render_document(
            document["resume_md" if kind == "resume" else "cover_md"], document["paper"], kind
        )
    except LookupError:
        raise HTTPException(404, "Revision not found") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if (
        kind == "resume"
        and result.pages > 1
        and not preview
        and request.query_params.get("allow_overflow") != "1"
    ):
        raise HTTPException(
            409,
            "This résumé exceeds one page. "
            "Review it and choose Export multiple pages in the editor.",
        )
    filename = (
        re.sub(r"[^a-zA-Z0-9_-]", "_", f"{draft['company']}_{draft['title']}_{kind}")[:150] + ".pdf"
    )
    disposition = "inline" if preview else "attachment"
    return Response(
        result.pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disposition}; filename="{filename}"'},
    )


@router.get("/applications/{draft_id}/download.zip")
def download_both(request: Request, draft_id: int, revision: int | None = None):
    draft = draft_for(request, draft_id)
    try:
        version = request.app.state.documents.revision(owner(request), draft_id, revision)
    except LookupError:
        raise HTTPException(404, "Revision not found") from None
    try:
        resume = render_document(version["resume_md"], version["paper"], "resume")
        cover = render_document(version["cover_md"], version["paper"], "cover")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    if resume.pages > 1 and request.query_params.get("allow_overflow") != "1":
        raise HTTPException(409, "Review the page count and explicitly allow multi-page export.")
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("resume.pdf", resume.pdf)
        archive.writestr("cover_letter.pdf", cover.pdf)
    return Response(
        output.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="application-{draft["id"]}.zip"'},
    )


@router.post("/applications/{draft_id}/generate")
async def generate_documents(request: Request, draft_id: int):
    draft_for(request, draft_id)
    form = await request.form()
    try:
        mode = str(form.get("mode", "generate"))
        if mode not in {"generate", "fit"}:
            raise ValueError("Invalid action")
        request.app.state.generation.start(
            owner(request),
            draft_id,
            int(str(form.get("revision", "0"))),
            "fit" if mode == "fit" else "generate",
            timezone=generation_timezone(request),
        )
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError:
        raise HTTPException(422, "Invalid generation request") from None
    return RedirectResponse(f"/applications/{draft_id}", status_code=303)


@router.get("/applications/{draft_id}/generation-status")
def generation_status(request: Request, draft_id: int):
    runs = runs_for(request, draft_id)
    return request.app.state.renderer.response(
        request,
        "GenerationStatus",
        draft=draft_for(request, draft_id),
        runs=runs,
    )


@router.post("/applications/{draft_id}/applied")
def mark_applied(request: Request, draft_id: int):
    draft = draft_for(request, draft_id)
    request.app.state.documents.mark_applied(owner(request), draft_id)
    if draft["job_id"]:
        request.app.state.profiles.store.set_state(owner(request), draft["job_id"], "applied")
    return RedirectResponse(f"/applications/{draft_id}", status_code=303)
