from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse, urlunparse


FILE_LINK_HEADER = "file link"
MAX_INPUT_LIST_FILE_BYTES = 50 * 1024 * 1024
MAX_INPUT_LIST_SCAN_COLUMNS = 200
MAX_INPUT_LIST_SCAN_ROWS = 5000
MAX_INPUT_LIST_CELL_CHARS = 4096
INPUT_HEADER_ALIASES = {
    FILE_LINK_HEADER,
    "file",
    "filename",
    "filing",
    "filing link",
    "filing url",
    "html",
    "html file",
    "html link",
    "link",
    "local path",
    "path",
    "sec link",
    "sec url",
    "source",
    "source file",
    "source link",
    "source path",
    "url",
}
SUPPORTED_INPUT_FILE_SUFFIXES = {".csv", ".xlsx"}
SUPPORTED_LOCAL_HTML_SUFFIXES = {".htm", ".html"}


@dataclass(frozen=True)
class InputRecord:
    source_value: str
    source_kind: str
    display_title: str
    row_number: int | None = None
    source_file: str | None = None
    source_column: str | None = None


def input_records_from_sources(
    *,
    direct_values: list[str] | tuple[str, ...] = (),
    input_files: list[str] | tuple[str, ...] = (),
) -> list[InputRecord]:
    records: list[InputRecord] = []
    records.extend(input_records_from_values(direct_values))
    for input_file in input_files:
        records.extend(input_records_from_file(input_file))
    return _deduped_input_records(records)


def input_records_from_values(
    values: list[str] | tuple[str, ...],
    *,
    source_file: str | None = None,
    base_dir: Path | None = None,
) -> list[InputRecord]:
    records: list[InputRecord] = []
    for index, value in enumerate(values, start=1):
        clean_value = str(value or "").strip()
        if not clean_value:
            continue
        records.append(
            _input_record_from_value(
                clean_value,
                row_number=index if source_file else None,
                source_file=source_file,
                base_dir=base_dir,
            )
        )
    return records


def input_records_from_file(input_file: str) -> list[InputRecord]:
    path = Path(input_file).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"Input file does not exist: {input_file}")
    _validate_input_file_size(path)
    if path.suffix.lower() == ".csv":
        return _input_records_from_csv(path)
    if path.suffix.lower() == ".xlsx":
        return _input_records_from_xlsx(path)
    raise ValueError(
        f"Unsupported input file type: {path.suffix or '<none>'}. "
        "Use .csv or .xlsx."
    )


def _deduped_input_records(records: list[InputRecord]) -> list[InputRecord]:
    deduped: list[InputRecord] = []
    seen: set[str] = set()
    for record in records:
        key = record.source_value.casefold()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(record)
    return deduped


def _input_records_from_csv(path: Path) -> list[InputRecord]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return _input_records_from_table(
            _bounded_table_rows(csv.reader(handle), path),
            path,
        )


def _input_records_from_xlsx(path: Path) -> list[InputRecord]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("Reading .xlsx input files requires openpyxl.") from exc

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        worksheet = workbook.active
        return _input_records_from_table(
            _bounded_table_rows(
                worksheet.iter_rows(
                    values_only=True,
                    max_col=MAX_INPUT_LIST_SCAN_COLUMNS,
                ),
                path,
            ),
            path,
        )
    finally:
        workbook.close()


def _validate_input_file_size(path: Path) -> None:
    try:
        file_size = path.stat().st_size
    except OSError:
        return
    if file_size > MAX_INPUT_LIST_FILE_BYTES:
        max_mb = MAX_INPUT_LIST_FILE_BYTES // (1024 * 1024)
        raise ValueError(
            f"Input file is too large to scan safely: {path.name}. "
            f"Use a file under {max_mb} MB."
        )


