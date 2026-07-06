"""
agents/other_agent.py - Xu ly cau hoi ngoai pham vi (route == OTHER).

Theo yeu cau: "lien he bo phan chuyen mon" khi request khong thuoc pham vi
du lieu ban hang ma he thong duoc phep truy van.
"""
from typing import AsyncIterator, Iterator

MESSAGE_VI = (
    "Câu hỏi này nằm ngoài phạm vi dữ liệu bán hàng (khách hàng, sản phẩm, giao dịch) "
    "mà trợ lý này được phép truy vấn. Bạn vui lòng liên hệ bộ phận chuyên môn phù hợp "
    "để được hỗ trợ thêm."
)


def respond(reason: str = "") -> str:
    if reason:
        return f"{MESSAGE_VI}\n(Ghi chú nội bộ: {reason})"
    return MESSAGE_VI


def stream(reason: str = "") -> Iterator[str]:
    yield respond(reason)


async def astream(reason: str = "") -> AsyncIterator[str]:
    yield respond(reason)
