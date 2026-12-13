"""Sequential and fixed-horizon tests for a negative deviation of the candidate.

Every shadowed request yields a pair (incumbent correct, candidate correct). Only discordant pairs
carry information about the difference: if the candidate is no worse, a discordant pair is
"candidate failed, incumbent passed" with probability 1/2. A regression of delta accuracy points
with discordance rate D raises that probability to 1/2 + delta / (2 D). All detectors here watch
that Bernoulli sequence, so their false-alarm behaviour under no regression does not depend on
the incumbent's accuracy or on the discordance rate.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from paretoshadow.scipy_free import binom_sf


@dataclass
class Cusum:
    """Bernoulli CUSUM (Page 1954) on discordant pairs. x = 1 when only the candidate failed.

    Log-likelihood ratio for p1 against 1/2; the statistic resets at zero, so evidence that the
    candidate was fine earlier does not delay detection of a regression that starts later.
    """

    p1: float
    h: float
    s: float = 0.0
    history: list[float] = field(default_factory=list)

    def update(self, x: int) -> bool:
        inc = math.log(2 * self.p1) if x else math.log(2 * (1 - self.p1))
        self.s = max(0.0, self.s + inc)
        self.history.append(self.s)
        return self.s >= self.h


@dataclass
class Sprt:
    """Wald's SPRT on discordant pairs: H0 p = 1/2 against H1 p = p1. Stops at either boundary;
    after accepting H0 it stops watching, as a one-shot test does."""

    p1: float
    alpha: float = 0.05
    beta: float = 0.2
    llr: float = 0.0
    decided: str = ""

    @property
    def upper(self) -> float:
        return math.log((1 - self.beta) / self.alpha)

    @property
    def lower(self) -> float:
        return math.log(self.beta / (1 - self.alpha))

    def update(self, x: int) -> bool:
        if self.decided:
            return False
        self.llr += math.log(2 * self.p1) if x else math.log(2 * (1 - self.p1))
        if self.llr >= self.upper:
            self.decided = "regression"
            return True
        if self.llr <= self.lower:
            self.decided = "no regression"
        return False


def mcnemar_one_sided_p(b: int, c: int) -> float:
    """P(X >= b) for X ~ Binomial(b + c, 1/2): b = only candidate failed, c = only incumbent failed."""
    return binom_sf(b - 1, b + c, 0.5)


def calibrate_cusum_h(p1: float, horizon: int, target: float, sims: int = 20000, seed: int = 7) -> float:
    """Smallest threshold whose probability of an alarm within `horizon` discordant pairs under
    no regression (fair coin) is at most `target`. Exact simulation; no data involved."""
    rng = np.random.default_rng(seed)
    up, down = math.log(2 * p1), math.log(2 * (1 - p1))
    x = rng.random((sims, horizon)) < 0.5
    inc = np.where(x, up, down)
    s = np.zeros(sims)
    peak = np.zeros(sims)
    for j in range(horizon):
        s = np.maximum(0.0, s + inc[:, j])
        peak = np.maximum(peak, s)
    # The statistic moves on a lattice, so search candidate thresholds among observed peaks.
    for h in np.unique(np.round(peak, 9)):
        if h <= 0:
            continue
        if (peak >= h - 1e-9).mean() <= target:
            return float(h)
    return float(peak.max() + 1e-6)
