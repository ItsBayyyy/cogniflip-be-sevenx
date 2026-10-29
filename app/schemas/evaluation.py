from pydantic import BaseModel, Field, field_validator
from typing import Any, List, Literal


def _coerce_score(value: Any) -> Any:
    """LLM scores sometimes arrive as 87.5 or 104; round and clamp them
    instead of failing the whole evaluation."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return max(0, min(100, round(value)))
    return value

class Highlight(BaseModel):
    type: Literal['positive', 'negative'] = Field(..., description="positive untuk warna hijau, negative untuk merah")
    title: str = Field(..., description="Contoh: 'Strong opening' atau 'Tighten the middle'")
    description: str = Field(..., description="Penjelasan singkat")

class Breakdown(BaseModel):
    clarity: int = Field(..., ge=0, le=100)
    depth: int = Field(..., ge=0, le=100)
    pacing: int = Field(..., ge=0, le=100)
    charisma: int = Field(..., ge=0, le=100)

    _coerce = field_validator("clarity", "depth", "pacing", "charisma", mode="before")(_coerce_score)

class EvaluationResponse(BaseModel):
    overall_score: int = Field(..., ge=0, le=100, description="Skor utama")
    highlights: List[Highlight]
    breakdown: Breakdown

    _coerce = field_validator("overall_score", mode="before")(_coerce_score)