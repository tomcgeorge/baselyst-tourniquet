"""`tourniquet.yaml`: one file describes a deployment of the loop."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field


class LLMConfig(BaseModel):
    provider: Literal["anthropic", "openai_compat", "scripted"] = "anthropic"
    model: str = "claude-opus-5-5"
    effort: str = "high"
    platform: Literal["anthropic", "bedrock", "foundry", "vertex"] = "anthropic"
    fallbacks: bool = True
    options: dict[str, Any] = Field(default_factory=dict)  # aws_region, resource, project_id, base_url...

    def provider_kwargs(self) -> dict[str, Any]:
        if self.provider == "anthropic":
            return {"provider": "anthropic", "model": self.model, "effort": self.effort,
                    "platform": self.platform, "fallbacks": self.fallbacks, **self.options}
        return {"provider": self.provider, "model": self.model, **self.options}


class PolicyConfig(BaseModel):
    engine: Literal["builtin", "opa"] = "builtin"
    path: str = "policies/default.yaml"
    opa_url: str | None = None


class ApprovalConfig(BaseModel):
    channel: Literal["cli", "inbox", "slack", "auto-deny", "auto-approve"] = "cli"
    timeout_s: float = 900
    slack_channel: str | None = None


class VerifierConfig(BaseModel):
    probe: Literal["prometheus", "sim"] = "prometheus"
    prometheus_url: str = "http://localhost:9090"
    # Map backend-neutral metric names used in runbooks to PromQL. `{service}` is substituted.
    metric_queries: dict[str, str] = Field(default_factory=lambda: {
        "error_rate": 'sum(rate(http_server_requests_total{service="{service}",code=~"5.."}[5m])) / '
                      'sum(rate(http_server_requests_total{service="{service}"}[5m]))',
        "latency_p99_ms": 'histogram_quantile(0.99, sum by (le) (rate(http_server_duration_milliseconds_bucket'
                          '{service="{service}"}[5m])))',
        "cpu_pct": 'avg(rate(container_cpu_usage_seconds_total{container="{service}"}[5m])) * 100',
        "memory_pct": 'avg(container_memory_working_set_bytes{container="{service}"} / '
                      'container_spec_memory_limit_bytes{container="{service}"}) * 100',
    })


class Toolset(BaseModel):
    kind: Literal["prometheus", "loki", "kubernetes", "aws", "azure", "github", "mcp"]
    options: dict[str, Any] = Field(default_factory=dict)


class TourniquetConfig(BaseModel):
    project: str = "my-platform"
    environment: str = "production"
    identity: str = "tourniquet-agent"
    max_autonomy: int = 2
    state_dir: str = ".tourniquet"
    runbooks_dir: str = "runbooks"
    llm: LLMConfig = Field(default_factory=LLMConfig)
    policy: PolicyConfig = Field(default_factory=PolicyConfig)
    approvals: ApprovalConfig = Field(default_factory=ApprovalConfig)
    verifier: VerifierConfig = Field(default_factory=VerifierConfig)
    toolsets: list[Toolset] = Field(default_factory=list)
    action_packs: list[Literal["kubernetes", "aws"]] = Field(default_factory=list)


def load_config(path: str | Path = "tourniquet.yaml") -> TourniquetConfig:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"{p} not found. Run `tourniquet init` to create one.")
    cfg = TourniquetConfig(**(yaml.safe_load(p.read_text(encoding="utf-8")) or {}))
    base = p.resolve().parent  # resolve relative paths against the config file's folder
    for attr in ("state_dir", "runbooks_dir"):
        v = Path(getattr(cfg, attr))
        if not v.is_absolute():
            setattr(cfg, attr, str(base / v))
    pp = Path(cfg.policy.path)
    if not pp.is_absolute():
        cfg.policy.path = str(base / pp)
    return cfg
