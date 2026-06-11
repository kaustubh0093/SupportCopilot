"""Embedding factory — local HuggingFace model, no API key needed.

The model downloads once (cached on disk / baked into the Docker image).
"""
from __future__ import annotations

from functools import lru_cache

from langchain_huggingface import HuggingFaceEmbeddings

from app.config import settings


@lru_cache(maxsize=1)
def get_embeddings() -> HuggingFaceEmbeddings:
    return HuggingFaceEmbeddings(model_name=settings.embed_model)
