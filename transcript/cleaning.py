import pandas as pd

_EASTERN_DIGITS = "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫"
_WESTERN_DIGITS = "01234567890123456789."
_DIGIT_TABLE = str.maketrans(_EASTERN_DIGITS, _WESTERN_DIGITS)

_SELECTED_COLUMN_INDICES = [8, 4, 7, 3]
_COLUMN_NAMES = ["Subject", "Degree", "Hours", "Points"]

REJECTED_SUBJECTS: frozenset[str] = frozenset(
    {
        "(۱) ﻯﺭﺎﺑﺟﺍ ﻪﻌﻣﺎﺟ ﺏﻠﻁﺗﻣ",
        "(۱) ﻯﺭﺎﺑﺟﺍ ﺔﻌﻣﺎﺟ ﺏﻠﻁﺗﻣ",
        "(۲) ﻯﺭﺎﺑﺟﺍ ﺔﻌﻣﺎﺟ ﺏﻠﻁﺗﻣ",
        "(۲) ﻯﺭﺎﺑﺟﺍ ﻪﻌﻣﺎﺟ ﺏﻠﻁﺗﻣ",
    }
)
FILTER_CASES: frozenset[str] = frozenset({"0", "ﺭﺫﻌﺑ"})
ZERO_CASES: frozenset[str] = frozenset({"ﻝﺭ", "ﻍ", "ﺵﻏ", "ﻡﻭﺭﺣﻣ"})


def clean_tables(tables: list[pd.DataFrame]) -> pd.DataFrame:
    df = pd.concat(tables, ignore_index=True).iloc[:, _SELECTED_COLUMN_INDICES].copy()
    df.columns = _COLUMN_NAMES

    df["Subject"] = df["Subject"].fillna("").astype(str).str.strip()
    df = df[~df["Subject"].isin(REJECTED_SUBJECTS)].copy()

    for col in ("Degree", "Hours", "Points"):
        df[col] = df[col].fillna("").astype(str).str.strip().str.translate(_DIGIT_TABLE)

    df = df[~df["Degree"].isin(FILTER_CASES)].copy()
    df.loc[df["Degree"].isin(ZERO_CASES), "Degree"] = "0"

    for col in ("Degree", "Hours", "Points"):
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=["Degree", "Hours", "Points"]).copy()
    return df
