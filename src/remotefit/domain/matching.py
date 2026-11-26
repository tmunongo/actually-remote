"""Career fit estimates, separate from remote hiring eligibility."""

from typing import Annotated

from pydantic import BaseModel, Field

MatchReason = Annotated[str, Field(min_length=1, max_length=500)]


class MatchRating(BaseModel):
    score: int = Field(ge=0, le=100, strict=True)
    summary: str = Field(min_length=1, max_length=1200)
    strengths: list[MatchReason] = Field(max_length=5)
    gaps: list[MatchReason] = Field(max_length=5)

    @property
    def label(self) -> str:
        if self.score >= 80:
            return "Strong match"
        if self.score >= 60:
            return "Good match"
        if self.score >= 40:
            return "Partial match"
        return "Limited match"


class JobMatchView(BaseModel):
    rating: MatchRating | None = None
    unavailable: str = ""
    setup_url: str = ""
