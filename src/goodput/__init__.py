"""goodput — an adaptive HTTP execution engine that maximizes successful
logical-request goodput.

Public API (brief §32). The most common entry points::

    import goodput as gp

    result = gp.run_sync(
        gp.repeat(gp.Request("GET", "https://example.com/health"), times=1000),
        config=gp.EngineConfig(
            global_concurrency=gp.bounded_adaptive(minimum=1, maximum=200, initial=10),
        ),
    )
    print(result.report.summary())

The library configures no logging and performs no networking at import time
(brief §4).
"""

from __future__ import annotations

from .api import run, run_sync
from .classify import Classifiers, ResponseView
from .config import (
    AuthorizationContext,
    EngineConfig,
    Mode,
    Objective,
    SafetyCeilings,
    ThrottleScopeMode,
    ValidationPlan,
    load_config,
)
from .control_mode import (
    Controlled,
    ControlMode,
    FixedValueError,
    adaptive,
    bounded_adaptive,
    disabled,
    fixed,
    inherit,
)
from .engine import Engine, RunResult
from .exceptions import (
    AuthorizationError,
    ConfigError,
    ConstraintViolation,
    EmergencyStop,
    GoodputError,
    PluginError,
    SinkError,
)
from .models import (
    AttemptRecord,
    Classification,
    ErrorClass,
    LogicalRequest,
    LogicalResult,
    Outcome,
    Request,
    ThrottleSignal,
)
from .report import Report
from .retry import RetryBudget, RetryPolicy
from .routing import Route, RouteKind, RoutePool
from .sources import (
    from_async_iterable,
    from_factory,
    from_iterable,
    from_jsonl,
    parameter_matrix,
    repeat,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    # high-level
    "run",
    "run_sync",
    "Engine",
    "RunResult",
    # config
    "EngineConfig",
    "Mode",
    "Objective",
    "ThrottleScopeMode",
    "SafetyCeilings",
    "AuthorizationContext",
    "ValidationPlan",
    "load_config",
    # control authority
    "ControlMode",
    "Controlled",
    "FixedValueError",
    "fixed",
    "adaptive",
    "bounded_adaptive",
    "disabled",
    "inherit",
    # models
    "Request",
    "LogicalRequest",
    "LogicalResult",
    "AttemptRecord",
    "Classification",
    "ThrottleSignal",
    "Outcome",
    "ErrorClass",
    # classify
    "Classifiers",
    "ResponseView",
    # retry
    "RetryPolicy",
    "RetryBudget",
    # routing
    "Route",
    "RouteKind",
    "RoutePool",
    # sources
    "repeat",
    "from_iterable",
    "from_async_iterable",
    "from_factory",
    "from_jsonl",
    "parameter_matrix",
    # report
    "Report",
    # exceptions
    "GoodputError",
    "ConfigError",
    "ConstraintViolation",
    "AuthorizationError",
    "EmergencyStop",
    "SinkError",
    "PluginError",
]
