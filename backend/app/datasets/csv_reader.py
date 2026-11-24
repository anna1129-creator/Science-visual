import codecs
import csv
import io
import math
from dataclasses import dataclass

import numpy as np

from app.datasets.issues import DataError, Issues
from app.datasets.units import split_header

ENCODINGS = ("utf-8-sig", "cp949")
DELIMITERS = ",;\t"
SNIFF_CHARS = 65536
MAX_RAGGED_RATIO = 0.5
EXAMPLES = 5
COORD_SETS = (
    ("x", "y", "z"),
    ("points:0", "points:1", "points:2"),
    ("coordinates:0", "coordinates:1", "coordinates:2"),
    ("coordsx", "coordsy", "coordsz"),
)
TIME_NAMES = ("time", "timestep", "time_step")
TIME_SHORT = "t"


@dataclass
class Column:
    """CSV 열 하나. 빈칸 · 글자는 NaN 으로 두고 따로 센다."""

    index: int
    header: str
    name: str
    unit: str | None
    values: np.ndarray
    empty_count: int
    nan_count: int
    inf_count: int
    text_count: int
    first_text_row: int | None

    @property
    def numeric(self) -> bool:
        """글자 없이 숫자가 하나라도 있는 열."""
        return self.text_count == 0 and self.empty_count < len(self.values)


@dataclass
class ParsedCsv:
    """읽은 CSV."""

    columns: list[Column]
    row_count: int
    ragged_count: int
    ragged_lines: list[int]
    blank_rows: int


def decode(raw: bytes) -> tuple[str, str]:
    """UTF-8 → CP949 순서로 글자 풀기."""
    for encoding in ENCODINGS:
        try:
            return raw.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise DataError("csv_encoding", tried=list(ENCODINGS))


def decode_head(raw: bytes, encoding: str) -> str:
    """앞부분만 풀기(잘린 글자는 버림)."""
    return codecs.getincrementaldecoder(encoding)(errors="ignore").decode(raw, final=False)


def sniff_delimiter(text: str) -> str:
    """쉼표 · 세미콜론 · 탭 중 구분자 찾기."""
    try:
        return csv.Sniffer().sniff(text[:SNIFF_CHARS], delimiters=DELIMITERS).delimiter
    except csv.Error:
        return ","


def parse_number(cell: str) -> tuple[str, float]:
    """칸 하나 → (empty | number | nan | inf | text, 값)."""
    text = cell.strip()
    if not text:
        return "empty", math.nan
    if "_" in text:
        return "text", math.nan
    try:
        value = float(text)
    except ValueError:
        return "text", math.nan
    if math.isnan(value):
        return "nan", value
    if math.isinf(value):
        return "inf", value
    return "number", value


def _column(index: int, header: str, name: str, cells: list[str]) -> Column:
    """칸 목록 → 열."""
    values = np.empty(len(cells), dtype=np.float64)
    counts = {"empty": 0, "nan": 0, "inf": 0, "text": 0, "number": 0}
    first_text = None
    for row, cell in enumerate(cells):
        kind, value = parse_number(cell)
        counts[kind] += 1
        values[row] = value
        if kind == "text" and first_text is None:
            first_text = row + 1
    _, unit = split_header(header)
    return Column(index, header, name, unit, values, counts["empty"], counts["nan"], counts["inf"], counts["text"], first_text)


def _rows(text: str, delimiter: str):
    """빈 줄을 뺀 (줄 번호, 칸들)."""
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    try:
        for row in reader:
            yield reader.line_num, row
    except csv.Error as exc:
        raise DataError("csv_malformed", line=reader.line_num, reason=str(exc)[:120]) from exc


