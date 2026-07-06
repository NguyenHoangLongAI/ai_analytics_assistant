from typing import Optional

from pydantic import BaseModel


class ChatRequest(BaseModel):
    session_id: str = "default"
    message: str


class HealthResponse(BaseModel):
    status: str
    llm_backend: str
    llm_model: str
    db_path: str


class ResetRequest(BaseModel):
    session_id: str = "default"
