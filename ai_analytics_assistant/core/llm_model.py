"""
core/llm_model.py - Wrapper goi model LLM chay tren Ollama (mac dinh: gpt-oss:20b).

Cung cap:
- invoke(prompt) -> str            : goi dong bo, khong stream (dung cho supervisor/retriever
                                      sinh JSON plan / SQL - can toan bo output truoc khi parse).
- stream(prompt) -> Iterator[str]  : goi dong bo co stream (dung cho generator_agent tra loi
                                      nguoi dung qua CLI/script).
- astream(prompt) -> AsyncIterator[str] : ban async cho FastAPI streaming endpoint.

Yeu cau: Ollama dang chay va da pull model (`ollama pull gpt-oss:20b`; `ollama serve`).
"""
import json
import logging
from typing import AsyncIterator, Iterator

import httpx

from config.settings import settings

logger = logging.getLogger(__name__)


class OllamaLLM:
    def __init__(self):
        self.base_url = settings.OLLAMA_URL
        self.model = settings.LLM_MODEL
        self.temperature = settings.LLM_TEMPERATURE
        self.timeout = settings.LLM_TIMEOUT_S

    def invoke(self, prompt: str) -> str:
        """Goi khong stream, tra ve toan bo text. Dung cho cac buoc can JSON hoan chinh."""
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": self.temperature},
        }
        try:
            resp = httpx.post(url, json=payload, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
            return data.get("response", "")
        except Exception as e:
            logger.error(f"[OllamaLLM.invoke] error calling Ollama at {self.base_url}: {e}")
            raise RuntimeError(
                f"Khong the ket noi Ollama tai {self.base_url} (model={self.model}). "
                f"Hay chac chan da chay `ollama serve` va `ollama pull {self.model}`. Chi tiet: {e}"
            ) from e

    def stream(self, prompt: str) -> Iterator[str]:
        """Goi co stream (sync generator), yield tung chunk text."""
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": True,
            "options": {"temperature": self.temperature},
        }
        try:
            with httpx.stream("POST", url, json=payload, timeout=self.timeout) as resp:
                resp.raise_for_status()
                for line in resp.iter_lines():
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    chunk = data.get("response", "")
                    if chunk:
                        yield chunk
                    if data.get("done"):
                        break
        except Exception as e:
            logger.error(f"[OllamaLLM.stream] error: {e}")
            yield f"\n[Loi ket noi Ollama: {e}]"

    async def astream(self, prompt: str) -> AsyncIterator[str]:
        """Ban async cua stream(), dung trong FastAPI streaming endpoint."""
        url = f"{self.base_url}/api/generate"
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": True,
            "options": {"temperature": self.temperature},
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream("POST", url, json=payload) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line:
                            continue
                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        chunk = data.get("response", "")
                        if chunk:
                            yield chunk
                        if data.get("done"):
                            break
        except Exception as e:
            logger.error(f"[OllamaLLM.astream] error: {e}")
            yield f"\n[Loi ket noi Ollama: {e}]"


llm = OllamaLLM()
