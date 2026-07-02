"""Per-invocation token accounting.

A single ``UsageTracker`` callback handler is attached to a graph ``invoke``
call. It catches every LLM response across all nodes and the RAG subgraph
(LangChain fans the callback down into nested runs automatically), sums the
token usage, and exposes per-call and total figures.

Groq returns usage on each ``ChatGroq`` response. LangChain normalises it onto
``LLMResult.llm_output['token_usage']`` (and per-generation
``usage_metadata``); we read whichever is present so this keeps working if the
provider changes.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from langchain_core.callbacks import BaseCallbackHandler

log = logging.getLogger("TOKENS")


@dataclass
class CallUsage:
    model: str
    prompt: int
    completion: int

    @property
    def total(self) -> int:
        return self.prompt + self.completion


class UsageTracker(BaseCallbackHandler):
    """Accumulates token usage for one graph invocation.

    Pass a fresh instance per request via ``config={"callbacks": [tracker]}``.

    Not a dataclass: LangGraph stores callback handlers in a ``set`` when it
    merges the config into nested subgraphs (e.g. RAG), so the handler must be
    hashable by identity — which the default ``object`` ``__hash__`` provides.
    """

    def __init__(self) -> None:
        self.calls: list[CallUsage] = []

    # --- callback hook ----------------------------------------------------
    def on_llm_end(self, response, **kwargs) -> None:  # noqa: ANN001
        prompt, completion = self._extract_usage(response)
        if prompt == 0 and completion == 0:
            return
        model = (response.llm_output or {}).get("model_name", "?") if response.llm_output else "?"
        self.calls.append(CallUsage(model=model, prompt=prompt, completion=completion))

    @staticmethod
    def _extract_usage(response) -> tuple[int, int]:  # noqa: ANN001
        # Preferred: aggregated usage on llm_output (Groq/OpenAI style).
        out = response.llm_output or {}
        usage = out.get("token_usage") or out.get("usage") or {}
        if usage:
            return (
                int(usage.get("prompt_tokens", 0)),
                int(usage.get("completion_tokens", 0)),
            )
        # Fallback: per-generation usage_metadata.
        prompt = completion = 0
        for gen_list in response.generations:
            for gen in gen_list:
                meta = getattr(getattr(gen, "message", None), "usage_metadata", None)
                if meta:
                    prompt += int(meta.get("input_tokens", 0))
                    completion += int(meta.get("output_tokens", 0))
        return prompt, completion

    # --- summary ----------------------------------------------------------
    @property
    def call_count(self) -> int:
        return len(self.calls)

    @property
    def prompt_tokens(self) -> int:
        return sum(c.prompt for c in self.calls)

    @property
    def completion_tokens(self) -> int:
        return sum(c.completion for c in self.calls)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def summary(self) -> dict:
        per_model: dict[str, dict] = {}
        for c in self.calls:
            m = per_model.setdefault(c.model, {"calls": 0, "prompt": 0, "completion": 0})
            m["calls"] += 1
            m["prompt"] += c.prompt
            m["completion"] += c.completion
        return {
            "llm_calls": self.call_count,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "per_model": per_model,
        }

    def log_summary(self, thread_id: str) -> None:
        log.info(
            "USAGE thread=%s llm_calls=%d prompt=%d completion=%d total=%d per_model=%s",
            thread_id,
            self.call_count,
            self.prompt_tokens,
            self.completion_tokens,
            self.total_tokens,
            {m: f"{v['calls']}x:{v['prompt']}+{v['completion']}" for m, v in self.summary()["per_model"].items()},
        )
