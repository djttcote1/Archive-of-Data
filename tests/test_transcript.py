import io
from unittest.mock import patch

import pandas as pd

import messages
from transcript.calculations import GPAResult, calculate_gpa
from transcript.cleaning import clean_tables
from transcript.formatting import format_results
from transcript.workflow import process_transcript


def _make_raw_table(rows: list[list[str]]) -> pd.DataFrame:
    # clean_tables selects column indices [8, 4, 7, 3] -> Subject, Degree, Hours, Points
    padded = []
    for subject, degree, hours, points in rows:
        row = [""] * 9
        row[8] = subject
        row[4] = degree
        row[7] = hours
        row[3] = points
        padded.append(row)
    return pd.DataFrame(padded)


def test_clean_tables_converts_digits_and_filters_cases() -> None:
    raw = _make_raw_table(
        [
            ("Physics 101", "٨٥", "٣", "٣٫٦٦٧"),
            ("(۱) ﻯﺭﺎﺑﺟﺍ ﻪﻌﻣﺎﺟ ﺏﻠﻁﺗﻣ", "٩٠", "٢", "٤"),  # rejected subject
            ("Chemistry 101", "0", "٣", "٠"),  # filtered degree ("0")
            ("Math 101", "ﻝﺭ", "٣", "٠"),  # zero case -> Degree=0
        ]
    )
    cleaned = clean_tables([raw])
    assert list(cleaned["Subject"]) == ["Physics 101", "Math 101"]
    assert list(cleaned["Degree"]) == [85, 0]
    assert list(cleaned["Hours"]) == [3, 3]
    assert list(cleaned["Points"]) == [3.667, 0.0]


def test_calculate_gpa_and_needed_hours() -> None:
    df = pd.DataFrame(
        {
            "Subject": ["Math", "Physics"],
            "Degree": [80, 75],
            "Hours": [3, 3],
            "Points": [3.0, 2.5],
        }
    )
    result = calculate_gpa(df)
    assert result.gpa == 2.75
    assert "B" in result.needed_hours
    assert "A" in result.needed_hours


def test_calculate_gpa_zero_hours_returns_empty() -> None:
    df = pd.DataFrame({"Subject": [], "Degree": [], "Hours": [], "Points": []})
    result = calculate_gpa(df)
    assert result.gpa == 0.0
    assert result.needed_hours == {}


def test_format_results_with_and_without_targets() -> None:
    empty_res = GPAResult(gpa=3.9, needed_hours={})
    assert "3.900" in format_results(empty_res)

    target_res = GPAResult(gpa=2.5, needed_hours={"B": {"A": 10}})
    formatted = format_results(target_res)
    assert "2.500" in formatted
    assert "B" in formatted
    assert "10 ساعات" in formatted


def test_process_transcript_empty_tables_returns_invalid() -> None:
    with patch("transcript.workflow.extract_tables", return_value=[]):
        text, ok = process_transcript(io.BytesIO(b"fake"))
    assert ok is False
    assert text == messages.INVALID_TRANSCRIPT_MSG


def test_clean_tables_handles_none_and_invalid_numeric_rows() -> None:
    raw = _make_raw_table(
        [
            ("Physics 101", "85", "3", "3.5"),
            (None, None, None, None),  # type: ignore[arg-type]
            ("Broken Row", "N/A", "3", "bad"),
        ]
    )
    cleaned = clean_tables([raw])
    assert list(cleaned["Subject"]) == ["Physics 101"]


def test_process_transcript_all_filtered_returns_invalid() -> None:
    raw = _make_raw_table([("Chemistry 101", "0", "3", "0")])
    with patch("transcript.workflow.extract_tables", return_value=[raw]):
        text, ok = process_transcript(io.BytesIO(b"fake"))
    assert ok is False
    assert text == messages.INVALID_TRANSCRIPT_MSG


def test_calculate_gpa_avoids_float_truncation_artifact() -> None:
    df = pd.DataFrame(
        {
            "Subject": ["A", "B", "C"],
            "Degree": [80, 80, 80],
            "Hours": [1, 1, 1],
            "Points": [2.9, 0.1, 0.0],
        }
    )
    # 2.9 + 0.1 = 3.0; sum/3 = 1.0 even under float imprecision
    assert calculate_gpa(df).gpa == 1.0
