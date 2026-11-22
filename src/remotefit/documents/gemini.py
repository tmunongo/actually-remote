"""Stateless Gemini calls; the writer never owns document persistence."""

import json
from typing import Protocol

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from remotefit.career.gemini_models import MODELS_BY_ID
from remotefit.documents.errors import REQUEST_TIMEOUT_SECONDS, ModelResponseError


class SelectedAchievement(BaseModel):
    source_id: str
    text: str = Field(min_length=1, max_length=3000)


class TailoredApplication(BaseModel):
    summary: str = Field(max_length=1500)
    skill_indices: list[int] = Field(default_factory=list)
    achievements: list[SelectedAchievement] = Field(min_length=1, max_length=30)
    cover_body: str = Field(min_length=1, max_length=12000)


class FitProposal(BaseModel):
    resume_md: str = Field(min_length=1, max_length=100000)


class Writer(Protocol):
    async def complete(
        self, api_key: str, model: str, instruction: str, payload: dict, schema: type[BaseModel]
    ) -> str: ...


class GeminiWriter:
    async def complete(
        self, api_key: str, model: str, instruction: str, payload: dict, schema: type[BaseModel]
    ) -> str:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=REQUEST_TIMEOUT_SECONDS * 1000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        generation_config: dict[str, float | int | str] = {
            "temperature": 0.25,
            "max_output_tokens": 6000,
        }
        option = MODELS_BY_ID.get(model)
        if option and option.thinking_level:
            # Keep reasoning within the short application-writing output budget.
            generation_config["thinking_level"] = option.thinking_level
        try:
            async with client.aio as asynchronous:
                result = await asynchronous.interactions.create(
                    model=model,
                    input=json.dumps(payload, ensure_ascii=False),
                    system_instruction=instruction,
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": schema.model_json_schema(),
                    },
                    generation_config=generation_config,
                    store=False,
                    automatic_continuation=False,
                )
                status = getattr(result, "status", None)
                if status in {
                    "incomplete",
                    "requires_continuation",
                    "requires_action",
                    "in_progress",
                }:
                    raise ModelResponseError("incomplete")
                if status in {"failed", "cancelled"}:
                    raise ModelResponseError("failed")
                output = getattr(result, "output_text", None)
                if not isinstance(output, str) or not output.strip():
                    raise ModelResponseError("empty")
                return output
        finally:
            client.close()
