"""Simulate monthly deliveries: split a historical CSV into one file per month.

Not part of the pipeline. The pipeline only sees the files in the input folder,
as it would with a real monthly delivery.

Every month file gets the source header and that month's lines byte for byte,
so the import checks see the real source content.

The month files are written to a temporary folder next to out_dir and moved into
out_dir only after the whole source has been split. A broken split leaves out_dir
as it was, so the import never sees part of a delivery.
"""

import csv
import os
import shutil
import tempfile
from pathlib import Path

from dotenv import find_dotenv, load_dotenv

FILE_NAME = "{month}-london-{file_type}.csv"
# Column that holds the month; stop-and-search has a timestamp whose first 7 characters are YYYY-MM.
MONTH_COLUMN = {"street": "Month", "outcomes": "Month", "stop-and-search": "Date"}


def split_file(source: Path, file_type: str, out_dir: Path) -> dict[str, int]:
    """Write one file per month into out_dir; return the number of rows per month.

    A file of the same name already in out_dir is replaced; other files stay.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    # Same parent, so the same file system: the moves below are renames.
    staging = Path(tempfile.mkdtemp(prefix=".split-", dir=out_dir.parent))
    try:
        counts = _write_months(source, file_type, staging)
        for path in staging.iterdir():
            path.replace(out_dir / path.name)
    finally:
        shutil.rmtree(staging)
    return counts


def _write_months(source: Path, file_type: str, target: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    outputs = {}
    try:
        with source.open("rb") as src:
            header = src.readline()
            header_columns = _columns(header)
            month_index = header_columns.index(MONTH_COLUMN[file_type])
            # Line 1 is the header. Profiling found that every record fits on one physical line.
            # A quoted line break shows as an open quote (an odd number of '"', since a
            # quote inside a value is doubled) or as a wrong field count.
            for line_number, line in enumerate(src, start=2):
                if line.count(b'"') % 2:
                    raise ValueError(
                        f"{source.name} line {line_number}: unclosed quote, "
                        "a record may span several lines"
                    )
                columns = _columns(line)
                if len(columns) != len(header_columns):
                    raise ValueError(
                        f"{source.name} line {line_number}: {len(columns)} fields, "
                        f"header has {len(header_columns)} (multi-line record?)"
                    )
                month = columns[month_index][:7]
                if month not in outputs:
                    path = target / FILE_NAME.format(month=month, file_type=file_type)
                    outputs[month] = path.open("wb")
                    outputs[month].write(header)
                    counts[month] = 0
                outputs[month].write(line)
                counts[month] += 1
    finally:
        for out in outputs.values():
            out.close()
    return counts


def _columns(line: bytes) -> list[str]:
    return next(csv.reader([line.decode("utf-8")]))


def main() -> None:
    """Split the three source files in DATA_DIR/raw into DATA_DIR/incoming."""
    load_dotenv(find_dotenv(usecwd=True))
    data_dir = Path(os.environ.get("DATA_DIR", "data"))
    for file_type in MONTH_COLUMN:
        counts = split_file(
            data_dir / "raw" / f"london-{file_type}.csv", file_type, data_dir / "incoming"
        )
        print(f"{file_type}: {len(counts)} files, {sum(counts.values())} rows")


if __name__ == "__main__":
    main()
