import asyncio

from fastapi.testclient import TestClient

from app.chat.service import TriageService
from app.chat.store import ChatStore
from app.chat.tools import BankTools
from app.customers.store import CustomerStore
from app.db import Database
from app.llm.mock import MockLLMProvider
from app.main import create_app
from app.schemas import ChatRequest


def session(client, customer="cust_001", session_id="sess_1", **params):
    return client.get(
        f"/assistant/sessions/{session_id}", params={"customer_id": customer, **params}
    )


def test_transcript_and_context_survive_restart(settings):
    payload = {"customer_id": "cust_001", "session_id": "s1", "message": "Opening hours?"}
    with TestClient(create_app(settings, MockLLMProvider())) as first:
        reply = first.post("/assistant/chat", json=payload).json()
    llm = MockLLMProvider()
    with TestClient(create_app(settings, llm)) as restarted:
        saved = session(restarted, session_id="s1").json()
        assert saved["turns"][0]["reply"] == reply
        assert saved["turns"][0]["status"] == "COMPLETED"
        assert saved["session"]["turn_count"] == 1
        restarted.post("/assistant/chat", json={**payload, "message": "And on Sundays?"})
        assert [m.role for m in llm.calls[0].messages] == ["system", "user", "assistant", "user"]
        assert llm.calls[0].messages[1].content == "Opening hours?"


def test_sessions_and_transcripts_are_customer_scoped(client, chat):
    chat("Asha's question", session="shared", customer="asha")
    assert session(client, customer="ben", session_id="shared").status_code == 404
    chat("Ben's question", session="shared", customer="ben")
    for customer, question in [("asha", "Asha's question"), ("ben", "Ben's question")]:
        sessions = client.get("/assistant/sessions", params={"customer_id": customer}).json()
        assert len(sessions) == 1
        assert sessions[0]["title"] == question
        turns = session(client, customer, "shared").json()["turns"]
        assert [t["message"] for t in turns] == [question]


def test_keeps_full_transcript_but_replays_only_five_successful_turns(client, chat, llm):
    for i in range(8):
        chat(f"Question {i}")
    context = llm.calls[-1].messages
    assert len(context) == 12  # system + 5 pairs + current user
    assert context[1].content == "Question 2"
    assert len(session(client).json()["turns"]) == 8


def test_fallback_is_saved_but_excluded_from_model_context(client, chat, llm):
    llm.script("bad json", "still bad")
    fallback = chat("First question").json()
    assert fallback["fallback"] is True
    saved = session(client).json()["turns"][0]
    assert saved["reply"] == fallback
    assert saved["status"] == "COMPLETED"
    chat("Second question")
    assert [m.role for m in llm.calls[-1].messages] == ["system", "user"]


def test_turn_pagination_is_chronological_without_gaps(client, chat):
    for i in range(7):
        chat(f"Question {i}")
    latest = session(client, limit=3).json()
    assert [t["message"] for t in latest["turns"]] == [f"Question {i}" for i in (4, 5, 6)]
    assert latest["has_more"] is True
    previous = session(client, limit=3, before=latest["turns"][0]["turn_id"]).json()
    assert [t["message"] for t in previous["turns"]] == [f"Question {i}" for i in (1, 2, 3)]
    first = session(client, limit=3, before=previous["turns"][0]["turn_id"]).json()
    assert [t["message"] for t in first["turns"]] == ["Question 0"]
    assert first["has_more"] is False


def test_session_list_pagination_and_validation(client, chat):
    assert client.get("/assistant/sessions", params={"customer_id": "c"}).json() == []
    for i in range(3):
        chat(f"Question {i}", session=f"s{i}")
    params = {"customer_id": "cust_001", "limit": 2}
    first = client.get("/assistant/sessions", params=params).json()
    second = client.get("/assistant/sessions", params={**params, "offset": 2}).json()
    assert [s["session_id"] for s in first + second] == ["s2", "s1", "s0"]
    assert session(client, limit=101).status_code == 422
    assert session(client, before=0).status_code == 422
    assert client.get("/assistant/sessions").status_code == 422


def test_restart_marks_unfinished_turn_interrupted(settings):
    db = Database(settings.database_path)
    store = ChatStore(db)
    store.begin_turn(ChatRequest(customer_id="c", session_id="s", message="Hello"))
    db.close()
    with TestClient(create_app(settings, MockLLMProvider())) as client:
        saved = session(client, "c", "s").json()["turns"][0]
        assert saved["message"] == "Hello"
        assert saved["status"] == "INTERRUPTED"
        assert saved["reply"] is None
        assert saved["finished_at"] is not None


async def test_same_session_turns_serialize_but_other_sessions_overlap():
    class Probe(MockLLMProvider):
        active = 0
        peak = 0

        async def complete(self, *args, **kwargs):
            self.active += 1
            self.peak = max(self.peak, self.active)
            try:
                return await super().complete(*args, **kwargs)
            finally:
                self.active -= 1

    db = Database(":memory:")
    tools = BankTools(CustomerStore(db))
    llm = Probe(latency=0.02)
    service = TriageService(llm, tools, ChatStore(db), timeout=1)
    req = ChatRequest(customer_id="c", session_id="s", message="First question")
    try:
        await asyncio.gather(
            service.handle(req),
            service.handle(req.model_copy(update={"message": "Second question"})),
        )
        assert llm.peak == 1
        assert llm.calls[1].messages[1].content == "First question"
        assert len(llm.calls[1].messages) == 4
        await asyncio.gather(
            service.handle(req.model_copy(update={"session_id": "a"})),
            service.handle(req.model_copy(update={"session_id": "b"})),
        )
        assert llm.peak == 2
        assert len(service._locks) == 0
    finally:
        await tools.aclose()
        db.close()


async def test_cancelled_chat_keeps_user_message():
    started = asyncio.Event()

    class WaitingProvider(MockLLMProvider):
        async def complete(self, *args, **kwargs):
            started.set()
            return await super().complete(*args, **kwargs)

    db = Database(":memory:")
    history = ChatStore(db)
    tools = BankTools(CustomerStore(db))
    llm = WaitingProvider(latency=10)
    service = TriageService(llm, tools, history, timeout=20)
    req = ChatRequest(customer_id="c", session_id="s", message="Hello")
    task = asyncio.create_task(service.handle(req))
    try:
        await asyncio.wait_for(started.wait(), timeout=1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        saved = history.get_session("c", "s", 50)
        assert saved.turns[0].status == "INTERRUPTED"
        assert saved.turns[0].message == "Hello"
        assert history.context("c", "s") == []
    finally:
        await tools.aclose()
        db.close()
