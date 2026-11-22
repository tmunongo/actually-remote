"""Actionable generation failures without retaining provider bodies or personal text."""

import json
import re
from typing import Literal

from pydantic import ValidationError

REQUEST_TIMEOUT_SECONDS = 60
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
            return f" Google rejected the {parameter} setting for this request."
    return " The model or request format was not accepted."


def failure_message(error: Exception, model: str, stage: FailureStage) -> str:
    selected = (
        model if re.fullmatch(r"gemini-[a-zA-Z0-9_.-]{1,90}", model) else "Selected Gemini model"
    )
    status = provider_status(error)
    if status == 503:
        detail = (
            "Google could not serve the request because of high demand "
            "or temporary unavailability (HTTP 503)." + _retry_delay(error)
        )
    elif status == 429:
        detail = "Google's request or token quota was reached (HTTP 429)." + _retry_delay(error)
    elif status == 401:
        detail = "Google rejected the API key (HTTP 401). Replace it in Settings."
    elif status == 403:
        detail = (
            "Google denied access (HTTP 403). Check this model's availability, project "
            "billing and API key restrictions."
        )
    elif status == 402:
        detail = (
            "Google requires billing or additional API credits (HTTP 402). Check your "
            "Google project."
        )
    elif status == 404:
        detail = (
            "Google could not find this model (HTTP 404). Choose an available model in Settings."
        )
    elif status == 408:
        detail = (
            "Google's request deadline expired (HTTP 408). Retry later or choose a faster model."
        )
    elif status in {400, 422}:
        detail = (
            f"Google rejected the generation request (HTTP {status})."
            + _request_problem(error)
            + " Choose another model or check for an app update."
        )
    elif status is not None and status >= 500:
        detail = f"Google encountered a temporary server error (HTTP {status})." + _retry_delay(
            error
        )
    elif status is not None:
        detail = (
            f"Google's response could not be processed (HTTP {status}). "
            "Try another model; if it continues, check for an app update."
        )
    elif type(error).__name__ in {
        "APITimeoutError",
        "TimeoutException",
        "ReadTimeout",
        "ConnectTimeout",
        "WriteTimeout",
        "PoolTimeout",
    }:
        detail = (
            f"The Google request timed out after {REQUEST_TIMEOUT_SECONDS} seconds. "
            "Google may be busy; retry later or choose a faster model."
        )
    elif isinstance(error, TimeoutError):
        detail = "Generation exceeded its time limit. Retry later or choose a faster model."
    elif type(error).__name__ in {
        "APIConnectionError",
        "ConnectError",
        "ReadError",
        "WriteError",
        "NetworkError",
        "ProxyError",
    }:
        detail = (
            "The connection to Google failed. Check your internet connection or proxy, then retry."
        )
    elif isinstance(error, SelectionError):
        detail = {
            "unknown_achievement": (
                "The response selected an achievement that is missing or excluded from "
                "this application's career snapshot."
            ),
            "duplicate_achievement": "The response selected the same achievement more than once.",
            "unsupported_metric": (
                "The response added a numeric claim unsupported by its source achievement."
            ),
            "invalid_skill": (
                "The response selected a skill that isn't in this application's career snapshot."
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
    elif isinstance(error, ModelResponseError):
        detail = {
            "incomplete": (
                "Google stopped before completing the document response. Generate a new "
                "candidate or try a faster model."
            ),
            "blocked": (
                "Google blocked the response. Review the job description and writing "
                "guidance before retrying."
            ),
            "failed": (
                "Google reported that document generation failed. Retry later or choose "
                "another model."
            ),
        }.get(
            error.reason,
            "Google returned no document text. Generate a new candidate or try another model.",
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
