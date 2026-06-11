"""LLM factories. Two tiers:

- strong : reasoning, routing, grading, agents  (default: openai/gpt-oss-120b on Groq)
- fast   : cheap transforms, classification      (default: openai/gpt-oss-20b on Groq)

All models are served via Groq's API regardless of the model name prefix.
The "openai/" prefix in model names like "openai/gpt-oss-120b" is just Groq's
namespace for OpenAI open-weight models — it does NOT mean the OpenAI API.

Cached so we don't re-instantiate clients on every node call.
"""
from __future__ import annotations

from functools import lru_cache

from langchain_groq import ChatGroq

from app.config import settings


@lru_cache(maxsize=8)
def get_llm(tier: str = "strong", temperature: float = 0.0) -> ChatGroq:
    if not settings.groq_api_key:
        raise RuntimeError(
            "GROQ_API_KEY is not set. Copy .env.example to .env and add your key."
        )
    model = settings.model_strong if tier == "strong" else settings.model_fast
    return ChatGroq(model=model, temperature=temperature, api_key=settings.groq_api_key)
