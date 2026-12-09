"""LLM providers. Claude is the default; any provider implementing ``LLMProvider`` plugs in."""

from tourniquet.llm.base import (
    Conversation,
    LLMProvider,
    LLMRefusalError,
    LLMTurn,
    ToolCall,
    ToolResult,
    estimate_cost,
)

__all__ = [
    "Conversation",
    "LLMProvider",
    "LLMRefusalError",
    "LLMTurn",
    "ToolCall",
    "ToolResult",
    "estimate_cost",
]


def build_provider(cfg: dict) -> LLMProvider:
    """Factory used by config: ``llm: {provider: anthropic|openai_compat|scripted, ...}``."""
    kind = cfg.get("provider", "anthropic")
    opts = {k: v for k, v in cfg.items() if k != "provider"}
    if kind == "anthropic":
        from tourniquet.llm.anthropic import AnthropicProvider

        return AnthropicProvider(**opts)
    if kind == "openai_compat":
        from tourniquet.llm.openai_compat import OpenAICompatProvider

        return OpenAICompatProvider(**opts)
    if kind == "scripted":
        from tourniquet.llm.scripted import ScriptedProvider

        return ScriptedProvider(**opts)
    raise ValueError(f"unknown llm provider '{kind}'")
