"""Tests for the configuration authority primitive (brief §5, §36 invariants).

Core invariants exercised here:

* fixed values never change;
* bounded values never exceed bounds;
* disabled capabilities remain disabled.
"""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from goodput.control_mode import (
    ControlMode,
    adaptive,
    bounded_adaptive,
    disabled,
    fixed,
    inherit,
)


def test_fixed_never_changes():
    knob = fixed(10, name="conc")
    new, accepted, reason = knob.propose(999)
    assert not accepted
    assert new is knob
    assert new.current() == 10
    assert "FIXED" in reason


def test_disabled_stays_disabled():
    knob = disabled(name="proxy")
    assert not knob.enabled
    assert knob.current() is None
    new, accepted, _ = knob.propose(5)
    assert not accepted
    assert not new.enabled


def test_adaptive_accepts_change():
    knob = adaptive(initial=5, name="conc")
    new, accepted, _ = knob.propose(8)
    assert accepted
    assert new.current() == 8


def test_bounded_clamps_to_max():
    knob = bounded_adaptive(minimum=1, maximum=10, initial=5, name="conc")
    new, accepted, reason = knob.propose(999)
    assert accepted
    assert new.current() == 10
    assert "clamped" in reason


def test_bounded_clamps_to_min():
    knob = bounded_adaptive(minimum=2, maximum=10, initial=5, name="conc")
    new, accepted, _ = knob.propose(-5)
    assert accepted
    assert new.current() == 2


def test_bounded_max_step_limits_change():
    knob = bounded_adaptive(minimum=1, maximum=100, initial=10, max_step=3, name="conc")
    new, accepted, _ = knob.propose(50)
    assert accepted
    assert new.current() == 13  # limited to +3 step


def test_allowed_set_snaps():
    knob = bounded_adaptive(
        minimum=1, maximum=100, initial=10, allowed=(10, 20, 40), name="conc"
    )
    new, _, _ = knob.propose(33)
    assert new.current() == 40  # nearest allowed


def test_inherit_does_not_accept_proposal():
    knob = inherit(name="x")
    new, accepted, _ = knob.propose(5)
    assert not accepted


def test_bounded_requires_bounds():
    with pytest.raises(ValueError):
        from goodput.control_mode import Controlled

        Controlled(mode=ControlMode.BOUNDED_ADAPTIVE, name="bad")


def test_fixed_requires_value():
    with pytest.raises(ValueError):
        from goodput.control_mode import Controlled

        Controlled(mode=ControlMode.FIXED, name="bad")


@given(
    minimum=st.integers(min_value=1, max_value=50),
    span=st.integers(min_value=0, max_value=100),
    proposals=st.lists(st.integers(min_value=-1000, max_value=1000), min_size=1, max_size=30),
)
def test_bounded_never_exceeds_bounds_property(minimum, span, proposals):
    """Property: a BOUNDED_ADAPTIVE knob's value is always within [min, max]."""
    maximum = minimum + span
    knob = bounded_adaptive(minimum=minimum, maximum=maximum, initial=minimum, name="c")
    for p in proposals:
        knob, _, _ = knob.propose(p)
        cur = knob.current()
        assert minimum <= cur <= maximum


@given(proposals=st.lists(st.integers(), min_size=1, max_size=50))
def test_fixed_never_changes_property(proposals):
    """Property: no sequence of proposals can ever change a FIXED value."""
    knob = fixed(42, name="c")
    for p in proposals:
        knob, accepted, _ = knob.propose(p)
        assert not accepted
        assert knob.current() == 42