def _bounded_table_rows(rows, path: Path) -> list[list[object]]:
    bounded_rows: list[list[object]] = []
    for row in rows:
        bounded_row = list(row)[:MAX_INPUT_LIST_SCAN_COLUMNS]
        if not any(_cell_text(cell) for cell in bounded_row):
            continue
        if len(bounded_rows) >= MAX_INPUT_LIST_SCAN_ROWS:
            raise ValueError(
                f"Input file has more than {MAX_INPUT_LIST_SCAN_ROWS} non-empty rows: "
                f"{path.name}. Split it into smaller input lists."
            )
        bounded_rows.append(bounded_row)
    return bounded_rows


def _input_records_from_table(rows: list[list[object]], path: Path) -> list[InputRecord]:
    rows = [
        list(row)[:MAX_INPUT_LIST_SCAN_COLUMNS]
        for row in rows
        if any(_cell_text(cell) for cell in row)
    ]
    if not rows:
        raise ValueError(f"Input file has no usable rows: {path}")

    detection = _detect_input_column(rows, path)
    if detection is None:
        raise ValueError(
            "Input file must contain at least one public URL or local HTML path "
            f"(.htm or .html): {path}"
        )
    column_index, header_row_index, source_column = detection
    first_data_row = (header_row_index + 1) if header_row_index is not None else 0
    records: list[InputRecord] = []
    for row_index, row in enumerate(rows[first_data_row:], start=first_data_row + 1):
        value = row[column_index] if column_index < len(row) else None
        clean_value = _cell_text(value)
        if not clean_value or _is_repeated_input_header(clean_value):
            continue
        record = _try_input_record_from_value(
            clean_value,
            row_number=row_index,
            source_file=str(path),
            source_column=source_column,
            base_dir=path.parent,
        )
        if record is not None:
            records.append(record)
    if not records:
        raise ValueError(
            "Input file did not contain any usable public URLs or local HTML paths: "
            f"{path}"
        )
    return records


def _detect_input_column(
    rows: list[list[object]],
    path: Path,
) -> tuple[int, int | None, str] | None:
    explicit = _explicit_input_header_column(rows)
    if explicit is not None:
        header_row_index, column_index, header_text = explicit
        return column_index, header_row_index, header_text

    scored_columns = _scored_input_columns(rows, path)
    if not scored_columns:
        return None
    column_index, _valid_count, first_valid_row_index = scored_columns[0]
    header_row_index = _inferred_header_row_index(
        rows,
        column_index=column_index,
        first_valid_row_index=first_valid_row_index,
    )
    if header_row_index is not None:
        source_column = _cell_text(rows[header_row_index][column_index])
    else:
        source_column = _spreadsheet_column_name(column_index)
    return column_index, header_row_index, source_column


def _explicit_input_header_column(rows: list[list[object]]) -> tuple[int, int, str] | None:
    for row_index, row in enumerate(rows[:10]):
        for column_index, value in enumerate(row):
            clean_value = _cell_text(value)
            if _normalized_header(clean_value) in INPUT_HEADER_ALIASES:
                return row_index, column_index, clean_value
    return None


def _scored_input_columns(
    rows: list[list[object]],
    path: Path,
) -> list[tuple[int, int, int]]:
    max_columns = max((len(row) for row in rows), default=0)
    scored: list[tuple[int, int, int]] = []
    for column_index in range(max_columns):
        valid_count = 0
        first_valid_row_index: int | None = None
        for row_index, row in enumerate(rows):
            value = row[column_index] if column_index < len(row) else None
            clean_value = _cell_text(value)
            if not clean_value or _is_repeated_input_header(clean_value):
                continue
            if _try_input_record_from_value(
                clean_value,
                row_number=row_index + 1,
                source_file=str(path),
                source_column=_spreadsheet_column_name(column_index),
                base_dir=path.parent,
            ) is None:
                continue
            valid_count += 1
            if first_valid_row_index is None:
                first_valid_row_index = row_index
        if valid_count and first_valid_row_index is not None:
            scored.append((column_index, valid_count, first_valid_row_index))
    scored.sort(key=lambda item: (-item[1], item[0]))
    return scored


