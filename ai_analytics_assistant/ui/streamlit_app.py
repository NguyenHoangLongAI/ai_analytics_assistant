"""
ui/streamlit_app.py - Giao dien chat don gian de test Trustworthy Analytics Assistant.

Chay:
    streamlit run ui/streamlit_app.py

Yeu cau API dang chay (mac dinh http://localhost:8000), khoi dong bang:
    uvicorn api.main:app --reload --port 8000
"""
import json
import uuid

import requests
import streamlit as st

st.set_page_config(page_title="Trustworthy Analytics Assistant", page_icon="📊", layout="centered")

API_URL = st.sidebar.text_input("API URL", value="http://localhost:8000")

if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())
if "messages" not in st.session_state:
    st.session_state.messages = []

st.sidebar.markdown(f"**Session ID:** `{st.session_state.session_id[:8]}...`")
if st.sidebar.button("🔄 New session / Reset"):
    try:
        requests.post(f"{API_URL}/reset", json={"session_id": st.session_state.session_id}, timeout=5)
    except Exception:
        pass
    st.session_state.session_id = str(uuid.uuid4())
    st.session_state.messages = []
    st.rerun()

try:
    health = requests.get(f"{API_URL}/health", timeout=5).json()
    st.sidebar.success(f"Backend: {health['llm_backend']} | Model: {health['llm_model']}")
except Exception as e:
    st.sidebar.error(f"Khong ket noi duoc API: {e}")

st.title("📊 Trustworthy Analytics Assistant")
st.caption(
    "Tro ly phan tich du lieu ban hang (khach hang / san pham / giao dich). "
    "Ho tro cau hoi tiep noi ('cho nhom nay', 'those countries', ...) va guardrails an toan."
)

with st.sidebar.expander("Vi du cau hoi (golden set)"):
    st.markdown(
        "- Which customers spent the most in January 2026? Show top 10.\n"
        "- For them, break down the January 2026 spend by product category.\n"
        "- Show the transactions for the top customer from January 2026.\n"
        "- Which product categories had the highest revenue in Q1 2026?\n"
        "- Which sales channel had the highest average order value in February 2026?\n"
        "- List the top 5 countries by total revenue in March 2026.\n"
        "- For those countries, show revenue split by customer tier in March 2026.\n"
    )

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("meta"):
            with st.expander("Query plan (debug)"):
                st.json(msg["meta"])

question = st.chat_input("Nhập câu hỏi về dữ liệu bán hàng...")

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        placeholder = st.empty()
        meta_holder = {}
        full_text = ""
        try:
            with requests.post(
                f"{API_URL}/chat",
                json={"session_id": st.session_state.session_id, "message": question},
                stream=True,
                timeout=180,
            ) as resp:
                for line in resp.iter_lines(decode_unicode=True):
                    if not line or not line.startswith("data: "):
                        continue
                    payload = json.loads(line[len("data: "):])
                    if payload["type"] == "meta":
                        meta_holder = payload
                    elif payload["type"] == "token":
                        full_text += payload["content"]
                        placeholder.markdown(full_text + "▌")
                    elif payload["type"] == "done":
                        placeholder.markdown(full_text)
        except Exception as e:
            full_text = f"Lỗi khi gọi API: {e}"
            placeholder.markdown(full_text)

        if meta_holder:
            with st.expander("Query plan (debug)"):
                st.json(meta_holder)

    st.session_state.messages.append({"role": "assistant", "content": full_text, "meta": meta_holder})