def parse(text: str, delimiter: str, issues: Issues) -> ParsedCsv:
    """CSV 글 → 열. 줄 길이가 다른 줄은 빼고 알린다."""
    rows = _rows(text, delimiter)
    header = None
    for _, row in rows:
        if any(c.strip() for c in row):
            header = [c.strip() for c in row]
            break
    if header is None:
        raise DataError("csv_empty")
    width = len(header)
    cells: list[list[str]] = [[] for _ in range(width)]
    ragged_lines: list[int] = []
    ragged = blank = kept = 0
    for line, row in rows:
        if not any(c.strip() for c in row):
            blank += 1
            continue
        if len(row) > width and not any(c.strip() for c in row[width:]):
            row = row[:width]
        if len(row) != width:
            ragged += 1
            if len(ragged_lines) < EXAMPLES:
                ragged_lines.append(line)
            continue
        kept += 1
        for i, cell in enumerate(row):
            cells[i].append(cell)
    if kept == 0:
        raise DataError("csv_no_rows")
    if ragged and ragged / (ragged + kept) > MAX_RAGGED_RATIO:
        raise DataError("csv_inconsistent_rows", count=ragged, lines=ragged_lines)
    if ragged:
        issues.warning("csv_ragged_rows", count=ragged, lines=ragged_lines)
    columns = _named_columns(header, cells, issues)
    return ParsedCsv(columns, kept, ragged, ragged_lines, blank)


def _named_columns(header: list[str], cells: list[list[str]], issues: Issues) -> list[Column]:
    """머리글 정리. 이름 없는 빈 열은 버리고, 이름이 겹치면 실패."""
    columns = []
    for i, (head, column_cells) in enumerate(zip(header, cells)):
        has_values = any(c.strip() for c in column_cells)
        if not head:
            if not has_values:
                issues.info("csv_empty_column_dropped", position=i + 1)
                continue
            head = f"column_{i + 1}"
            issues.warning("csv_unnamed_column", position=i + 1, name=head)
        name, _ = split_header(head)
        columns.append(_column(i, head, name, column_cells))
    names = [c.name for c in columns]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise DataError("csv_duplicate_columns", names=duplicates)
    for col in columns:
        if col.empty_count == len(col.values):
            issues.warning("csv_empty_column", name=col.name)
        elif col.text_count:
            issues.warning("csv_text_values", name=col.name, count=col.text_count, first_row=col.first_text_row)
    return columns


def detect_coordinates(columns: list[Column]) -> dict:
    """x · y · (z) 열 찾기. 못 찾으면 모두 None."""
    numeric = {c.name.lower(): c.name for c in columns if c.numeric}
    for xs, ys, zs in COORD_SETS:
        if xs in numeric and ys in numeric:
            return {"x": numeric[xs], "y": numeric[ys], "z": numeric.get(zs)}
    return {"x": None, "y": None, "z": None}


def check_mapping(columns: list[Column], mapping: dict) -> dict:
    """사용자가 고른 좌표 · 시간 열 검사."""
    numeric = {c.name for c in columns if c.numeric}
    chosen = {axis: mapping.get(axis) for axis in ("x", "y", "z", "time")}
    for axis in ("x", "y"):
        if not chosen[axis]:
            raise DataError("mapping_axis_required", axis=axis)
    for axis, name in chosen.items():
        if name is not None and name not in numeric:
            raise DataError("mapping_column_invalid", axis=axis, column=name)
    used = [n for n in chosen.values() if n]
    if len(used) != len(set(used)):
        raise DataError("mapping_duplicate", columns=used)
    return chosen


def is_time_name(name: str) -> bool:
    """시간 열 이름인지. 한 글자는 소문자 t 만(대문자 T 는 보통 온도)."""
    return name == TIME_SHORT or name.lower() in TIME_NAMES


def detect_time(columns: list[Column], coordinates: dict) -> Column | None:
    """시간 열 찾기(좌표 열은 제외)."""
    used = {v for k, v in coordinates.items() if k != "time"}
    for col in columns:
        if col.numeric and is_time_name(col.name) and col.name not in used:
            return col
    return None
