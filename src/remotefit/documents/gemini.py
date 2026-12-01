"""Stateless Gemini calls; the writer never owns document persistence."""

import json

from google import genai
from google.genai import types
from pydantic import BaseModel

from remotefit.career.gemini_models import MODELS_BY_ID
from remotefit.career.models import Provider
from remotefit.documents.errors import ModelResponseError


class GeminiWriter:
    async def complete(
        self, api_key: str, model: str, instruction: str, payload: dict, schema: type[BaseModel]
    ) -> str:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=Provider.GEMINI.timeout * 1000,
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
