from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, StringConstraints


def _upper(v: Any) -> Any:
    return v.strip().upper() if isinstance(v, str) else v


def _one_line(v: Any) -> Any:
    return " ".join(v.split()) if isinstance(v, str) else v


Identifier = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"
    ),
]
MessageText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]
OneLine = Annotated[str, BeforeValidator(_one_line)]


def _cents(d: Decimal) -> Decimal:
    return d.quantize(Decimal("0.01"))


Money = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2), AfterValidator(_cents)]
Balance = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2), AfterValidator(_cents)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


# --- chat ---


class Intent(StrEnum):
    BALANCE_INQUIRY = "BALANCE_INQUIRY"
    DISPUTE_INITIATION = "DISPUTE_INITIATION"
    FEE_INQUIRY = "FEE_INQUIRY"
    GENERAL_FAQ = "GENERAL_FAQ"
    ESCALATE_HUMAN = "ESCALATE_HUMAN"


class TriageResult(BaseModel):
    """Model output for a chat message."""

    intent: Annotated[Intent, BeforeValidator(_upper)]
    confidence_score: float = Field(ge=0.0, le=1.0)
    suggested_action: OneLine = Field(min_length=1, max_length=300)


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


class ChatSession(BaseModel):
    customer_id: str
    session_id: str
    title: str
    created_at: datetime
    updated_at: datetime
    turn_count: int


class ChatTurn(BaseModel):
    turn_id: int
    message: str
    reply: ChatResponse | None = None
    status: Literal["PENDING", "COMPLETED", "INTERRUPTED"]
    created_at: datetime
    finished_at: datetime | None = None


class ChatSessionDetail(BaseModel):
    session: ChatSession
    turns: list[ChatTurn]
    has_more: bool


# --- disputes ---


class DisputeStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"


class RiskLevel(StrEnum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class DisputeCategory(StrEnum):
    UNAUTHORIZED_CHARGE = "UNAUTHORIZED_CHARGE"
    BILLING_ERROR = "BILLING_ERROR"
    MERCHANT_DISPUTE = "MERCHANT_DISPUTE"
    OTHER = "OTHER"


class DisputeEnrichment(BaseModel):
    """Model output for a dispute."""

    risk_level: Annotated[RiskLevel, BeforeValidator(_upper)]
    dispute_category: Annotated[DisputeCategory, BeforeValidator(_upper)]
    summary: OneLine = Field(min_length=1, max_length=200)


class DisputeCreate(BaseModel):
    customer_id: Identifier = Field(examples=["cust_001"])
    transaction_id: Identifier = Field(examples=["txn_9002"])
    amount: Money = Field(examples=[129.99])
    dispute_reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)
    ] = Field(examples=["I was charged twice for the same Amazon order."])


class DisputeJob(BaseModel):
    job_id: str
    customer_id: str
    transaction_id: str
    amount: Decimal
    dispute_reason: str
    status: DisputeStatus
    attempts: int
    last_error: str | None = None
    enrichment: DisputeEnrichment | None = None
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None


class Stats(BaseModel):
    queue_depth: int = Field(description="Jobs waiting for a free worker.")
    jobs_by_status: dict[DisputeStatus, int]
    avg_processing_seconds: float | None = Field(
        description="Mean time from first pickup to DONE, retries included."
    )


# --- customers ---


class AccountType(StrEnum):
    CHECKING = "checking"
    SAVINGS = "savings"


class CustomerCreate(BaseModel):
    name: ShortText = Field(examples=["Asha Rao"])


class AccountCreate(BaseModel):
    type: AccountType = AccountType.CHECKING
    opening_balance: Balance = Field(default=Decimal("0.00"), examples=[2500])


class TransactionCreate(BaseModel):
    account_id: Identifier
    merchant: ShortText = Field(examples=["Amazon"])
    amount: Money = Field(examples=[129.99])


class Account(BaseModel):
    account_id: str
    type: AccountType
    balance: Decimal
    created_at: datetime


class Transaction(BaseModel):
    transaction_id: str
    account_id: str
    merchant: str
    amount: Decimal
    created_at: datetime


class Customer(BaseModel):
    customer_id: str
    name: str
    created_at: datetime
    accounts: list[Account] = Field(default_factory=list)
