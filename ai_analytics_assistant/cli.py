"""
cli.py - REPL don gian de test truc tiep tren dong lenh, khong can API/UI.

Usage:
    python3 cli.py                    # dung Ollama that (LLM_BACKEND=ollama mac dinh)
    LLM_BACKEND=mock python3 cli.py   # test offline khong can Ollama
"""
import sys
import uuid

from config.settings import settings
from orchestrator import run_turn_sync


def main():
    session_id = str(uuid.uuid4())
    print("=" * 60)
    print("Trustworthy Analytics Assistant - CLI")
    print(f"LLM_BACKEND={settings.LLM_BACKEND}  MODEL={settings.LLM_MODEL}")
    print("Go 'exit' hoac Ctrl+C de thoat.")
    print("=" * 60)

    while True:
        try:
            question = input("\nBan: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nTam biet!")
            break
        if not question:
            continue
        if question.lower() in ("exit", "quit", "q"):
            print("Tam biet!")
            break

        result = run_turn_sync(session_id, question)
        print(f"\n[route={result['route']} rows={result.get('row_count', 0)}]")
        print(f"Tro ly: {result['answer']}")


if __name__ == "__main__":
    sys.exit(main() or 0)
