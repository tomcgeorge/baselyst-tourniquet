"""Claude provider (default).

Platforms:
  * ``anthropic`` - Claude API (default). Credentials: ``ant auth login`` or ANTHROPIC_API_KEY.
  * ``bedrock``   - Amazon Bedrock via the Mantle client. Needs ``aws_region``.
  * ``foundry``   - Microsoft Foundry (Azure). Needs ``resource`` and ANTHROPIC_FOUNDRY_API_KEY.
  * ``vertex``    - Google Cloud Vertex AI. Needs ``project_id`` and ``region``.

Defaults: Claude Opus 5.5, adaptive thinking, explicit effort, automatic prompt caching
(the system prompt and tool catalog are identical every turn), and, on the Claude API,
server-side refusal fallbacks (``fallbacks="default"``) so an occasional false-positive
safety decline on ops content is re-run instead of stalling an incident. Set
``fallbacks: false`` in config to turn that off.
"""

from __future__ import annotations

import json
import os
from typing import Any

from tourniquet.core.models import Usage
from tourniquet.llm.base import LLMRefusalError, LLMTurn, ToolCall, ToolResult, estimate_cost

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        effort: str = "high",
        platform: str = "anthropic",
        fallbacks: bool = True,
        max_tokens: int = 16000,
        aws_region: str | None = None,
        resource: str | None = None,
        project_id: str | None = None,
        region: str | None = None,
    ) -> None:
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover
            raise ImportError("Claude support needs: pip install 'baselyst-tourniquet[claude]'") from exc

        self.platform = platform
        self.effort = effort
        self.max_tokens = max_tokens
        self.fallbacks = fallbacks and platform == "anthropic"  # server-side fallbacks: Claude API only

        if platform == "anthropic":
            self.client = anthropic.Anthropic()
            self.model = model
        elif platform == "bedrock":
            self.client = anthropic.AnthropicBedrockMantle(aws_region=aws_region or os.environ.get("AWS_REGION"))
            self.model = model if model.startswith("anthropic.") else f"anthropic.{model}"
        elif platform == "foundry":
            self.client = anthropic.AnthropicFoundry(
                api_key=os.environ.get("ANTHROPIC_FOUNDRY_API_KEY"), resource=resource
            )
            self.model = model
        elif platform == "vertex":
            self.client = anthropic.AnthropicVertex(project_id=project_id, region=region or "global")
            self.model = model
        else:
            raise ValueError(f"unknown platform '{platform}'")

    def start(self, system: str, tools: list[dict[str, Any]]) -> AnthropicConversation:
        return AnthropicConversation(self, system, tools)


class AnthropicConversation:
    def __init__(self, provider: AnthropicProvider, system: str, tools: list[dict[str, Any]]) -> None:
        self.p = provider
        self.system = system
        # Our schemas are strict-compatible (all properties required, no extras).
        self.tools = [{**t, "strict": True} for t in tools]
        self.messages: list[dict[str, Any]] = []

    def _create(self) -> Any:
        kwargs: dict[str, Any] = {
            "model": self.p.model,
            "max_tokens": self.p.max_tokens,
            "system": self.system,
            "tools": self.tools,
            "messages": self.messages,
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": self.p.effort},
            "cache_control": {"type": "ephemeral"},
        }
        if self.p.fallbacks:
            return self.p.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
        return self.p.client.messages.create(**kwargs)

    def send(self, content: str | list[ToolResult]) -> LLMTurn:
        if isinstance(content, str):
            self.messages.append({"role": "user", "content": content})
        else:
            self.messages.append({
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": r.tool_use_id, "content": r.content, "is_error": r.is_error}
                    for r in content
                ],
            })

        usage = Usage()
        while True:
            resp = self._create()
            u = resp.usage
            usage.add(Usage(
                input_tokens=u.input_tokens,
                output_tokens=u.output_tokens,
                cost_usd=estimate_cost(
                    resp.model, u.input_tokens, u.output_tokens,
                    getattr(u, "cache_read_input_tokens", 0) or 0,
                    getattr(u, "cache_creation_input_tokens", 0) or 0,
                ),
                llm_calls=1,
            ))
            # Append the full content (thinking + tool_use blocks) unchanged.
            self.messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "pause_turn":
                continue
            break

        if resp.stop_reason == "refusal":
            details = getattr(resp, "stop_details", None)
            raise LLMRefusalError("model declined the request", getattr(details, "category", None))

        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [
            ToolCall(id=b.id, name=b.name, input=b.input if isinstance(b.input, dict) else json.loads(b.input))
            for b in resp.content
            if b.type == "tool_use"
        ]
        return LLMTurn(text=text, tool_calls=calls, stop_reason=resp.stop_reason, usage=usage)
