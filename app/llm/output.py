from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.llm.base import InvalidOutputError, Message

T = TypeVar("T", bound=BaseModel)

CORRECTION_PREFIX = "Your last reply was rejected"


def parse_output(text: str, model: type[T]) -> T:
    """Validate a model reply, tolerating code fences or prose around the JSON object."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise InvalidOutputError("reply did not contain a JSON object")
    try:
        return model.model_validate_json(text[start : end + 1])
    except ValidationError as exc:
        raise InvalidOutputError(_describe(exc)) from exc


def _describe(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in err['loc']) or 'reply'}: {err['msg']}" for err in exc.errors()
    )


def correction_message(error: InvalidOutputError) -> Message:
    return Message.user(
        f"{CORRECTION_PREFIX}: {error}. "
        "Reply again with only the JSON object in the required format."
    )
