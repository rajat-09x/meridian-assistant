from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints, field_validator

Identifier = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"
    ),
]
MessageText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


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


class ChatRequest(BaseModel):
    customer_id: Identifier = Field(examples=["cust_001"])
    session_id: Identifier = Field(examples=["sess_42"])
    message: MessageText = Field(examples=["What's the balance on my checking account?"])


class ChatResponse(BaseModel):
    session_id: str
    intent: Intent
    confidence_score: float
    suggested_action: str
    tools_used: list[str] = Field(default_factory=list)
    fallback: bool = Field(
        description="True when the model failed and a safe default was returned."
    )
