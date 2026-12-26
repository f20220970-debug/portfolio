"""Stopwatch time study: observed time to normal time to standard time.

The arithmetic is standard industrial engineering. What this module tries to add
is the part that usually gets skipped: telling you whether you timed enough
cycles to believe the answer, and refusing to quietly produce a standard from
four observations of one operator on a good day.

Terms, because two of them are routinely confused:

    Observed time (OT)   mean of the timed cycles for an element
    Rating               the observer's judgement of pace against "normal",
                         where 1.00 is normal. A fast operator rates above 1.00
    Normal time (NT)     OT x rating. What the element takes at normal pace
    Allowance            time for rest, personal needs and unavoidable delay
    Standard time (ST)   NT grossed up by the allowance

Allowance can be applied two ways and they do not give the same answer:

    ST = NT x (1 + A)        allowance as a percentage of NORMAL time
    ST = NT / (1 - A)        allowance as a percentage of TOTAL time

At A = 15% those differ by about 2%; at A = 30% by about 10%. Both are in use.
This module implements both, defaults to the first, and makes you pass the basis
explicitly in the output so nobody has to guess which one a number came from.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import mean, stdev

# z for a two-sided confidence interval
Z = {0.90: 1.645, 0.95: 1.960, 0.99: 2.576}

ALLOWANCE_ON_NORMAL = "normal"
ALLOWANCE_ON_TOTAL = "total"


@dataclass(frozen=True)
class Observation:
    element_id: str
    cycle: int
    observed_time_s: float


@dataclass
class Element:
    """One work element, with every cycle timed for it."""

    element_id: str
    name: str
    station: str
    rating: float = 1.00
    allowance_pct: float = 0.15
    predecessors: tuple = ()
    times_s: list = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.rating <= 0:
            raise ValueError(f"{self.element_id}: rating must be positive")
        if not 0 <= self.allowance_pct < 1:
            raise ValueError(
                f"{self.element_id}: allowance must be in [0, 1), got "
                f"{self.allowance_pct}"
            )

    # ---------------------------------------------------------- timing

    @property
    def n(self) -> int:
        return len(self.times_s)

    @property
    def observed_time_s(self) -> float:
        if not self.times_s:
            raise ValueError(f"{self.element_id}: no observations")
        return mean(self.times_s)

    @property
    def std_s(self) -> float:
        """Sample standard deviation. Zero for fewer than two observations."""
        return stdev(self.times_s) if self.n > 1 else 0.0

    @property
    def cv(self) -> float:
        """Coefficient of variation. The honest headline of a time study.

        Above roughly 0.25 the element is not one element: it is two methods, or
        an operator still learning it, or an element boundary you cannot see
        consistently. Averaging it produces a standard nobody can hit.
        """
        ot = self.observed_time_s
        return self.std_s / ot if ot else 0.0

    @property
    def normal_time_s(self) -> float:
        return self.observed_time_s * self.rating

    def standard_time_s(self, basis: str = ALLOWANCE_ON_NORMAL) -> float:
        nt = self.normal_time_s
        if basis == ALLOWANCE_ON_NORMAL:
            return nt * (1 + self.allowance_pct)
        if basis == ALLOWANCE_ON_TOTAL:
            return nt / (1 - self.allowance_pct)
        raise ValueError(f"unknown allowance basis {basis!r}")

    # -------------------------------------------------- sample adequacy

    def required_observations(
        self, precision: float = 0.05, confidence: float = 0.95
    ) -> int:
        """Cycles needed to estimate the mean within +/- precision.

            n = (z * s / (k * xbar)) ** 2

        Returns 0 when the element has no spread at all, and raises if asked for
        a confidence level it has no z for rather than inventing one.
        """
        if confidence not in Z:
            raise ValueError(f"no z value for confidence {confidence}")
        if not 0 < precision < 1:
            raise ValueError("precision must be in (0, 1)")
        if self.n < 2 or self.std_s == 0:
            return 0
        z = Z[confidence]
        need = (z * self.std_s / (precision * self.observed_time_s)) ** 2
        return math.ceil(need)

    def sample_is_adequate(
        self, precision: float = 0.05, confidence: float = 0.95
    ) -> bool:
        return self.n >= self.required_observations(precision, confidence)


@dataclass(frozen=True)
class ElementResult:
    element_id: str
    name: str
    station: str
    n: int
    observed_time_s: float
    std_s: float
    cv: float
    rating: float
    normal_time_s: float
    allowance_pct: float
    standard_time_s: float
    allowance_basis: str
    required_n: int
    adequate: bool
    warnings: tuple = ()


def analyse_element(
    el: Element,
    basis: str = ALLOWANCE_ON_NORMAL,
    precision: float = 0.05,
    confidence: float = 0.95,
) -> ElementResult:
    warnings: list = []

    if el.n < 5:
        warnings.append(
            f"only {el.n} cycles timed; a standard off this few is a guess "
            "with decimal places"
        )
    if el.cv > 0.25:
        warnings.append(
            f"coefficient of variation {el.cv:.2f} — this is probably not one "
            "element. Check for two methods or an unclear element boundary "
            "before averaging it"
        )
    req = el.required_observations(precision, confidence)
    if el.n < req:
        warnings.append(
            f"need {req} cycles for +/-{precision:.0%} at {confidence:.0%} "
            f"confidence, have {el.n}"
        )
    if el.rating < 0.75 or el.rating > 1.30:
        warnings.append(
            f"rating {el.rating:.2f} is outside the range most observers can "
            "judge reliably; two observers should agree it independently"
        )

    return ElementResult(
        element_id=el.element_id,
        name=el.name,
        station=el.station,
        n=el.n,
        observed_time_s=el.observed_time_s,
        std_s=el.std_s,
        cv=el.cv,
        rating=el.rating,
        normal_time_s=el.normal_time_s,
        allowance_pct=el.allowance_pct,
        standard_time_s=el.standard_time_s(basis),
        allowance_basis=basis,
        required_n=req,
        adequate=el.n >= req,
        warnings=tuple(warnings),
    )


def analyse(
    elements: list,
    basis: str = ALLOWANCE_ON_NORMAL,
    precision: float = 0.05,
    confidence: float = 0.95,
) -> list:
    return [analyse_element(e, basis, precision, confidence) for e in elements]
