"""글로 만들기(글 → 그래프 · 3D 장면): AI 가 뽑은 값을 원문과 대조한다.

- 원문은 붙여 넣은 글 또는 PDF(쪽마다). AI 가 낸 인용 문장이 원문에 정말 있는지(quotes.find_quote),
  그리고 그 인용 안에 값이 정말 쓰여 있는지(숫자는 같은 수가 있는지, 글자는 같은 글이 있는지) 본다.
- 확인되지 않은 값은 표 · 장면에 넣지 않는다(화면이 이유와 함께 보여 줌). 숫자는 AI 가 아니라 원문에서 온다.
"""

from __future__ import annotations

import math
import re
import unicodedata

from app.papers import quotes

MAX_SOURCE_TEXT = 30000
MAX_COLUMNS = 20
MAX_ROWS = 500

_MINUS = dict.fromkeys(map(ord, "−–—‒"), "-")
_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
_SCI = re.compile(r"([-+]?\d+(?:\.\d+)?)\s*[×xX*·]\s*10\s*\^?\s*([-+]?\d+)")


def source_pages(pdf_pages: list[str] | None, text: str | None) -> list[str]:
    """대조할 원문: PDF 쪽들, 없으면 붙여 넣은 글 하나."""
    if pdf_pages:
        return pdf_pages
    return [text] if text else []


def numbers_in(quote: str) -> list[float]:
    """인용 속 수(1,234 · 1.2 × 10^3 · 유니코드 빼기 포함)."""
    text = unicodedata.normalize("NFKC", quote).translate(_MINUS)
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)  # 천 단위 쉼표
    out = [float(a) * 10 ** int(b) for a, b in _SCI.findall(text)]
    out += [float(m) for m in _NUMBER.findall(text)]
    return out


def _same(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def value_in_quote(value, quote: str) -> bool:
    """값이 인용 안에 쓰여 있는가. 숫자는 같은 수(부호 무시 안 함), 글자는 띄어쓰기 · 대소문자만 무시하고 같은 글."""
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, (int, float)):
        return any(_same(float(value), n) for n in numbers_in(quote))
    needle = quotes.normalize(str(value))
    return bool(needle) and needle in quotes.normalize(quote)


def _check(value, quote: str, page, pages: list[str]) -> dict:
    """한 값의 대조 결과: verified · verified_page · reason(quote_not_found · value_not_in_quote)."""
    found = quotes.find_quote(quote or "", pages, page if isinstance(page, int) else None) if pages else None
    if found is None:
        return {"verified": False, "verified_page": None, "reason": "quote_not_found"}
    if not value_in_quote(value, quote):
        return {"verified": False, "verified_page": found, "reason": "value_not_in_quote"}
    return {"verified": True, "verified_page": found, "reason": None}


def _key(raw: str, used: set[str]) -> str:
    base = re.sub(r"[^a-z0-9_]+", "_", str(raw).lower()).strip("_")[:40] or "col"
    key, n = base, 2
    while key in used:
        key, n = f"{base}_{n}", n + 1
    used.add(key)
    return key


def check_chart(result: dict, pages: list[str]) -> dict:
    """글 → 그래프 결과 정리: 열 이름 정리, 칸마다 원문 대조, 그래프 추천은 있는 열만."""
    used: set[str] = set()
    rename: dict[str, str] = {}
    columns = []
    for col in (result.get("columns") or [])[:MAX_COLUMNS]:
        if not isinstance(col, dict) or not str(col.get("key", "")).strip():
            continue
        key = _key(col["key"], used)
        rename[str(col["key"])] = key
        unit = col.get("unit")
        columns.append({"key": key, "name": str(col.get("name") or col["key"])[:80], "unit": str(unit)[:30] if unit else None,
                        "kind": "text" if col.get("kind") == "text" else "number"})
    kinds = {c["key"]: c["kind"] for c in columns}
    rows = []
    for row in (result.get("rows") or [])[:MAX_ROWS]:
        cells = {}
        for cell in (row.get("cells") or []) if isinstance(row, dict) else []:
            key = rename.get(str(cell.get("column")))
            if key is None or key in cells:
                continue
            value = cell.get("value") if kinds[key] == "number" else cell.get("label")
            if kinds[key] == "number" and not isinstance(value, (int, float)):
                value = None
            if value is None or (isinstance(value, float) and not math.isfinite(value)):
                continue
            quote = str(cell.get("quote") or "")[:600]
            cells[key] = {"value": value, "quote": quote, "page": cell.get("page") if isinstance(cell.get("page"), int) else None,
                          **_check(value, quote, cell.get("page"), pages)}
        if cells:
            rows.append({"cells": cells})
    chart = result.get("chart") if isinstance(result.get("chart"), dict) else {}
    x = rename.get(str(chart.get("x"))) if chart.get("x") is not None else None
    ys = [rename[str(y)] for y in chart.get("y") or [] if str(y) in rename and rename[str(y)] != x and kinds[rename[str(y)]] == "number"]
    kind = chart.get("kind") if chart.get("kind") in ("line", "scatter", "bar", "histogram", "box") else "scatter"
    counts = [c["verified"] for r in rows for c in r["cells"].values()]
    return {"columns": columns, "rows": rows,
            "chart": {"kind": kind, "x": x, "y": ys[:8], "title": str(chart.get("title") or "")[:200]},
            "notes": str(result.get("notes") or "")[:1000],
            "counts": {"cells": len(counts), "verified": sum(counts)}}


def check_sources(sources: list, pages: list[str], doc: dict) -> list[dict]:
    """글 → 3D 장면의 출처 목록: 경로가 가리키는 지금 값(제안 안)이 인용에 쓰여 있는지까지 본다."""
    out = []
    for item in (sources or [])[:200]:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "")
        value = _lookup(doc, path)
        quote = str(item.get("quote") or "")[:600]
        if isinstance(value, list):  # [x, y, z] 같은 값은 각 수가 모두 인용에 있어야
            check = _check(value[0] if value else None, quote, item.get("page"), pages)
            if check["verified"] and not all(isinstance(v, (int, float)) and value_in_quote(v, quote) for v in value):
                check = {**check, "verified": False, "reason": "value_not_in_quote"}
        else:
            check = _check(value, quote, item.get("page"), pages)
        out.append({"path": path, "value": value, "quote": quote, "page": item.get("page") if isinstance(item.get("page"), int) else None, **check})
    return out


def _lookup(doc, path: str):
    if not path.startswith("/"):
        return None
    node = doc
    for raw in path[1:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        try:
            node = node[int(token)] if isinstance(node, list) else node[token]
        except (KeyError, IndexError, ValueError, TypeError):
            return None
    return node if isinstance(node, (int, float, str, list)) and not isinstance(node, bool) else None
