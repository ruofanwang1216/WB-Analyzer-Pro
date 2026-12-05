"""From band volumes to the numbers of the chart.

A target value is divided by its reference (the loading control of the same
lane and replicate, another protein, or nothing), each ratio is expressed
relative to the mean ratio of the baseline group, and every group is
summarised by its mean and an error bar the user chooses.

This module is Qt-free, so the arithmetic can be tested and cited on its own.
"""
from __future__ import annotations

import math
from typing import Sequence

ERROR_SD = "sd"
ERROR_SEM = "sem"
ERROR_CI95 = "ci95"
# Key, and how it is written in a legend ("mean ± SD").
ERROR_KINDS: tuple[tuple[str, str], ...] = (
    (ERROR_SD, "SD"),
    (ERROR_SEM, "SEM"),
    (ERROR_CI95, "95% CI"),
)

# Two-sided 95% critical values of Student's t for 1 to 30 degrees of freedom.
_T_95 = (
    12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228,
    2.201, 2.179, 2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093, 2.086,
    2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042,
)


def error_label(kind: str) -> str:
    """"SD", "SEM" or "95% CI"."""
    return dict(ERROR_KINDS).get(kind, "SD")


def t_critical_95(degrees_of_freedom: int) -> float:
    """Two-sided 95% critical value of Student's t."""
    df = int(degrees_of_freedom)
    if df < 1:
        return float("nan")
    if df <= len(_T_95):
        return _T_95[df - 1]
    # Beyond the table the value falls slowly towards 1.960.
    return 1.960 + 2.42 / df


def ratio(target: float | None, reference: float | None, *, divided: bool = True) -> float | None:
    """Target ÷ reference, or the target itself when it is not divided.

    None when a value is missing or the reference is zero or below: a volume
    of zero or less is an empty box (noise around the background), and a
    ratio to it means nothing.
    """
    if target is None:
        return None
    if not divided:
        return float(target)
    if reference is None or float(reference) <= 0.0:
        return None
    return float(target) / float(reference)


def group_ratios(
    target: Sequence[Sequence[float | None] | None],
    reference: Sequence[Sequence[float | None] | None],
    *,
    divided: bool = True,
) -> list[list[float]]:
    """Per group (lane), the ratios of its replicates that could be calculated.

    ``target`` and ``reference`` hold one line of values per replicate.
    """
    groups = max((len(line) for line in target if line), default=0)
    out: list[list[float]] = [[] for _ in range(groups)]
    for index, line in enumerate(target):
        if not line:
            continue
        other = reference[index] if index < len(reference) else None
        for group, value in enumerate(line):
            partner = other[group] if other is not None and group < len(other) else None
            result = ratio(value, partner, divided=divided)
            if result is not None:
                out[group].append(result)
    return out


def mean(values: Sequence[float]) -> float | None:
    """Arithmetic mean, or None without values."""
    return math.fsum(values) / len(values) if values else None


def standard_deviation(values: Sequence[float]) -> float | None:
    """Sample standard deviation (n − 1), or None with fewer than two values."""
    count = len(values)
    if count < 2:
        return None
    centre = math.fsum(values) / count
    return math.sqrt(math.fsum((value - centre) ** 2 for value in values) / (count - 1))


def error_bar(values: Sequence[float], kind: str = ERROR_SD) -> float | None:
    """Half the height of the error bar of one group, or None with fewer than two values.

    SD: sample standard deviation.  SEM: SD ÷ √n.  95% CI: SEM × t(0.975, n − 1).
    """
    deviation = standard_deviation(values)
    if deviation is None:
        return None
    if kind == ERROR_SD:
        return deviation
    standard_error = deviation / math.sqrt(len(values))
    if kind == ERROR_CI95:
        return standard_error * t_critical_95(len(values) - 1)
    return standard_error


def normalize(ratios: Sequence[Sequence[float]], baseline: float) -> list[list[float]]:
    """Every ratio relative to the mean ratio of the baseline group."""
    return [[float(value) / baseline for value in values] for values in ratios]


def summary(values: Sequence[float]) -> dict[str, float | int | None]:
    """n, mean, SD, SEM and the 95% CI half-width of one group."""
    return {
        "n": len(values),
        "mean": mean(values),
        "sd": error_bar(values, ERROR_SD),
        "sem": error_bar(values, ERROR_SEM),
        "ci95": error_bar(values, ERROR_CI95),
    }