def _inferred_header_row_index(
    rows: list[list[object]],
    *,
    column_index: int,
    first_valid_row_index: int,
) -> int | None:
    if first_valid_row_index <= 0:
        return None
    possible_header_index = first_valid_row_index - 1
    if possible_header_index > 9:
        return None
    row = rows[possible_header_index]
    value = row[column_index] if column_index < len(row) else None
    clean_value = _cell_text(value)
    if not clean_value:
        return None
    return possible_header_index


def _input_record_from_value(
    value: str,
    *,
    row_number: int | None,
    source_file: str | None,
    base_dir: Path | None,
    source_column: str | None = None,
) -> InputRecord:
    source_value = _normalized_source_value(value, base_dir=base_dir)
    source_kind = _source_kind(source_value)
    return InputRecord(
        source_value=source_value,
        source_kind=source_kind,
        display_title=_display_title(source_value),
        row_number=row_number,
        source_file=source_file,
        source_column=source_column,
    )


def _try_input_record_from_value(
    value: str,
    *,
    row_number: int | None,
    source_file: str | None,
    source_column: str | None,
    base_dir: Path | None,
) -> InputRecord | None:
    try:
        return _input_record_from_value(
            value,
            row_number=row_number,
            source_file=source_file,
            source_column=source_column,
            base_dir=base_dir,
        )
    except (FileNotFoundError, ValueError, OSError):
        return None


def _normalized_source_value(value: str, *, base_dir: Path | None) -> str:
    clean_value = value.strip()
    lower_value = clean_value.lower()
    if lower_value.startswith(("http://", "https://")):
        return _normalized_http_source_value(clean_value)
    if lower_value.startswith("file://"):
        parsed = urlparse(clean_value)
        path_text = unquote(parsed.path)
        if path_text.startswith("/") and len(path_text) > 2 and path_text[2] == ":":
            path_text = path_text[1:]
        return str(Path(path_text).resolve())
    if "://" in clean_value:
        raise ValueError(f"Unsupported URL scheme in input value: {value}")

    path = Path(clean_value).expanduser()
    if not path.is_absolute() and base_dir is not None:
        path = base_dir / path
    if path.suffix.lower() not in SUPPORTED_LOCAL_HTML_SUFFIXES:
        raise ValueError(
            f"Local input must be an HTML file (.htm or .html): {clean_value}"
        )
    if not path.exists():
        raise FileNotFoundError(f"Local HTML input does not exist: {path}")
    return str(path.resolve())


def _normalized_http_source_value(value: str) -> str:
    parsed = urlparse(value)
    if (
        parsed.netloc.casefold() == "www.sec.gov"
        and parsed.path == "/ix"
    ):
        query_doc = parse_qs(parsed.query).get("doc", [""])[0].strip()
        if query_doc.startswith("/Archives/"):
            return urlunparse(
                (
                    parsed.scheme.lower() or "https",
                    parsed.netloc.casefold(),
                    query_doc,
                    "",
                    "",
                    "",
                )
            )
    return value


def _source_kind(source_value: str) -> str:
    if source_value.lower().startswith(("http://", "https://")):
        return "url"
    return "local_html"


def _display_title(source_value: str) -> str:
    if source_value.lower().startswith(("http://", "https://")):
        return source_value.rstrip("/").split("/")[-1] or source_value
    return Path(source_value).name


def _normalized_header(value: str) -> str:
    return " ".join(str(value or "").strip().casefold().split())


def _is_repeated_input_header(value: str) -> bool:
    return _normalized_header(value) in INPUT_HEADER_ALIASES


def _cell_text(value: object) -> str:
    text = str(value or "").strip()
    if len(text) > MAX_INPUT_LIST_CELL_CHARS:
        return ""
    return text


def _spreadsheet_column_name(index: int) -> str:
    name = ""
    current = index
    while True:
        current, remainder = divmod(current, 26)
        name = chr(ord("A") + remainder) + name
        if current == 0:
            break
        current -= 1
    return f"Column {name}"
