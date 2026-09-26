import asyncio
import json
import logging
from collections import OrderedDict, deque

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


class SessionHistory:
    """Last few turns per (customer, session), in memory, oldest sessions evicted first."""

    def __init__(self, max_turns: int = 5, max_sessions: int = 1000) -> None:
        self._max_messages = max_turns * 2
        self._max_sessions = max_sessions
        self._sessions: OrderedDict[tuple[str, str], deque[Message]] = OrderedDict()

    def get(self, key: tuple[str, str]) -> list[Message]:
        return list(self._sessions.get(key, ()))

    def add(self, key: tuple[str, str], *messages: Message) -> None:
        turns = self._sessions.setdefault(key, deque(maxlen=self._max_messages))
        turns.extend(messages)
        self._sessions.move_to_end(key)
        if len(self._sessions) > self._max_sessions:
            self._sessions.popitem(last=False)


class TriageService:
    def __init__(self, llm: LLMProvider, tools: BankTools, timeout: float) -> None:
        self._llm = llm
        self._tools = tools
        self._timeout = timeout
        self._history = SessionHistory()

    async def handle(self, req: ChatRequest) -> ChatResponse:
        key = (req.customer_id, req.session_id)
        user_msg = Message.user(req.message)
        messages = [Message.system(SYSTEM_PROMPT), *self._history.get(key), user_msg]

        tools_used: list[str] = []
        try:
            async with asyncio.timeout(self._timeout):
                result = await self._classify(messages, req.customer_id, tools_used)
        except (LLMError, TimeoutError) as exc:
            logger.warning("triage fallback (session=%s): %r", req.session_id, exc)
            return _respond(req, FALLBACK, tools_used, fallback=True)
        except Exception:
            logger.exception("unexpected triage error (session=%s)", req.session_id)
            return _respond(req, FALLBACK, tools_used, fallback=True)

        self._history.add(key, user_msg, Message.assistant(result.model_dump_json()))
        return _respond(req, result, tools_used, fallback=False)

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
            for call in reply.tool_calls:
                tools_used.append(call.name)
                result = self._tools.run(call, customer_id)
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
