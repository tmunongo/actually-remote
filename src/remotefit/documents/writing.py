"""Structured model requests shared by matching, tailoring and fitting."""

import asyncio
import json
import re
from typing import Protocol

import httpx
from pydantic import BaseModel, Field

from remotefit.career.models import Provider
from remotefit.documents.errors import ModelResponseError
from remotefit.documents.gemini import GeminiWriter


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
        self,
        provider: Provider,
        api_key: str,
        model: str,
        instruction: str,
        payload: dict,
        schema: type[BaseModel],
    ) -> str: ...


class ModelWriter:
    def __init__(self, lm_studio_base_url: str):
        self.lm_studio_base_url = lm_studio_base_url

    async def complete(
        self,
        provider: Provider,
        api_key: str,
        model: str,
        instruction: str,
        payload: dict,
        schema: type[BaseModel],
    ) -> str:
        async with asyncio.timeout(provider.timeout + 10):
            if provider == Provider.GEMINI:
                return await GeminiWriter().complete(api_key, model, instruction, payload, schema)
            local = provider == Provider.LM_STUDIO
            base_url = self.lm_studio_base_url if local else "https://api.groq.com/openai/v1"
            content = json.dumps(payload, ensure_ascii=False)
            model_name = model.rsplit("/", 1)[-1]
            if local and re.search(r"(?<![a-z0-9])gemma[-_ ]?2(?![a-z0-9])", model_name, re.I):
                # Gemma 2's chat template accepts the instruction in the first user turn.
                messages = [{"role": "user", "content": f"{instruction}\n\n{content}"}]
            else:
                messages = [
                    {"role": "system", "content": instruction},
                    {"role": "user", "content": content},
                ]
            body = {
                "model": model,
                "messages": messages,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
                },
                "temperature": 0.25,
                "stream": False,
            }
            if not local:
                body.update(reasoning_effort="low", max_completion_tokens=4096)
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
            async with httpx.AsyncClient(timeout=provider.timeout, trust_env=not local) as client:
                response = await client.post(
                    f"{base_url}/chat/completions", json=body, headers=headers
                )
                response.raise_for_status()
            try:
                choice = response.json()["choices"][0]
                if choice.get("finish_reason") == "length":
                    raise ModelResponseError("incomplete")
                if choice.get("finish_reason") == "content_filter" or choice["message"].get(
                    "refusal"
                ):
                    raise ModelResponseError("blocked")
                output = choice["message"]["content"]
            except KeyError, IndexError, TypeError, AttributeError, json.JSONDecodeError:
                raise ModelResponseError("invalid") from None
            if not isinstance(output, str) or not output.strip():
                raise ModelResponseError("empty")
            return output
