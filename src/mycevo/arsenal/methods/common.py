"""Small, deterministic scalar observations shared by domain kernels."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Any

J = dict[str, Any]


@dataclass(frozen=True)
class Observation:
    metric: str
    threshold: float | Fraction
    unit: str
    metrics: J
    inconclusive: bool = False
    exact_value: Fraction | None = None

    @property
    def within_bound(self):
        if self.exact_value is not None:
            return self.exact_value <= Fraction(self.threshold)
        return self.value <= self.threshold

    @property
    def value(self):
        return self.metrics[self.metric]


def json_number(value):
    """Round only for display. Integral values retain every digit."""
    if isinstance(value, Fraction):
        return value.numerator if value.denominator == 1 else float(value)
    return value


def residual(name, value, threshold, unit, code, *, inconclusive=False, **metrics):
    exact = value if isinstance(value, Fraction) else None
    failed = exact > Fraction(threshold) if exact is not None else value > threshold
    return Observation(name, threshold, unit,
                       {name: json_number(value), "code": code if inconclusive or failed else "ok", **metrics},
                       inconclusive, exact)


def checks(code=None, *, inconclusive=False, **metrics):
    """A composite claim fails if any component violates its own bound."""
    return residual("violations", int(bool(code) and not inconclusive), 0, "1",
                    code, inconclusive=inconclusive, **metrics)


def indexed(name, values):
    return {f"{name}_{i}": value for i, value in enumerate(values)}
