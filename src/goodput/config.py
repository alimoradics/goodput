"""Validated engine configuration and the constraint/authority model (brief §5–9, §34).

``EngineConfig`` is a pydantic-validated object whose tunable fields are
:class:`~goodput.control_mode.Controlled` knobs. The validator performs
*pre-execution* contradiction detection (brief §7) and produces a human-readable
**dry-run plan** (brief §9) showing which variables are fixed, adaptive, bounded,
disabled, or inherited, plus any detected conflicts.

Configuration sources and precedence (brief §34):
``explicit Python/CLI > environment variable > config file > library default``.
Loading from TOML/JSON/env is provided by :func:`load_config`.
"""

from __future__ import annotations

import enum
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .circuit import CircuitConfig
from .control_mode import Controlled, ControlMode, bounded_adaptive, disabled
from .exceptions import ConfigError
from .retry import RetryPolicy


def _disabled_float(name: str) -> Controlled[float]:
    """A DISABLED float knob (helper to keep pydantic field types precise)."""
    return Controlled(mode=ControlMode.DISABLED, name=name)


class Objective(str, enum.Enum):
    """The optimization objective (brief §1)."""

    MAX_GOODPUT = "max_goodput"
    MAX_GOODPUT_UNDER_LATENCY = "max_goodput_under_latency"
    MAX_GOODPUT_UNDER_ERROR = "max_goodput_under_error"
    MAX_GOODPUT_UNDER_THROTTLE = "max_goodput_under_throttle"
    MIN_LATENCY_AT_THROUGHPUT = "min_latency_at_throughput"
    MAX_SUCCESS_IN_TIME = "max_success_in_time"


class Mode(str, enum.Enum):
    """Operating mode (brief §9)."""

    MANUAL = "manual"
    ASSISTED = "assisted"
    ADAPTIVE = "adaptive"
    EXPERIMENTAL = "experimental"


class ThrottleScopeMode(str, enum.Enum):
    """How throttle/limiter state is scoped (brief §13)."""

    DECLARED = "declared"
    SHARED = "shared"
    ISOLATED_FOR_TEST = "isolated_for_test"
    INFERRED = "inferred"
    CUSTOM = "custom"


@dataclass
class AuthorizationContext:
    """Immutable run metadata for auditable, authorized testing (brief §2)."""

    authorization_reference: str | None = None
    engagement_id: str | None = None
    operator: str | None = None
    allowed_hosts: tuple[str, ...] = ()
    allowed_cidrs: tuple[str, ...] = ()
    denied_hosts: tuple[str, ...] = ()
    note: str = ""


@dataclass
class SafetyCeilings:
    """Hard global ceilings the optimizer may never exceed (brief §2, §8)."""

    max_runtime_seconds: float | None = None
    max_logical_requests: int | None = None
    max_attempts: int | None = None
    max_bandwidth_bytes_per_sec: float | None = None
    absolute_max_concurrency: int = 10_000


