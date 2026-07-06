"""
orchestrator.py - Dieu phoi toan bo workflow multi-agent:

  supervisor_agent -> retriever_agent -> (generator_agent | other_agent | not_enough_info_agent)

Cung cap ca 2 API:
- run_turn_sync(session_id, question)  : tra ve dict day du (dung cho eval.py, CLI, test).
- astream_turn(session_id, question)   : async generator streaming tung token cau tra loi
                                          (dung cho FastAPI SSE endpoint).

Lich su hoi thoai va cohort duoc luu trong core.session_store, key theo session_id.
"""
import time
from typing import Any, AsyncIterator, Dict

from agents import generator_agent, not_enough_info_agent, other_agent, supervisor_agent
from agents.retriever_agent import handle as retriever_handle
from core.logging_utils import log_event
from core.session_store import session_store


def _run_pipeline(session_id: str, question: str) -> Dict[str, Any]:
    t0 = time.perf_counter()
    plan = supervisor_agent.build_plan(session_id, question)
    retrieval = retriever_handle(session_id, question, plan)
    latency_ms = (time.perf_counter() - t0) * 1000
    log_event({
        "stage": "orchestrator", "session_id": session_id, "route": retrieval["route"],
        "guardrail_blocked": retrieval.get("guardrail_blocked", False),
        "row_count": retrieval.get("row_count", 0), "latency_ms": latency_ms,
    })
    return retrieval


def run_turn_sync(session_id: str, question: str) -> Dict[str, Any]:
    """Chay het pipeline, tra ve toan bo metadata + cau tra loi (khong stream).
    Dung cho eval.py va cac noi khong can streaming."""
    session_store.add_turn(session_id, "user", question)
    retrieval = _run_pipeline(session_id, question)

    if retrieval["route"] == "GENERATE":
        answer = generator_agent.generate_answer_sync(question, retrieval)
    elif retrieval["route"] == "OTHER":
        answer = other_agent.respond(retrieval.get("reason", ""))
    else:
        answer = not_enough_info_agent.respond(retrieval.get("reason", ""))

    session_store.add_turn(session_id, "assistant", answer)
    retrieval["answer"] = answer
    return retrieval


async def astream_turn(session_id: str, question: str) -> AsyncIterator[str]:
    """Ban streaming cho FastAPI: yield tung chunk text cau tra loi."""
    session_store.add_turn(session_id, "user", question)
    retrieval = _run_pipeline(session_id, question)

    chunks = []
    if retrieval["route"] == "GENERATE":
        stream_fn = generator_agent.astream_answer(question, retrieval)
    elif retrieval["route"] == "OTHER":
        stream_fn = other_agent.astream(retrieval.get("reason", ""))
    else:
        stream_fn = not_enough_info_agent.astream(retrieval.get("reason", ""))

    async for chunk in stream_fn:
        chunks.append(chunk)
        yield chunk

    session_store.add_turn(session_id, "assistant", "".join(chunks))
