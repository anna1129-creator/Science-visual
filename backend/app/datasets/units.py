import copy
import re

HEADER_UNIT = re.compile(r"^(?P<name>.*?\S)\s*[\[(](?P<unit>[^\[\]()]{1,32})[\])]\s*$")
UNIT_CODES = ("units_missing", "length_unit_missing", "coordinate_units_differ")
KEYS_SHOWN = 10


def split_header(header: str) -> tuple[str, str | None]:
    """'pressure [Pa]' → ('pressure', 'Pa')."""
    text = header.strip()
    match = HEADER_UNIT.match(text)
    if match:
        return match["name"].strip(), match["unit"].strip()
    return text, None


def unit_issues(meta: dict) -> list[dict]:
    """단위가 비었거나 맞지 않는 곳 찾기."""
    issues = []
    missing = [v["key"] for v in meta.get("variables", []) if not v.get("unit")]
    if missing:
        issues.append(
            {"level": "warning", "code": "units_missing", "params": {"count": len(missing), "keys": missing[:KEYS_SHOWN]}}
        )
    coords = meta.get("coordinates") or {}
    if coords.get("units_differ"):
        issues.append({"level": "warning", "code": "coordinate_units_differ", "params": {"units": coords["units_differ"]}})
    elif not coords.get("length_unit"):
        issues.append({"level": "warning", "code": "length_unit_missing", "params": {}})
    return issues


def refresh_report(report: dict | None, meta: dict) -> dict:
    """단위를 고친 뒤 단위 관련 문제만 다시 계산."""
    report = copy.deepcopy(report or {"steps": {}, "issues": []})
    fresh = unit_issues(meta)
    report["issues"] = [i for i in report.get("issues", []) if i["code"] not in UNIT_CODES] + fresh
    if "units" in report.get("steps", {}):
        report["steps"]["units"] = "warning" if fresh else "ok"
    return report


def coordinate_unit(units: list[str | None]) -> tuple[str | None, list[str] | None]:
    """좌표 열 단위가 하나로 같으면 그 단위. 다르면 목록."""
    found = sorted({u for u in units if u})
    if len(found) == 1 and all(units):
        return found[0], None
    if len(found) > 1:
        return None, found
    return None, None
