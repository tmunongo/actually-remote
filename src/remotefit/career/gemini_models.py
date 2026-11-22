"""Text models verified against Google's published catalogue on 2026-11-22.

Sources: https://aistudio.google.com/docs/choosing-a-model
         https://aistudio.google.com/docs/models
Media, embedding and discontinued models are not offered as new writing choices.
"""

from dataclasses import dataclass

DEFAULT_MODEL = "gemini-4-hydrogen"
MODEL_GUIDE = "https://aistudio.google.com/docs/choosing-a-model"
CATALOG_CHECKED = "22 November 2026"


@dataclass(frozen=True)
class ModelOption:
    id: str
    label: str
    group: str
    thinking_level: str | None = None


MODEL_OPTIONS = (
    ModelOption(DEFAULT_MODEL, "Gemini 4 Hydrogen · recommended", "Recommended models", "low"),
    ModelOption("gemini-4-neon", "Gemini 4 Neon · paid API tier", "Recommended models", "low"),
    ModelOption("gemini-4-carbon", "Gemini 4 Carbon · paid API tier", "Recommended models", "low"),
    ModelOption(
        "gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite · fastest", "Recommended models", "minimal"
    ),
    ModelOption("gemini-4-argon", "Gemini 4 Argon", "Other available models", "low"),
    ModelOption("gemini-3.8-flash", "Gemini 3.8 Flash", "Other available models"),
    ModelOption("gemini-3.6-flash", "Gemini 3.6 Flash", "Other available models"),
    ModelOption("gemini-3.1-flash-lite", "Gemini 3.1 Flash-Lite", "Other available models"),
    ModelOption("gemini-3.1-pro-preview", "Gemini 3.1 Pro · preview", "Preview models"),
    ModelOption("gemini-3-flash-preview", "Gemini 3 Flash · preview", "Preview models"),
)
MODELS_BY_ID = {model.id: model for model in MODEL_OPTIONS}


def model_groups(current: str) -> dict[str, list[ModelOption]]:
    groups: dict[str, list[ModelOption]] = {}
    for model in MODEL_OPTIONS:
        groups.setdefault(model.group, []).append(model)
    # Older configurations remain editable without silently changing the chosen model.
    if current not in MODELS_BY_ID:
        groups["Previously saved"] = [ModelOption(current, current, "Previously saved")]
    return groups
