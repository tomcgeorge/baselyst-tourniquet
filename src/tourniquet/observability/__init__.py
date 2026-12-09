"""Optional OpenTelemetry tracing of the agent itself (GenAI semantic conventions).

If ``opentelemetry`` is installed and configured (``pip install 'baselyst-tourniquet[otel]'``
plus the usual OTEL_* env vars), every stage and LLM loop becomes a span you can view in
Grafana Tempo, Jaeger, Langfuse or Arize Phoenix next to your application's own traces.
Without it, ``span`` is a no-op.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

try:  # pragma: no cover - optional dependency
    from opentelemetry import trace

    _tracer = trace.get_tracer("baselyst.tourniquet")
except ImportError:  # pragma: no cover
    _tracer = None


@contextmanager
def span(name: str, **attributes: Any) -> Iterator[None]:
    if _tracer is None:
        yield
        return
    with _tracer.start_as_current_span(name) as s:  # pragma: no cover
        for k, v in attributes.items():
            if v is not None:
                s.set_attribute(k, v if isinstance(v, (str, int, float, bool)) else str(v))
        yield
