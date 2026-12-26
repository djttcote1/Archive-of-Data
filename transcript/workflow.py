import io

import messages
from transcript.calculations import calculate_gpa
from transcript.cleaning import clean_tables
from transcript.extraction import extract_tables
from transcript.formatting import format_results


def process_transcript(pdf_stream: io.BytesIO) -> tuple[str, bool]:
    tables = extract_tables(pdf_stream)
    if not tables:
        return messages.INVALID_TRANSCRIPT_MSG, False

    cleaned = clean_tables(tables)
    if cleaned.empty:
        return messages.INVALID_TRANSCRIPT_MSG, False

    result = calculate_gpa(cleaned)
    return format_results(result), True
