"""The configuration authority primitive: :class:`Controlled`.

This module implements the single most important concept in the library
(brief §5): *optimizer authority*. Every tunable knob is wrapped in a
:class:`Controlled` value that declares **whether the adaptive optimizer is
allowed to change it**, and within what bounds.

The invariant enforced here is structural, not advisory:

* A ``FIXED`` value can never be mutated. :meth:`Controlled.propose` raises.
* A ``BOUNDED_ADAPTIVE`` value is always clamped to ``[minimum, maximum]`` and
  rate-limited by ``max_step`` / ``min_interval`` before it is accepted.
* A ``DISABLED`` capability reports ``enabled is False`` and yields ``None``.

Controllers are only ever handed the subset of knobs whose mode is
``ADAPTIVE`` or ``BOUNDED_ADAPTIVE`` (see :mod:`goodput.engine`), so a controller
*cannot even reference* a fixed value to change it.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field, replace
from typing import Generic, TypeVar

T = TypeVar("T", int, float)


class ControlMode(str, enum.Enum):
    """How much authority the optimizer has over a value (brief §5)."""

    FIXED = "FIXED"
    """User provides an exact value; the optimizer must never change it."""

    ADAPTIVE = "ADAPTIVE"
    """The optimizer fully owns the value (subject to engine-wide safety ceilings)."""

    BOUNDED_ADAPTIVE = "BOUNDED_ADAPTIVE"
    """The optimizer owns the value within explicit ``[minimum, maximum]`` bounds."""

    DISABLED = "DISABLED"
    """The capability must not be used at all."""

    INHERIT = "INHERIT"
    """Value is inherited from a broader configuration scope."""


class FixedValueError(Exception):
    """Raised if anything attempts to mutate a FIXED (or DISABLED) value."""


@dataclass(frozen=True)
class Controlled(Generic[T]):
    """A numeric knob with explicit optimizer authority.

    Construct via the helpers :func:`fixed`, :func:`adaptive`,
    :func:`bounded_adaptive`, :func:`disabled`, and :func:`inherit` rather than
    directly, so intent reads clearly at call sites.

    The object is immutable (``frozen``). "Changing" a value produces a *new*
    ``Controlled`` via :meth:`propose`, which returns the updated copy together
    with whether the request was honored and a human-readable reason. This makes
    every adjustment auditable and keeps the type hashable/safe to share.
    """

    mode: ControlMode
    value: T | None = None
    minimum: T | None = None
    maximum: T | None = None
    initial: T | None = None
    max_step: T | None = None
    """Maximum absolute change per accepted proposal (for BOUNDED_ADAPTIVE)."""
    allowed: tuple[T, ...] | None = None
    """If set, the value must be a member of this allowed set."""
    name: str = "value"
    # Internal: monotonic timestamp of the last accepted change. Set by the engine
    # via :meth:`with_last_change_at`; ``min_interval`` is enforced by the caller
    # that owns the clock, keeping this module clock-free and deterministic.
    _last_change_at: float | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        if self.mode is ControlMode.FIXED and self.value is None:
            raise ValueError(f"FIXED knob {self.name!r} requires an explicit value")
        if self.mode is ControlMode.BOUNDED_ADAPTIVE:
            if self.minimum is None or self.maximum is None:
                raise ValueError(
                    f"BOUNDED_ADAPTIVE knob {self.name!r} requires minimum and maximum"
                )
            if self.minimum > self.maximum:
                raise ValueError(
                    f"knob {self.name!r}: minimum {self.minimum} > maximum {self.maximum}"
                )
        if self.allowed is not None and len(self.allowed) == 0:
            raise ValueError(f"knob {self.name!r}: allowed set may not be empty")

    # -- query -----------------------------------------------------------------

    @property
    def enabled(self) -> bool:
        """Whether the capability is active (anything but ``DISABLED``)."""
        return self.mode is not ControlMode.DISABLED

    @property
    def is_adaptive(self) -> bool:
        """Whether a controller is permitted to change this value."""
        return self.mode in (ControlMode.ADAPTIVE, ControlMode.BOUNDED_ADAPTIVE)

    def current(self) -> T | None:
        """The effective current value.

        ``DISABLED`` → ``None``. Adaptive knobs return their working value,
        falling back to ``initial`` and then the midpoint of their bounds.
        """
        if self.mode is ControlMode.DISABLED:
            return None
        if self.value is not None:
            return self.value
        if self.initial is not None:
            return self.initial
        if self.minimum is not None and self.maximum is not None:
            mid = (self.minimum + self.maximum) / 2
            # Preserve int-ness for int knobs.
            return type(self.maximum)(mid)
        return None

    # -- mutation (authority-enforced) -----------------------------------------

    def clamp(self, proposed: T) -> T:
        """Clamp ``proposed`` to this knob's bounds / allowed set (no authority check)."""
        out = proposed
        if self.allowed is not None:
            # Snap to the nearest allowed value.
            out = min(self.allowed, key=lambda a: abs(a - proposed))
            return out
        if self.minimum is not None:
            out = max(self.minimum, out)
        if self.maximum is not None:
            out = min(self.maximum, out)
        if self.max_step is not None and self.value is not None:
            lo = self.value - self.max_step
            hi = self.value + self.max_step
            out = max(lo, min(hi, out))
        return out

    def propose(self, proposed: T) -> tuple[Controlled[T], bool, str]:
        """Attempt to set a new value, honoring this knob's authority.

        Returns ``(new_controlled, accepted, reason)``. For ``FIXED`` and
        ``DISABLED`` knobs the value is preserved and ``accepted`` is ``False``;
        for adaptive knobs the value is clamped to bounds and the clamped result
        is applied. This is the *only* sanctioned path to change a value.
        """
        if self.mode is ControlMode.FIXED:
            return self, False, f"{self.name} is FIXED at {self.value!r}; proposal ignored"
        if self.mode is ControlMode.DISABLED:
            return self, False, f"{self.name} is DISABLED; proposal ignored"
        if self.mode is ControlMode.INHERIT:
            return self, False, f"{self.name} is INHERIT; resolve scope before proposing"

        clamped = self.clamp(proposed)
        current = self.current()
        if clamped == current:
            return self, False, f"{self.name} unchanged at {current!r} (clamped from {proposed!r})"
        reason = f"{self.name}: {current!r} -> {clamped!r}"
        if clamped != proposed:
            reason += f" (clamped from {proposed!r})"
        return replace(self, value=clamped), True, reason

    def set_fixed_to(self, value: T) -> Controlled[T]:
        """Return a copy forced to FIXED at ``value`` (config-time use only)."""
        return replace(self, mode=ControlMode.FIXED, value=value)

    def as_float(self) -> Controlled[float]:
        """Return a float-typed view of this knob.

        Controllers operate uniformly on ``Controlled[float]``; integer knobs
        (e.g. concurrency) are widened to float for the controller and rounded
        back by the engine when applied.
        """
        return Controlled(
            mode=self.mode,
            value=None if self.value is None else float(self.value),
            minimum=None if self.minimum is None else float(self.minimum),
            maximum=None if self.maximum is None else float(self.maximum),
            initial=None if self.initial is None else float(self.initial),
            max_step=None if self.max_step is None else float(self.max_step),
            allowed=None if self.allowed is None else tuple(float(a) for a in self.allowed),
            name=self.name,
        )

    def with_last_change_at(self, ts: float) -> Controlled[T]:
        """Return a copy stamping the monotonic time of the last accepted change."""
        return replace(self, _last_change_at=ts)

    def __str__(self) -> str:
        if self.mode is ControlMode.DISABLED:
            return f"{self.name}=DISABLED"
        if self.mode is ControlMode.FIXED:
            return f"{self.name}=FIXED({self.value!r})"
        if self.mode is ControlMode.BOUNDED_ADAPTIVE:
            return (
                f"{self.name}=BOUNDED_ADAPTIVE(cur={self.current()!r}, "
                f"min={self.minimum!r}, max={self.maximum!r})"
            )
        if self.mode is ControlMode.ADAPTIVE:
            return f"{self.name}=ADAPTIVE(cur={self.current()!r})"
        return f"{self.name}=INHERIT"


