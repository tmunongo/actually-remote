from enum import StrEnum
from typing import Literal, get_args
from uuid import uuid4

from pydantic import BaseModel, Field, model_validator

from remotefit.career.gemini_models import DEFAULT_MODEL


def identifier() -> str:
    return uuid4().hex


class Achievement(BaseModel):
    id: str = Field(default_factory=identifier, pattern=r"^[a-zA-Z0-9_-]+$")
    text: str = Field(min_length=1, max_length=10000)
    tags: list[str] = Field(default_factory=list)
    enabled: bool = True
    in_base: bool = True


class CareerBlock(BaseModel):
    id: str = Field(default_factory=identifier, pattern=r"^[a-zA-Z0-9_-]+$")
    section: Literal["Experience", "Projects", "Education"] = "Experience"
    heading: str = Field(min_length=1, max_length=500)
    headline: str = Field(default="", max_length=500)
    dates: str = Field(default="", max_length=200)
    bullets: list[Achievement] = Field(default_factory=list)
    in_base: bool = True

    def writer_context(self) -> dict[str, str]:
        facts = {"section": self.section, "heading": self.heading, "dates": self.dates}
        if self.section == "Projects" and self.headline:
            facts["headline"] = self.headline
        return facts


class CareerProfile(BaseModel):
    name: str = Field(default="", max_length=200)
    contacts: list[str] = Field(default_factory=list)
    summary: str = Field(default="", max_length=5000)
    blocks: list[CareerBlock] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [b.id for b in self.blocks] + [a.id for b in self.blocks for a in b.bullets]
        if len(ids) != len(set(ids)):
            raise ValueError("Career entries must have unique identifiers")
        return self


class Provider(StrEnum):
    GEMINI = "gemini"
    GROQ = "groq"
    LM_STUDIO = "lm_studio"

    @property
    def label(self) -> str:
        return {self.GEMINI: "Gemini", self.GROQ: "Groq", self.LM_STUDIO: "LM Studio"}[self]

    @property
    def timeout(self) -> int:
        return 300 if self == self.LM_STUDIO else 60


GroqModel = Literal["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
GROQ_MODELS = get_args(GroqModel)


class WritingSettings(BaseModel):
    provider: Provider = Provider.GEMINI
    groq_model: GroqModel = "openai/gpt-oss-120b"
    lm_studio_model: str = Field(default="", max_length=200, pattern=r"^[^\p{Cc}]*$")
    # Existing workspaces store their Gemini model under this name.
    model: str = Field(default=DEFAULT_MODEL, pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    paper: Literal["A4", "Letter"] = "A4"
    guidance: str = Field(
        default="Use direct, specific language. Avoid hype and generic claims.", max_length=10000
    )

    @model_validator(mode="after")
    def require_local_model(self):
        if self.provider == Provider.LM_STUDIO and not self.lm_studio_model.strip():
            raise ValueError("Enter the model identifier from LM Studio.")
        return self

    @property
    def selected_model(self) -> str:
        return {
            Provider.GEMINI: self.model,
            Provider.GROQ: self.groq_model,
            Provider.LM_STUDIO: self.lm_studio_model,
        }[self.provider]
