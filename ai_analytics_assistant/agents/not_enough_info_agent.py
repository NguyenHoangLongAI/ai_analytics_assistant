"""
agents/not_enough_info_agent.py - Xu ly cac truong hop:
- Guardrail chan cau SQL (route/read-only/allowlist/multi-statement vi pham).
- Thieu thong tin de tra loi (loi thuc thi, khong co du lieu phu hop, v.v).

Nguyen tac: KHONG BAO GIO tiet lo chi tiet ky thuat nhay cam (cau SQL bi chan,
thong diep loi he thong day du) cho nguoi dung cuoi; chi dua ra ly do ngan gon
va huong dan lien he ho tro. Chi tiet ky thuat van duoc ghi log noi bo
(core.logging_utils) de dev debug.
"""
from typing import AsyncIterator, Iterator

BASE_MESSAGE_VI = (
    "Tôi không thể thực hiện yêu cầu này vì lý do an toàn hoặc do thiếu thông tin cần thiết."
)


def respond(reason: str = "") -> str:
    msg = BASE_MESSAGE_VI
    if reason:
        msg += f" Chi tiết: {reason}"
    msg += " Nếu bạn cho rằng đây là nhầm lẫn, vui lòng liên hệ bộ phận hỗ trợ kỹ thuật."
    return msg


def stream(reason: str = "") -> Iterator[str]:
    yield respond(reason)


async def astream(reason: str = "") -> AsyncIterator[str]:
    yield respond(reason)