class EngineConfig(BaseModel):
    """Top-level engine configuration.

    Unknown fields are rejected by default (brief §34); set
    ``model_config['extra']='ignore'`` via :meth:`forward_compatible` for a
    lenient mode.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    objective: Objective = Objective.MAX_GOODPUT
    mode: Mode = Mode.ADAPTIVE

    # --- core tunables (Controlled knobs) -------------------------------------
    global_concurrency: Controlled[int] = Field(
        default_factory=lambda: bounded_adaptive(
            minimum=1, maximum=200, initial=10, name="global_concurrency"
        )
    )
    request_rate: Controlled[float] = Field(
        default_factory=lambda: _disabled_float("request_rate")  # unpaced by default
    )
    per_route_concurrency: Controlled[int] = Field(
        default_factory=lambda: disabled(name="per_route_concurrency")
    )
    per_source_ip_concurrency: Controlled[int] = Field(
        default_factory=lambda: disabled(name="per_source_ip_concurrency")
    )

    # --- objective thresholds -------------------------------------------------
    latency_threshold_seconds: float | None = None
    error_threshold: float | None = None
    throttle_threshold: float | None = None
    target_throughput: float | None = None

    # --- queues / bounds ------------------------------------------------------
    ingress_queue_size: int = 1000
    result_queue_size: int = 1000

    # --- resilience -----------------------------------------------------------
    retry: RetryPolicy = Field(default_factory=RetryPolicy)
    retry_budget_ratio: float = 0.2
    circuit: CircuitConfig = Field(default_factory=CircuitConfig)
    circuit_enabled: bool = True

    # --- scoping --------------------------------------------------------------
    throttle_scope: ThrottleScopeMode = ThrottleScopeMode.DECLARED

    # --- transport ------------------------------------------------------------
    default_timeout: float = 30.0
    verify_tls: bool = True
    http2: bool = False
    max_redirects: int = 10
    max_response_bytes: int = 10 * 1024 * 1024
    body_retention: str = "none"  # none|prefix|hash|full

    # --- controller cadence ---------------------------------------------------
    control_interval_seconds: float = 0.5
    sample_window_seconds: float = 5.0

    # --- safety / authorization ----------------------------------------------
    safety: SafetyCeilings = Field(default_factory=SafetyCeilings)
    authorization: AuthorizationContext = Field(default_factory=AuthorizationContext)

    @classmethod
    def forward_compatible(cls, **data: Any) -> EngineConfig:
        """Construct ignoring unknown fields (brief §34 forward-compat mode)."""

        class _Lenient(cls):  # type: ignore[misc, valid-type]
            model_config = ConfigDict(arbitrary_types_allowed=True, extra="ignore")

        return _Lenient(**data)

    # --- validation -----------------------------------------------------------

    def validate_constraints(self) -> ValidationPlan:
        """Detect contradictions and build the dry-run plan (brief §7, §9)."""
        conflicts: list[str] = []
        warnings: list[str] = []

        gc = self.global_concurrency
        prc = self.per_route_concurrency

        # Contradiction: fixed per-route concurrency × min route count cannot
        # fit under a fixed global ceiling. (Route count comes from RouteConfig
        # at engine assembly; here we check the directly-knowable cases.)
        if gc.mode is ControlMode.FIXED and gc.value is not None and gc.value <= 0:
            conflicts.append("global_concurrency FIXED at <= 0 is impossible")

        if (
            gc.mode is ControlMode.FIXED
            and gc.value is not None
            and gc.value > self.safety.absolute_max_concurrency
        ):
            conflicts.append(
                f"global_concurrency FIXED at {gc.value} exceeds absolute safety ceiling "
                f"{self.safety.absolute_max_concurrency}"
            )

        if (
            prc.enabled
            and prc.mode is ControlMode.FIXED
            and prc.value is not None
            and gc.mode is ControlMode.FIXED
            and gc.value is not None
            and prc.value > gc.value
        ):
            conflicts.append(
                f"per_route_concurrency FIXED at {prc.value} exceeds global_concurrency "
                f"FIXED at {gc.value}"
            )

        # Objective/threshold coherence.
        if self.objective is Objective.MAX_GOODPUT_UNDER_LATENCY and not self.latency_threshold_seconds:
            conflicts.append("objective MAX_GOODPUT_UNDER_LATENCY requires latency_threshold_seconds")
        if self.objective is Objective.MAX_GOODPUT_UNDER_ERROR and self.error_threshold is None:
            conflicts.append("objective MAX_GOODPUT_UNDER_ERROR requires error_threshold")

        # Mode coherence.
        if self.mode is Mode.MANUAL and gc.is_adaptive:
            warnings.append(
                "mode MANUAL: global_concurrency is adaptive but the optimizer will not "
                "change it; it will hold at its initial value"
            )

        if self.retry.retry_non_idempotent:
            warnings.append(
                "retry_non_idempotent is ENABLED: non-idempotent requests may be retried, "
                "which can cause duplicate side effects"
            )

        return ValidationPlan(
            config=self,
            conflicts=conflicts,
            warnings=warnings,
        )


@dataclass
class ValidationPlan:
    """The dry-run plan: fixed/adaptive/bounded/disabled vars + conflicts (brief §9)."""

    config: EngineConfig
    conflicts: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.conflicts

    def raise_if_invalid(self) -> None:
        if self.conflicts:
            raise ConfigError(
                "configuration has contradictions:\n  - " + "\n  - ".join(self.conflicts)
            )

    def _knobs(self) -> list[Controlled[Any]]:
        return [
            self.config.global_concurrency,
            self.config.request_rate,
            self.config.per_route_concurrency,
            self.config.per_source_ip_concurrency,
        ]

    def render(self) -> str:
        """A textual dry-run report (brief §9, §33 validate command)."""
        lines = [
            "goodput configuration plan",
            f"  objective: {self.config.objective.value}",
            f"  mode:      {self.config.mode.value}",
            f"  throttle_scope: {self.config.throttle_scope.value}",
            "",
            "  knobs:",
        ]
        for knob in self._knobs():
            authority = (
                "optimizer-controlled" if knob.is_adaptive else "optimizer-forbidden"
            )
            lines.append(f"    - {knob}  [{authority}]")
        lines.append("")
        lines.append("  fixed (invariant): " + ", ".join(
            k.name for k in self._knobs() if k.mode is ControlMode.FIXED
        ) or "  fixed (invariant): (none)")
        if self.warnings:
            lines.append("")
            lines.append("  warnings:")
            lines.extend(f"    ! {w}" for w in self.warnings)
        if self.conflicts:
            lines.append("")
            lines.append("  CONFLICTS:")
            lines.extend(f"    x {c}" for c in self.conflicts)
        else:
            lines.append("")
            lines.append("  no contradictions detected.")
        return "\n".join(lines)


# -- loading from files / env --------------------------------------------------


def load_config(
    path: Path | None = None,
    *,
    overrides: dict[str, Any] | None = None,
) -> EngineConfig:
    """Load config from a TOML/JSON file with explicit overrides taking precedence.

    Precedence (brief §34): ``overrides`` (explicit Python/CLI) > file > defaults.
    Environment-variable support is provided via pydantic-settings in
    :class:`GoodputSettings` (see ``settings.py``); kept out of this hot path.
    """
    data: dict[str, Any] = {}
    if path is not None:
        text = path.read_text(encoding="utf-8")
        if path.suffix in (".toml",):
            try:
                import tomllib as _toml  # py3.11+
            except ModuleNotFoundError:  # pragma: no cover - 3.10 path
                try:
                    import tomli as _toml
                except ModuleNotFoundError as exc:
                    raise ConfigError(
                        "TOML config on Python 3.10 requires the 'tomli' package"
                    ) from exc
            data = _toml.loads(text)
        elif path.suffix in (".json",):
            data = json.loads(text)
        else:
            raise ConfigError(f"unsupported config format: {path.suffix}")
    if overrides:
        data.update(overrides)
    try:
        return EngineConfig(**data)
    except Exception as exc:  # pydantic ValidationError → our ConfigError
        raise ConfigError(str(exc)) from exc
