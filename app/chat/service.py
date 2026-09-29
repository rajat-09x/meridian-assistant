import asyncio
import json
import logging
from weakref import WeakValueDictionary

from app.chat.store import ChatStore
from app.chat.tools import BankTools
from app.llm.base import InvalidOutputError, LLMError, LLMProvider, Message
from app.llm.output import correction_message, parse_output
from app.schemas import ChatRequest, ChatResponse, Intent, TriageResult

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
You are the triage assistant for Meridian Bank's digital banking app.
Classify the customer's latest message into exactly one intent:
- BALANCE_INQUIRY: account balance or available funds
- DISPUTE_INITIATION: wants to dispute a transaction (unauthorized, duplicate, not received)
- FEE_INQUIRY: questions about fees or charges
- GENERAL_FAQ: any other banking question
- ESCALATE_HUMAN: asks for a person, is upset, or the matter is sensitive (e.g. fraud in progress)

Tools can look up the customer's balances, recent transactions and the fee schedule.
Use them when the answer depends on that data, and never make up amounts.

When you are done, reply with only a JSON object and no other text:
{"intent": "<INTENT>", "confidence_score": <0.0-1.0>, "suggested_action": "<one sentence>"}
suggested_action is the next step for the assistant, or the answer to give the customer.
"""

MAX_TOOL_ROUNDS = 3

FALLBACK = TriageResult(
    intent=Intent.GENERAL_FAQ,
    confidence_score=0.0,
    suggested_action="Show general help topics and ask the customer to rephrase their question.",
)


class TriageService:
    def __init__(
        self, llm: LLMProvider, tools: BankTools, history: ChatStore, timeout: float
    ) -> None:
        self._llm = llm
        self._tools = tools
        self._timeout = timeout
        self._history = history
        # Serialize turns within a session; unrelated sessions can still run concurrently.
        # Weak references release idle locks instead of retaining every session forever.
        self._locks: WeakValueDictionary[tuple[str, str], asyncio.Lock] = WeakValueDictionary()

    async def handle(self, req: ChatRequest) -> ChatResponse:
        key = (req.customer_id, req.session_id)
        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:
            return await self._handle_turn(req)

    async def _handle_turn(self, req: ChatRequest) -> ChatResponse:
        user_msg = Message.user(req.message)
        messages = [
            Message.system(SYSTEM_PROMPT),
            *self._history.context(req.customer_id, req.session_id),
            user_msg,
        ]
        turn_id = self._history.begin_turn(req)

        tools_used: list[str] = []
        fallback = False
        try:
            async with asyncio.timeout(self._timeout):
                result = await self._classify(messages, req.customer_id, tools_used)
        except (LLMError, TimeoutError) as exc:
            logger.warning("triage fallback (session=%s): %r", req.session_id, exc)
            result, fallback = FALLBACK, True
        except asyncio.CancelledError:
            self._history.finish_turn(turn_id, None)
            raise
        except Exception:
            logger.exception("unexpected triage error (session=%s)", req.session_id)
            result, fallback = FALLBACK, True

        response = _respond(req, result, tools_used, fallback=fallback)
        self._history.finish_turn(turn_id, response)
        return response

    async def _classify(
        self, messages: list[Message], customer_id: str, tools_used: list[str]
    ) -> TriageResult:
        reply = await self._llm.complete(
            messages, tools=self._tools.specs, output_schema=TriageResult
        )
        for _ in range(MAX_TOOL_ROUNDS):
            if not reply.tool_calls:
                break
            messages = [*messages, Message.assistant(reply.content, reply.tool_calls, reply.raw)]
            tools_used.extend(call.name for call in reply.tool_calls)
            results = await self._tools.run_many(reply.tool_calls, customer_id)
            for call, result in zip(reply.tool_calls, results, strict=True):
                messages.append(Message.tool(call.id, json.dumps(result)))
            reply = await self._llm.complete(
                messages, tools=self._tools.specs, output_schema=TriageResult
            )

        try:
            return parse_output(reply.content, TriageResult)
        except InvalidOutputError as exc:
            logger.info("invalid triage output, retrying once: %s", exc)
            rejected = [Message.assistant(reply.content)] if reply.content else []
            messages = [*messages, *rejected, correction_message(exc)]

        # tool_choice="none": the model has to answer now instead of calling more tools.
        reply = await self._llm.complete(
            messages, tools=self._tools.specs, tool_choice="none", output_schema=TriageResult
        )
        return parse_output(reply.content, TriageResult)


def _respond(
    req: ChatRequest, result: TriageResult, tools_used: list[str], *, fallback: bool
) -> ChatResponse:
    return ChatResponse(
        session_id=req.session_id, **result.model_dump(), tools_used=tools_used, fallback=fallback
    )
