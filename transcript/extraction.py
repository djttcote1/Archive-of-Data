import io

import pandas as pd
import pdfplumber

STD_HEADER: list[str] = [
    "ﺢﺟﺎﻧ",
    "ﻲﻣﻛﺍﺭﺗﻟﺍ",
    "ﺭﻳﺩﻘﺗ",
    "ﻁﺎﻘﻧ",
    "ﺔﺟﺭﺩ",
    "ﻯﺭﻐﺻ",
    "ﻰﻣﻅﻋ",
    "ﺕﺎﻋﺎﺳﻟﺍ",
    "ﺭﺭﻘﻣﻟﺍ ﻡﺳﺇ",
    "ﺭﺭﻘﻣﻟﺍ ﺩﻭﻛ",
    "ﻡ",
]


def _extract_matching_table(table: list[list[str | None]]) -> pd.DataFrame | None:
    if not table or table[0] != STD_HEADER:
        return None
    return pd.DataFrame(table[1:], columns=STD_HEADER)


def extract_tables(pdf_stream: io.BytesIO) -> list[pd.DataFrame]:
    extracted: list[pd.DataFrame] = []
    with pdfplumber.open(pdf_stream) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                df = _extract_matching_table(table)
                if df is not None:
                    extracted.append(df)
    return extracted