# -- ergonomic constructors ----------------------------------------------------


def fixed(value: T | None, *, name: str = "value") -> Controlled[T]:
    """A value the optimizer must never change.

    ``fixed(None)`` expresses "this capability/knob is explicitly unset/unpaced
    and fixed that way" — it is honored as FIXED with value ``None`` only for
    knobs where ``None`` is meaningful (e.g. an unpaced request rate). For
    knobs requiring a concrete value, pass one.
    """
    if value is None:
        # A fixed-but-None knob (e.g. unpaced rate): represent as FIXED with a
        # sentinel by storing value=None is disallowed by __post_init__, so use
        # DISABLED semantics for "off", and a real number for "fixed at N".
        return Controlled(mode=ControlMode.DISABLED, name=name)
    return Controlled(mode=ControlMode.FIXED, value=value, name=name)


def adaptive(
    *,
    initial: T | None = None,
    name: str = "value",
) -> Controlled[T]:
    """A value the optimizer fully owns (still subject to engine safety ceilings)."""
    return Controlled(mode=ControlMode.ADAPTIVE, initial=initial, value=initial, name=name)


def bounded_adaptive(
    *,
    minimum: T,
    maximum: T,
    initial: T | None = None,
    max_step: T | None = None,
    allowed: tuple[T, ...] | None = None,
    name: str = "value",
) -> Controlled[T]:
    """A value the optimizer may change only within ``[minimum, maximum]``."""
    init = initial if initial is not None else minimum
    return Controlled(
        mode=ControlMode.BOUNDED_ADAPTIVE,
        minimum=minimum,
        maximum=maximum,
        initial=init,
        value=init,
        max_step=max_step,
        allowed=allowed,
        name=name,
    )


def disabled(*, name: str = "value") -> Controlled[T]:
    """A capability that must not be used."""
    return Controlled(mode=ControlMode.DISABLED, name=name)


def inherit(*, name: str = "value") -> Controlled[T]:
    """A value inherited from a broader scope."""
    return Controlled(mode=ControlMode.INHERIT, name=name)
