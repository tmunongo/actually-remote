"""Actionable generation failures without retaining provider bodies or personal text."""

import json
import re
from typing import Literal

from pydantic import ValidationError

from remotefit.career.models import Provider

FailureStage = Literal["prepare", "provider", "response", "sources", "pdf", "saving"]


class SelectionError(ValueError):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


class ModelResponseError(ValueError):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def provider_status(error: Exception) -> int | None:
    response = getattr(error, "response", None) or getattr(error, "raw_response", None)
    for value in (
        getattr(error, "code", None),
        getattr(error, "status_code", None),
        getattr(response, "status_code", None),
    ):
        if isinstance(value, str) and len(value) == 3 and value.isdigit():
            value = int(value)
        if type(value) is int and 100 <= value <= 599:
            return value
    return None


def _retry_delay(error: Exception) -> str:
    response = getattr(error, "response", None) or getattr(error, "raw_response", None)
    headers = getattr(response, "headers", None) or getattr(error, "headers", {})
    retry = str(headers.get("retry-after", "")) if headers else ""
    if len(retry) <= 5 and retry.isdigit() and 0 < int(retry) <= 86400:
        return f" Wait about {int(retry)} seconds before retrying."
    return " Try again later, or choose another model in Settings."


def _request_problem(error: Exception) -> str:
    # Inspect only for known request parameter names; never echo the provider message.
    body = getattr(error, "body", None)
    if isinstance(body, str) and len(body) < 20000:
        try:
            body = json.loads(body)
        except ValueError, RecursionError:
            body = None
    detail = body.get("error", {}) if isinstance(body, dict) else {}
    if not isinstance(detail, dict):
        detail = {}
    message = detail.get("message", "")
    if not isinstance(message, str):
        message = ""
    for pattern, parameter in (
        (r"thinking_?level", "thinking_level"),
        (r"max_?output_?tokens", "max_output_tokens"),
        (r"temperature", "temperature"),
        (r"response_?format|schema", "response schema"),
    ):
        if re.search(pattern, message, flags=re.I):
            return f" The provider rejected the {parameter} setting for this request."
    return " The model or request format was not accepted."


def provider_problem(error: Exception, provider: Provider) -> str:
    name = provider.label
    status = provider_status(error)
    if status == 503:
        return (
            f"{name} is temporarily unavailable or experiencing high demand (HTTP 503)."
            + _retry_delay(error)
        )
    if status == 429:
        return f"{name}'s request or token quota was reached (HTTP 429)." + _retry_delay(error)
    if status == 401:
        if provider == Provider.LM_STUDIO:
            return "LM Studio requires a valid API token (HTTP 401). Enter it in Settings."
        return f"{name} rejected the API key (HTTP 401). Check it in Settings."
    if status == 403:
        return f"{name} denied access (HTTP 403). Check model availability and API key permissions."
    if status == 402:
        return f"{name} requires billing or additional API credits (HTTP 402)."
    if status == 404:
        return (
            f"{name} could not find this model or endpoint (HTTP 404). Check the model in Settings."
        )
    if status == 408:
        return (
            f"{name}'s request deadline expired (HTTP 408). Retry later or choose a faster model."
        )
    if status in {400, 422}:
        return (
            f"{name} rejected the request (HTTP {status})."
            + _request_problem(error)
            + " Check your selected model."
        )
    if status is not None and status >= 500:
        return f"{name} encountered a temporary server error (HTTP {status})." + _retry_delay(error)
    if status is not None:
        return f"{name}'s response could not be processed (HTTP {status}). Check Settings."
    if type(error).__name__ in {
        "APITimeoutError",
        "TimeoutException",
        "ReadTimeout",
        "ConnectTimeout",
        "WriteTimeout",
        "PoolTimeout",
    } or isinstance(error, TimeoutError):
        return (
            f"The {name} request timed out. The request limit is {provider.timeout} seconds. "
            "Retry later or choose a faster model."
        )
    if type(error).__name__ in {
        "APIConnectionError",
        "ConnectError",
        "ReadError",
        "WriteError",
        "NetworkError",
        "ProxyError",
    }:
        if provider == Provider.LM_STUDIO:
            return "Start the LM Studio server and check its address in Settings."
        return (
            f"The connection to {name} failed. Check your internet connection or proxy, then retry."
        )
    if isinstance(error, ModelResponseError):
        return {
            "incomplete": f"{name} stopped before completing the response. Try another model.",
            "blocked": f"{name} blocked the response. Review the supplied text before retrying.",
            "failed": f"{name} reported that generation failed. Try another model.",
            "invalid": f"{name} returned an unexpected format. Check the model and endpoint.",
        }.get(error.reason, f"{name} returned no document text. Try again or choose another model.")
    return ""


def failure_message(error: Exception, model: str, stage: FailureStage, provider: Provider) -> str:
    selected = model if re.fullmatch(r"[a-zA-Z0-9_./:@+-]{1,200}", model) else provider.label
    detail = provider_problem(error, provider)
    if detail:
        return f"{selected}: {detail} Your saved documents are unchanged."
    if isinstance(error, SelectionError):
        detail = {
            "unknown_achievement": (
                "The response selected an achievement that is missing or excluded from "
                "this application's career snapshot."
            ),
            "duplicate_achievement": "The response selected the same achievement more than once.",
            "unsupported_metric": (
                "The response added a numeric claim unsupported by its source achievement."
            ),
        }.get(
            error.reason, "The response contained an invalid achievement selection."
        ) + " Generate a new candidate; your career facts have not been changed."
    elif isinstance(error, ValidationError):
        labels = {
            "cover_body": "cover letter",
            "resume_md": "résumé",
            "summary": "résumé summary",
            "achievements": "achievements",
            "skill_indices": "skills",
        }
        fields = {
            labels.get(str(e["loc"][0]), "document") if e["loc"] else "document"
            for e in error.errors(include_input=False, include_context=False, include_url=False)
        }
        detail = (
            "The response didn't match the required document format ("
            + ", ".join(sorted(fields))
            + "). Generate a new candidate or try another model."
        )
    elif stage == "pdf":
        detail = (
            "The document text was generated, but the PDF preview could not be "
            "rendered. Check the PDF/Pango installation and document length."
        )
    elif stage == "saving":
        detail = (
            "The generated documents could not be saved locally. Check disk space and "
            "database access before retrying."
        )
    elif stage == "sources":
        detail = (
            "The response couldn't be matched to your saved achievements. Generate a "
            "new candidate or review your career source material."
        )
    else:
        detail = (
            "The application couldn't complete document generation. Try another "
            "candidate; if it persists, report this error."
        )
    return f"{selected}: {detail} Your saved documents are unchanged."
