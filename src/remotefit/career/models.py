from typing import Literal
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
    dates: str = Field(default="", max_length=200)
    bullets: list[Achievement] = Field(default_factory=list)
    in_base: bool = True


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


class WritingSettings(BaseModel):
    model: str = Field(default=DEFAULT_MODEL, pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    paper: Literal["A4", "Letter"] = "A4"
    guidance: str = Field(
        default="Use direct, specific language. Avoid hype and generic claims.", max_length=10000
    )
