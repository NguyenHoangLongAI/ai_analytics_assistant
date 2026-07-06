"""
core/session_store.py - Luu tru phien lam viec trong bo nho (in-memory).

Moi session_id giu:
- history: danh sach cac luot hoi/dap gan nhat (dung de supervisor xu ly context).
- last_cohort: nhom thuc the (vi du: danh sach customer_id) duoc tra ve boi
  cau hoi xep hang/liet ke gan nhat, dung de cac cau hoi tiep noi ("cho nhom nay",
  "cac nuoc do") co the tai su dung dung ID thay vi LLM phai doan lai.

Day la in-memory store don gian, phu hop pham vi bai toan (single-process).
Neu can multi-process/production that, thay the bang Redis va giu nguyen interface.
"""
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from config.settings import settings


@dataclass
class Cohort:
    cohort_id: str
    key_columns: List[str]
    values: List[Dict[str, Any]]  # danh sach dict {col: value, ...} cho tung entity
    source_question: str
    created_at: float = field(default_factory=time.time)

    def as_id_list(self, column: str) -> List[Any]:
        return [v[column] for v in self.values if column in v]


@dataclass
class SessionState:
    session_id: str
    history: List[Dict[str, str]] = field(default_factory=list)
    last_cohort: Optional[Cohort] = None
    cohort_counter: int = 0


class SessionStore:
    def __init__(self):
        self._sessions: Dict[str, SessionState] = {}

    def get_or_create(self, session_id: str) -> SessionState:
        if session_id not in self._sessions:
            self._sessions[session_id] = SessionState(session_id=session_id)
        return self._sessions[session_id]

    def add_turn(self, session_id: str, role: str, content: str) -> None:
        state = self.get_or_create(session_id)
        state.history.append({"role": role, "content": content})
        max_msgs = settings.HISTORY_TURNS_KEPT * 2
        if len(state.history) > max_msgs:
            state.history = state.history[-max_msgs:]

    def get_history(self, session_id: str) -> List[Dict[str, str]]:
        return self.get_or_create(session_id).history

    def register_cohort(
        self, session_id: str, key_columns: List[str], values: List[Dict[str, Any]], source_question: str
    ) -> Cohort:
        state = self.get_or_create(session_id)
        state.cohort_counter += 1
        cohort = Cohort(
            cohort_id=f"cohort_{state.cohort_counter}",
            key_columns=key_columns,
            values=values,
            source_question=source_question,
        )
        state.last_cohort = cohort
        return cohort

    def get_last_cohort(self, session_id: str) -> Optional[Cohort]:
        return self.get_or_create(session_id).last_cohort

    def reset(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)


session_store = SessionStore()
