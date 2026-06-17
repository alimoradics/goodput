"""Run metrics accumulation and reporting (brief §26).

:class:`MetricsAccumulator` is updated incrementally as logical requests
terminate (bounded memory: it keeps counters and streaming histograms, never the
full result list). :class:`Report` is the immutable summary produced at the end
of a run, strictly separating logical-request counts from attempt counts
(brief §1, §26).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .control.base import Decision
from .models import ErrorClass, LogicalResult, Outcome
from .stats import LogHistogram, RollingWindow


@dataclass
class MetricsAccumulator:
    """Incrementally accumulates run metrics in bounded memory."""

    started_at: float = 0.0
    stopped_at: float | None = None

    # Logical-request counters (distinct from attempts!).
    planned: int = 0
    generated: int = 0
    admitted: int = 0
    completed: int = 0
    successful: int = 0
    failed: int = 0
    throttled: int = 0
    cancelled: int = 0
    expired: int = 0
    skipped: int = 0
    dead_lettered: int = 0

    # Attempt counters.
    attempts: int = 0
    retries: int = 0

    bytes_received: int = 0

    latency_hist: LogHistogram = field(default_factory=LogHistogram)
    queue_wait_hist: LogHistogram = field(default_factory=LogHistogram)
    goodput_window: RollingWindow = field(default_factory=lambda: RollingWindow(window=10.0))
    peak_goodput: float = 0.0

    status_codes: dict[int, int] = field(default_factory=dict)
    error_taxonomy: dict[str, int] = field(default_factory=dict)
    route_success: dict[str, int] = field(default_factory=dict)
    route_attempts: dict[str, int] = field(default_factory=dict)
    source_ip_success: dict[str, int] = field(default_factory=dict)

    decisions: list[Decision] = field(default_factory=list)
    constraint_events: list[str] = field(default_factory=list)
    stopping_reason: str = ""

    def record_result(self, result: LogicalResult, now: float) -> None:
        self.completed += 1
        self.attempts += result.attempt_count
        self.retries += result.retry_count
        self.bytes_received += sum(a.bytes_received for a in result.attempts)

        for a in result.attempts:
            if a.status_code is not None:
                self.status_codes[a.status_code] = self.status_codes.get(a.status_code, 0) + 1
            if a.route_id:
                self.route_attempts[a.route_id] = self.route_attempts.get(a.route_id, 0) + 1

        if result.outcome is Outcome.SUCCESS:
            self.successful += 1
            self.latency_hist.add(result.total_duration)
            self.queue_wait_hist.add(result.queue_wait)
            self.goodput_window.add(now, result.weight)
            self.peak_goodput = max(self.peak_goodput, self.goodput_window.rate(now))
            if result.final_route:
                self.route_success[result.final_route] = (
                    self.route_success.get(result.final_route, 0) + 1
                )
            for ip in result.source_ips_attempted:
                self.source_ip_success[ip] = self.source_ip_success.get(ip, 0) + 1
        elif result.outcome is Outcome.THROTTLED:
            self.throttled += 1
            self.failed += 1
        elif result.outcome is Outcome.CANCELLED:
            self.cancelled += 1
        elif result.outcome is Outcome.EXPIRED:
            self.expired += 1
            self.failed += 1
        elif result.outcome is Outcome.DEAD_LETTERED:
            self.dead_lettered += 1
            self.failed += 1
        else:
            self.failed += 1

        if result.error_class is not ErrorClass.NONE:
            key = result.error_class.value
            self.error_taxonomy[key] = self.error_taxonomy.get(key, 0) + 1

    def record_decision(self, decision: Decision) -> None:
        self.decisions.append(decision)

    def build(self) -> Report:
        elapsed = (self.stopped_at or self.started_at) - self.started_at
        avg_goodput = self.successful / elapsed if elapsed > 0 else 0.0
        success_ratio = self.successful / self.completed if self.completed else 0.0
        throttle_ratio = self.throttled / self.completed if self.completed else 0.0
        retry_amp = self.attempts / self.successful if self.successful else 0.0
        return Report(
            elapsed_seconds=elapsed,
            planned=self.planned,
            generated=self.generated,
            admitted=self.admitted,
            completed=self.completed,
            successful=self.successful,
            failed=self.failed,
            throttled=self.throttled,
            cancelled=self.cancelled,
            expired=self.expired,
            skipped=self.skipped,
            dead_lettered=self.dead_lettered,
            attempts=self.attempts,
            retries=self.retries,
            avg_goodput=avg_goodput,
            peak_goodput=self.peak_goodput,
            success_ratio=success_ratio,
            throttle_ratio=throttle_ratio,
            retry_amplification=retry_amp,
            latency=self.latency_hist.percentiles(50, 75, 90, 95, 99),
            bytes_received=self.bytes_received,
            status_codes=dict(self.status_codes),
            error_taxonomy=dict(self.error_taxonomy),
            route_success=dict(self.route_success),
            route_attempts=dict(self.route_attempts),
            source_ip_success=dict(self.source_ip_success),
            decisions=list(self.decisions),
            constraint_events=list(self.constraint_events),
            stopping_reason=self.stopping_reason,
        )


@dataclass
class Report:
    """Immutable end-of-run summary (brief §26)."""

    elapsed_seconds: float
    planned: int
    generated: int
    admitted: int
    completed: int
    successful: int
    failed: int
    throttled: int
    cancelled: int
    expired: int
    skipped: int
    dead_lettered: int
    attempts: int
    retries: int
    avg_goodput: float
    peak_goodput: float
    success_ratio: float
    throttle_ratio: float
    retry_amplification: float
    latency: dict[str, float]
    bytes_received: int
    status_codes: dict[int, int]
    error_taxonomy: dict[str, int]
    route_success: dict[str, int]
    route_attempts: dict[str, int]
    source_ip_success: dict[str, int]
    decisions: list[Decision]
    constraint_events: list[str]
    stopping_reason: str

    def summary(self) -> str:
        lines = [
            "goodput run report",
            f"  duration:        {self.elapsed_seconds:.2f}s",
            f"  goodput (avg):   {self.avg_goodput:.2f} successful logical req/s",
            f"  goodput (peak):  {self.peak_goodput:.2f} req/s",
            "",
            "  logical requests:",
            f"    completed:     {self.completed}",
            f"    successful:    {self.successful}",
            f"    failed:        {self.failed}",
            f"    throttled:     {self.throttled}",
            f"    cancelled:     {self.cancelled}",
            f"    expired:       {self.expired}",
            f"    dead-lettered: {self.dead_lettered}",
            "",
            "  attempts:",
            f"    total attempts: {self.attempts}",
            f"    retries:        {self.retries}",
            f"    retry amplification: {self.retry_amplification:.2f}x",
            "",
            f"  success ratio:   {self.success_ratio:.1%}",
            f"  throttle ratio:  {self.throttle_ratio:.1%}",
            "",
            "  latency (successful):",
        ]
        for k, v in self.latency.items():
            lines.append(f"    {k}: {v * 1000:.1f}ms")
        if self.route_success:
            lines.append("")
            lines.append("  successful calls per route:")
            for rid, n in sorted(self.route_success.items()):
                lines.append(f"    {rid}: {n}")
        if self.source_ip_success:
            lines.append("")
            lines.append("  successful calls per source IP:")
            for ip, n in sorted(self.source_ip_success.items()):
                lines.append(f"    {ip}: {n}")
        if self.error_taxonomy:
            lines.append("")
            lines.append("  error taxonomy:")
            for k, n in sorted(self.error_taxonomy.items(), key=lambda kv: -kv[1]):
                lines.append(f"    {k}: {n}")
        if self.decisions:
            lines.append("")
            lines.append(f"  adaptive decisions: {len(self.decisions)} "
                         f"({sum(1 for d in self.decisions if d.accepted)} accepted)")
        if self.constraint_events:
            lines.append("")
            lines.append("  constraint events:")
            for ev in self.constraint_events[:20]:
                lines.append(f"    ! {ev}")
        if self.stopping_reason:
            lines.append("")
            lines.append(f"  stopping reason: {self.stopping_reason}")
        return "\n".join(lines)

    def to_dict(self) -> dict[str, object]:
        return {
            "elapsed_seconds": self.elapsed_seconds,
            "goodput_avg": self.avg_goodput,
            "goodput_peak": self.peak_goodput,
            "completed": self.completed,
            "successful": self.successful,
            "failed": self.failed,
            "throttled": self.throttled,
            "cancelled": self.cancelled,
            "expired": self.expired,
            "dead_lettered": self.dead_lettered,
            "attempts": self.attempts,
            "retries": self.retries,
            "retry_amplification": self.retry_amplification,
            "success_ratio": self.success_ratio,
            "throttle_ratio": self.throttle_ratio,
            "latency": self.latency,
            "bytes_received": self.bytes_received,
            "status_codes": self.status_codes,
            "error_taxonomy": self.error_taxonomy,
            "route_success": self.route_success,
            "source_ip_success": self.source_ip_success,
            "decisions": [d.to_dict() for d in self.decisions],
            "constraint_events": self.constraint_events,
            "stopping_reason": self.stopping_reason,
        }
