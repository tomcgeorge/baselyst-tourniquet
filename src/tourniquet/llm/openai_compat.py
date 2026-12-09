"""OpenAI-compatible chat-completions provider for non-Claude models.

Use it to put local or self-hosted models (Ollama, vLLM, LiteLLM proxy) into the bench
next to Claude, e.g.:

    llm: {provider: openai_compat, base_url: http://localhost:11434/v1, model: qwen3:14b}

Uses plain httpx so no extra dependency is needed. Cost is reported as $0.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

from tourniquet.core.models import Usage
from tourniquet.llm.base import LLMTurn, ToolCall, ToolResult


class OpenAICompatProvider:
    name = "openai_compat"

    def __init__(self, model: str, base_url: str = "http://localhost:11434/v1",
                 api_key_env: str = "OPENAI_COMPAT_API_KEY", timeout: float = 300.0, max_tokens: int = 8000) -> None:
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = os.environ.get(api_key_env, "not-needed")
        self.timeout = timeout
        self.max_tokens = max_tokens

    def start(self, system: str, tools: list[dict[str, Any]]) -> OpenAICompatConversation:
        return OpenAICompatConversation(self, system, tools)


class OpenAICompatConversation:
    def __init__(self, p: OpenAICompatProvider, system: str, tools: list[dict[str, Any]]) -> None:
        self.p = p
        self.messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
        self.tools = [
            {"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["input_schema"]}}
            for t in tools
        ]

    def send(self, content: str | list[ToolResult]) -> LLMTurn:
        if isinstance(content, str):
            self.messages.append({"role": "user", "content": content})
        else:
            for r in content:
                self.messages.append({"role": "tool", "tool_call_id": r.tool_use_id, "content": r.content})

        resp = httpx.post(
            f"{self.p.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self.p.api_key}"},
            json={"model": self.p.model, "messages": self.messages, "tools": self.tools,
                  "max_tokens": self.p.max_tokens},
            timeout=self.p.timeout,
        )
        resp.raise_for_status()
        body = resp.json()
        msg = body["choices"][0]["message"]
        self.messages.append(msg)
        calls = []
        for tc in msg.get("tool_calls") or []:
            args = tc["function"].get("arguments") or "{}"
            try:
                parsed = json.loads(args) if isinstance(args, str) else args
            except json.JSONDecodeError:
                parsed = {}
            calls.append(ToolCall(id=tc["id"], name=tc["function"]["name"], input=parsed))
        u = body.get("usage") or {}
        return LLMTurn(
            text=msg.get("content") or "",
            tool_calls=calls,
            stop_reason="tool_use" if calls else "end_turn",
            usage=Usage(input_tokens=u.get("prompt_tokens", 0), output_tokens=u.get("completion_tokens", 0),
                        llm_calls=1),
        )
