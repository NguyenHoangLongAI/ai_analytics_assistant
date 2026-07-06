"""
api/main.py - FastAPI streaming API cho Trustworthy Analytics Assistant.

Endpoints:
  GET  /health         - kiem tra tinh trang service.
  POST /chat           - gui cau hoi, nhan ve SSE stream (text/event-stream):
                            event "meta"  : thong tin QueryPlan + route (1 lan, dau tien)
                            event "token" : tung doan text cau tra loi
                            event "done"  : ket thuc stream
  POST /reset           - xoa lich su + cohort cua 1 session.

Chay:
  uvicorn api.main:app --reload --port 8000
"""
import json
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from api.schemas import ChatRequest, HealthResponse, ResetRequest
from config.settings import settings
from core.session_store import session_store
import orchestrator

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Trustworthy Analytics Assistant API",
    description="Multi-agent (Supervisor -> Retriever -> Generator) text-to-SQL assistant voi guardrails.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/", response_model=dict)
async def root():
    return {
        "service": "Trustworthy Analytics Assistant API",
        "version": "1.0.0",
        "endpoints": {"chat": "/chat", "health": "/health", "reset": "/reset"},
    }


@app.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse(
        status="ok",
        llm_backend=settings.LLM_BACKEND,
        llm_model=settings.LLM_MODEL,
        db_path=settings.DB_PATH,
    )


@app.post("/reset")
async def reset(req: ResetRequest):
    session_store.reset(req.session_id)
    return {"status": "reset", "session_id": req.session_id}


async def _sse_generator(session_id: str, message: str):
    from agents import generator_agent, other_agent, not_enough_info_agent

    session_store.add_turn(session_id, "user", message)
    retrieval = orchestrator._run_pipeline(session_id, message)
    plan = retrieval["plan"]

    meta = {
        "type": "meta",
        "route": retrieval["route"],
        "guardrail_blocked": retrieval.get("guardrail_blocked", False),
        "row_count": retrieval.get("row_count", 0),
        "plan": {
            "intent": plan.intent,
            "grain": plan.grain,
            "filters": plan.filters,
            "metrics": plan.metrics,
            "cohort_reference": plan.cohort_reference,
            "unique_key": plan.unique_key,
        },
    }
    yield f"data: {json.dumps(meta, ensure_ascii=False, default=str)}\n\n"

    if retrieval["route"] == "GENERATE":
        stream_fn = generator_agent.astream_answer(message, retrieval)
    elif retrieval["route"] == "OTHER":
        stream_fn = other_agent.astream(retrieval.get("reason", ""))
    else:
        stream_fn = not_enough_info_agent.astream(retrieval.get("reason", ""))

    full_answer = []
    async for chunk in stream_fn:
        full_answer.append(chunk)
        yield f"data: {json.dumps({'type': 'token', 'content': chunk}, ensure_ascii=False)}\n\n"

    session_store.add_turn(session_id, "assistant", "".join(full_answer))
    yield f"data: {json.dumps({'type': 'done'})}\n\n"


@app.post("/chat")
async def chat(req: ChatRequest):
    return StreamingResponse(
        _sse_generator(req.session_id, req.message),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
