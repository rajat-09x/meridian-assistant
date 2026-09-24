from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class Intent(StrEnum):
    BALANCE_INQUIRY = "BALANCE_INQUIRY"
    DISPUTE_INITIATION = "DISPUTE_INITIATION"
    FEE_INQUIRY = "FEE_INQUIRY"
    GENERAL_FAQ = "GENERAL_FAQ"
    ESCALATE_HUMAN = "ESCALATE_HUMAN"


class TriageResult(BaseModel):
    intent: Intent
    confidence_score: float = Field(ge=0.0, le=1.0)
    suggested_action: str = Field(min_length=1, max_length=300)

    @field_validator("intent", mode="before")
    @classmethod
    def _upper(cls, v: Any) -> Any:
        return v.strip().upper() if isinstance(v, str) else v

    @field_validator("suggested_action", mode="before")
    @classmethod
    def _one_line(cls, v: Any) -> Any:
        return " ".join(v.split()) if isinstance(v, str) else v
