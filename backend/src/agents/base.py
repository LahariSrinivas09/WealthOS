"""Base agent observability and runtime metrics tracking."""

import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List


@dataclass
class AgentMetrics:
    name: str
    responsibility: str
    invocations: int = 0
    successes: int = 0
    failures: int = 0
    total_latency_ms: float = 0.0
    last_status: str = "READY"
    last_run_at: datetime | None = None
    recent_decisions: List[Dict[str, Any]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record(self, latency_ms: float, success: bool = True, summary: Dict[str, Any] | None = None) -> None:
        with self._lock:
            self.invocations += 1
            if success:
                self.successes += 1
                self.last_status = "HEALTHY"
            else:
                self.failures += 1
                self.last_status = "ERROR"
            self.total_latency_ms += latency_ms
            self.last_run_at = datetime.now(timezone.utc)
            if summary is not None:
                self.recent_decisions.append(
                    {
                        "timestamp": self.last_run_at.isoformat(),
                        **summary,
                    }
                )
                if len(self.recent_decisions) > 25:
                    self.recent_decisions = self.recent_decisions[-25:]

    def to_dict(self) -> Dict[str, Any]:
        with self._lock:
            avg_ms = round(self.total_latency_ms / self.invocations, 3) if self.invocations else 0.0
            return {
                "name": self.name,
                "responsibility": self.responsibility,
                "status": self.last_status,
                "invocations": self.invocations,
                "successes": self.successes,
                "failures": self.failures,
                "avg_latency_ms": avg_ms,
                "last_run_at": self.last_run_at.isoformat() if self.last_run_at else None,
                "recent_decisions": list(reversed(self.recent_decisions[-8:])),
            }


class BaseAgent:
    """Common instrumentation wrapper for WealthOS agents."""

    def __init__(self, name: str, responsibility: str) -> None:
        self.metrics = AgentMetrics(name=name, responsibility=responsibility)

    def _timed_record(self, start_perf: float, success: bool = True, summary: Dict[str, Any] | None = None) -> None:
        elapsed_ms = (time.perf_counter() - start_perf) * 1000.0
        self.metrics.record(elapsed_ms, success=success, summary=summary)
