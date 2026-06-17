"""Tests for configuration validation and the dry-run plan (brief §7, §9, §34)."""

from __future__ import annotations

import goodput as gp
from goodput.config import EngineConfig, Mode, Objective
from goodput.exceptions import ConfigError


def test_default_config_is_valid():
    plan = EngineConfig().validate_constraints()
    assert plan.ok


def test_detects_per_route_exceeds_global():
    cfg = EngineConfig(
        global_concurrency=gp.fixed(10),
        per_route_concurrency=gp.fixed(50),
    )
    plan = cfg.validate_constraints()
    assert not plan.ok
    assert any("per_route_concurrency" in c for c in plan.conflicts)


def test_objective_requires_threshold():
    cfg = EngineConfig(objective=Objective.MAX_GOODPUT_UNDER_LATENCY)
    plan = cfg.validate_constraints()
    assert not plan.ok
    assert any("latency_threshold" in c for c in plan.conflicts)


def test_raise_if_invalid():
    cfg = EngineConfig(objective=Objective.MAX_GOODPUT_UNDER_ERROR)
    import pytest

    with pytest.raises(ConfigError):
        cfg.validate_constraints().raise_if_invalid()


def test_manual_mode_adaptive_knob_warns():
    cfg = EngineConfig(
        mode=Mode.MANUAL,
        global_concurrency=gp.bounded_adaptive(minimum=1, maximum=10, initial=5),
    )
    plan = cfg.validate_constraints()
    assert plan.ok  # warning, not conflict
    assert any("MANUAL" in w for w in plan.warnings)


def test_retry_non_idempotent_warns():
    cfg = EngineConfig(retry=gp.RetryPolicy(retry_non_idempotent=True))
    plan = cfg.validate_constraints()
    assert any("non-idempotent" in w for w in plan.warnings)


def test_plan_render_shows_authority():
    cfg = EngineConfig(
        global_concurrency=gp.fixed(10),
        request_rate=gp.bounded_adaptive(minimum=1.0, maximum=100.0, initial=10.0),
    )
    text = cfg.validate_constraints().render()
    assert "FIXED" in text
    assert "optimizer-forbidden" in text
    assert "optimizer-controlled" in text


def test_unknown_field_rejected():
    import pytest
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        EngineConfig(nonexistent_field=123)


def test_forward_compatible_ignores_unknown():
    cfg = EngineConfig.forward_compatible(nonexistent_field=123, default_timeout=5.0)
    assert cfg.default_timeout == 5.0


def test_absolute_ceiling_conflict():
    cfg = EngineConfig(
        global_concurrency=gp.fixed(50000),
        safety=gp.SafetyCeilings(absolute_max_concurrency=1000),
    )
    plan = cfg.validate_constraints()
    assert not plan.ok
