"""Runtime tracing: one JSON line per hop, plus a readable ReAct console view."""

import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path

KINDS = {
    "thought", "llm_request", "llm_response", "tool_call", "mcp_request", "mcp_response",
    "tool_exec", "observation", "draft", "reflection", "guardrail", "final",
}
CONSOLE_LABELS = {
    "thought": "Thought",
    "tool_call": "Action",
    "observation": "Observation",
    "draft": "Draft",
    "reflection": "Reflection",
    "final": "Final Answer",
}
TRACE_DIR = Path(__file__).resolve().parents[2] / "traces"


class Tracer:
    def __init__(self, run_id: str | None = None, enabled: bool | None = None,
                 trace_dir: Path | None = None):
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        self.run_id = run_id or f"{stamp}-{uuid.uuid4().hex[:6]}"
        self.enabled = os.environ.get("TRACE") == "1" if enabled is None else enabled
        self.path = (trace_dir or TRACE_DIR) / f"{self.run_id}.jsonl"
        self.step = 0

    def next_step(self) -> None:
        self.step += 1

    def event(self, kind: str, actor: str, target: str, payload=None,
              duration_ms: float | None = None) -> None:
        if kind not in KINDS:
            raise ValueError(f"unknown trace kind: {kind}")
        if not self.enabled:
            return
        record = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "run_id": self.run_id,
            "step": self.step,
            "kind": kind,
            "actor": actor,
            "target": target,
            "payload": payload,
            "duration_ms": duration_ms,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
        if kind in CONSOLE_LABELS:
            print(f"{CONSOLE_LABELS[kind]}: {_text(payload)}")


def load_events(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _text(payload) -> str:
    return payload if isinstance(payload, str) else json.dumps(payload)
