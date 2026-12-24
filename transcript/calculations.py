from dataclasses import dataclass
from math import ceil

import pandas as pd

TOTAL_GRADUATION_HOURS = 132
PASSING_DEGREE = 60

GRADE_SCALE: tuple[tuple[str, float], ...] = (
    ("D", 2.0),
    ("C", 2.333),
    ("C+", 2.667),
    ("B", 3.0),
    ("B+", 3.333),
    ("A", 3.667),
    ("A+", 4.0),
)


@dataclass(frozen=True)
class GPAResult:
    gpa: float
    needed_hours: dict[str, dict[str, int]]


def _calculate_needed_hours(
    sum_hours: float,
    passed_hours: float,
    sum_points: float,
) -> dict[str, dict[str, int]]:
    current_gpa = sum_points / sum_hours
    remaining_hours = TOTAL_GRADUATION_HOURS - passed_hours
    results: dict[str, dict[str, int]] = {}

    for i, (target_label, target_gpa) in enumerate(GRADE_SCALE):
        if target_gpa <= current_gpa:
            continue

        points_needed = target_gpa * sum_hours - sum_points
        options: dict[str, int] = {}

        for sub_label, sub_gpa in GRADE_SCALE[i + 1 :]:
            hours_needed = ceil(points_needed / (sub_gpa - target_gpa))
            if hours_needed <= remaining_hours:
                options[sub_label] = hours_needed

        if options:
            results[target_label] = options

    return results


def calculate_gpa(df: pd.DataFrame) -> GPAResult:
    sum_hours = float(df["Hours"].sum())
    if sum_hours <= 0:
        return GPAResult(gpa=0.0, needed_hours={})

    sum_points = float((df["Points"] * df["Hours"]).sum())
    gpa = int((sum_points / sum_hours) * 1000) / 1000
    passed_hours = float(df.loc[df["Degree"] >= PASSING_DEGREE, "Hours"].sum())

    needed_hours = _calculate_needed_hours(sum_hours, passed_hours, sum_points)
    return GPAResult(gpa=gpa, needed_hours=needed_hours)
