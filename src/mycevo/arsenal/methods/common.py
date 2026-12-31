"""Small, deterministic scalar observations shared by domain kernels."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

J = dict[str, Any]


@dataclass(frozen=True)
class Observation:
    metric: str
    threshold: float
    unit: str
    metrics: J
    inconclusive: bool = False

    @property
    def value(self):
        return self.metrics[self.metric]


def residual(name, value, threshold, unit, code, *, inconclusive=False, **metrics):
    return Observation(name, threshold, unit,
                       {name: value, "code": code if inconclusive or value > threshold else "ok", **metrics},
                       inconclusive)


def checks(code=None, *, inconclusive=False, **metrics):
    """A composite claim fails if any component violates its own bound."""
    return residual("violations", int(bool(code) and not inconclusive), 0, "1",
                    code, inconclusive=inconclusive, **metrics)


def indexed(name, values):
    return {f"{name}_{i}": value for i, value in enumerate(values)}
