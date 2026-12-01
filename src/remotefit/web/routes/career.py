from fastapi import APIRouter, HTTPException, Request
from pydantic import ValidationError
from starlette.responses import RedirectResponse

from remotefit.career.gemini_models import CATALOG_CHECKED, MODEL_GUIDE, MODELS_BY_ID, model_groups
from remotefit.career.importing import import_career
from remotefit.career.models import (
    GROQ_MODELS,
    Achievement,
    CareerBlock,
    CareerProfile,
    Provider,
    WritingSettings,
)
from remotefit.career.store import Conflict

router = APIRouter()


def owner(request: Request) -> int:
    return request.app.state.workspace.owner().id


def career_page(request: Request, error: str = "", status: int = 200):
    profile, revision, pending = request.app.state.career.get(owner(request))
    reviewing = bool(pending) and (not profile.name or request.query_params.get("review") == "1")
    displayed = (
        CareerProfile.model_validate(pending["profile"]) if reviewing and pending else profile
    )
    return request.app.state.renderer.response(
        request,
        "Career",
        profile=displayed,
        revision=revision,
        pending=pending,
        reviewing=reviewing,
        saved=request.query_params.get("saved") == "1",
        error=error,
        status_code=status,
    )


@router.get("/career")
def career(request: Request):
    return career_page(request)


@router.post("/career/import")
async def stage_import(request: Request):
    form = await request.form()
    try:
        proposal = import_career(str(form.get("base", "")), str(form.get("bank", "")))
        request.app.state.career.stage(owner(request), proposal)
    except ValueError as exc:
        return career_page(request, str(exc), 422)
    return RedirectResponse("/career?review=1", status_code=303)


@router.post("/career")
async def save_career(request: Request):
    form = await request.form()
    store = request.app.state.career
    saved, _, pending = store.get(owner(request))
    accepting = form.get("accept_import") == "1"
    source = CareerProfile.model_validate(pending["profile"]) if accepting and pending else saved
    try:
        blocks = []
        for block in source.blocks:
            prefix = f"block.{block.id}"
            if form.get(prefix + ".remove") == "on":
                continue
            bullets = []
            for bullet in block.bullets:
                text = str(form.get(f"bullet.{bullet.id}.text", bullet.text)).strip()
                if text:
                    bullets.append(
                        Achievement(
                            id=bullet.id,
                            text=text,
                            enabled=form.get(f"bullet.{bullet.id}.enabled") == "on",
                            in_base=form.get(f"bullet.{bullet.id}.base") == "on",
                            tags=[
                                t.strip()
                                for t in str(form.get(f"bullet.{bullet.id}.tags", "")).split(",")
                                if t.strip()
                            ],
                        )
                    )
            bullets += [
                Achievement(text=t.strip(), in_base=False)
                for t in str(form.get(prefix + ".new", "")).splitlines()
                if t.strip()
            ]
            blocks.append(
                block.model_copy(
                    update={
                        "heading": str(form.get(prefix + ".heading", block.heading)),
                        "headline": str(form.get(prefix + ".headline", block.headline)).strip(),
                        "dates": str(form.get(prefix + ".dates", block.dates)),
                        "bullets": bullets,
                        "in_base": form.get(prefix + ".base") == "on",
                        "section": str(form.get(prefix + ".section", block.section)),
                    }
                )
            )
        if str(form.get("new.heading", "")).strip():
            blocks.append(
                CareerBlock(
                    heading=str(form["new.heading"]),
                    headline=str(form.get("new.headline", "")).strip(),
                    dates=str(form.get("new.dates", "")),
                    section=CareerBlock.model_validate(
                        {"heading": "entry", "section": form.get("new.section", "Experience")}
                    ).section,
                    bullets=[
                        Achievement(text=t.strip())
                        for t in str(form.get("new.bullets", "")).splitlines()
                        if t.strip()
                    ],
                )
            )
        profile = CareerProfile.model_validate(
            {
                "name": str(form.get("name", "")),
                "contacts": str(form.get("contacts", "")).splitlines(),
                "summary": str(form.get("summary", "")),
                "skills": str(form.get("skills", "")).splitlines(),
                "blocks": [b.model_dump() for b in blocks],
            }
        )
        store.save(
            owner(request), profile, int(str(form.get("revision", "0"))), accept_import=accepting
        )
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError, ValidationError:
        raise HTTPException(422, "Check the career fields and reload before saving") from None
    return RedirectResponse("/career?saved=1", status_code=303)


def settings_page(
    request: Request, error: str = "", status: int = 200, selected: Provider | None = None
):
    settings, saved_keys = request.app.state.career.preferences(owner(request))
    return request.app.state.renderer.response(
        request,
        "WritingSettings",
        settings=settings,
        saved_keys=saved_keys,
        providers=list(Provider),
        selected=selected or settings.provider,
        groq_models=GROQ_MODELS,
        local_address=request.app.state.settings.lm_studio_base_url,
        model_groups=model_groups(settings.model),
        model_guide=MODEL_GUIDE,
        catalog_checked=CATALOG_CHECKED,
        error=error,
        saved=request.query_params.get("saved") == "1",
        status_code=status,
    )


@router.get("/settings")
def settings(request: Request):
    return settings_page(request)


@router.post("/settings")
async def save_settings(request: Request):
    form = await request.form()
    current, _ = request.app.state.career.preferences(owner(request))
    try:
        provider = Provider(str(form.get("provider", "gemini")))
    except ValueError:
        return settings_page(request, "Choose a provider from the list.", 422)
    field = {
        Provider.GEMINI: "model",
        Provider.GROQ: "groq_model",
        Provider.LM_STUDIO: "lm_studio_model",
    }[provider]
    model = str(form.get(field, "")).strip()
    if provider == Provider.GEMINI and model not in MODELS_BY_ID and model != current.model:
        return settings_page(request, "Choose a model from the dropdown list.", 422, provider)
    if provider == Provider.LM_STUDIO and not model:
        return settings_page(
            request, "Enter the model identifier shown in LM Studio.", 422, provider
        )
    prefix = "" if provider == Provider.GEMINI else f"{provider}_"
    try:
        values = WritingSettings.model_validate(
            {
                **current.model_dump(),
                "provider": provider,
                field: model,
                "paper": form.get("paper"),
                "guidance": form.get("guidance", ""),
            }
        )
        key = str(form.get(f"{prefix}api_key", ""))
        if len(key) > 512:
            raise ValueError("Invalid key")
        request.app.state.career.set_preferences(
            owner(request), values, key, remove=form.get(f"{prefix}remove_key") == "on"
        )
    except ValueError:
        return settings_page(
            request,
            "Could not save settings. Check the model, paper size and local credential storage.",
            422,
            provider,
        )
    return RedirectResponse("/settings?saved=1", status_code=303)
