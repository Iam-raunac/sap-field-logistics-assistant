"""Configure cloud or local model-based tool routing."""
import os

from langchain_openai import ChatOpenAI


def configured_model() -> ChatOpenAI:
    provider = os.environ.get("LLM_PROVIDER", "openai")
    if provider == "ollama":
        return ChatOpenAI(
            model=os.environ.get("OLLAMA_MODEL", "qwen3:4b"),
            base_url="http://127.0.0.1:11434/v1",
            api_key="ollama",  # The local compatibility endpoint ignores this value.
            use_responses_api=False,
            temperature=0,
            timeout=180,
            max_retries=0,
        )
    if provider == "openai":
        return ChatOpenAI(
            model=os.environ["OPENAI_MODEL"],
            timeout=20,
            max_retries=0,
        )
    raise ValueError("LLM_PROVIDER must be openai or ollama.")
