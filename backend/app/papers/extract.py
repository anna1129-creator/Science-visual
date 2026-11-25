"""논문 PDF → Claude API → 구조 값 · 합성 단계(쪽 번호 · 인용 · 근거 종류). 인용은 서버가 PDF 원문과 대조한다.

- PDF 는 저장하지 않고 메모리에서만 보낸다. 보낸 기록(파일 이름 · SHA-256 · 쪽 수 · 토큰 · 요금)은 ai_requests.jsonl 에 남긴다.
- 값마다 근거 종류: stated_in_text(본문 · 표에 적힌 값) · measured_from_figure(그림 축척 막대로 잰 추정값) · not_reported.
- AI 결과는 '제안'이다. 화면에서 사람이 보고 적용해야 장면에 들어간다.
"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from app.papers import quotes

PROMPT_VERSION = "paper-values-2026-11-25"
FIELDS = ("edge", "gap_width", "gap_depth", "corner_radius", "shell_thickness", "seed_diameter", "other")
BASES = ("stated_in_text", "measured_from_figure", "not_reported")
# 1M 토큰당 달러(입력, 출력) — claude-api 문서 2026-11-03 표. 모르는 모델은 요금을 계산하지 않는다.
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "claude-fable-5-2": (8.0, 40.0)}
MAX_OUTPUT_TOKENS = 16000
FALLBACK_BETA = "server-side-fallback-2026-07-01"

SYSTEM = """You extract structural values from a materials-science paper for a 3D model of the particle it describes.
Rules:
- Never guess. If a value is not in the paper, return basis "not_reported" with value null.
- "stated_in_text": the number is written in the text, a table or a caption. "quote" must be copied verbatim (exact characters) from that sentence.
- "measured_from_figure": you estimated it from an image using its scale bar. Say which figure panel and how you measured in "note",
  and copy the caption sentence that gives the scale bar into "quote". These are estimates; say how uncertain they are in "note".
- Units: nanometres for lengths. "page" is the PDF page number (1 = first page of the file).
- Fields: edge = cube edge length of the particle; gap_width = width of the chiral gaps; gap_depth = depth of the gaps;
  corner_radius = rounding of the cube edges; shell_thickness = thickness of any coating (e.g. silica);
  seed_diameter = diameter of a seed left inside; other = anything else important for the 3D shape (name it in "note").
- "steps": the synthesis or fabrication steps in order, with conditions (reagents, temperature, time) exactly as reported, each with a verbatim quote."""

SCHEMA = {
    "type": "object",
    "properties": {
        "values": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field": {"type": "string", "enum": list(FIELDS)},
                    "value": {"type": ["number", "null"]},
                    "unit": {"type": "string"},
                    "basis": {"type": "string", "enum": list(BASES)},
                    "page": {"type": ["integer", "null"]},
                    "figure": {"type": "string"},
                    "quote": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": ["field", "value", "unit", "basis", "page", "figure", "quote", "note"],
                "additionalProperties": False,
            },
        },
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "order": {"type": "integer"},
                    "name": {"type": "string"},
                    "conditions": {"type": "string"},
                    "page": {"type": ["integer", "null"]},
                    "quote": {"type": "string"},
                },
                "required": ["order", "name", "conditions", "page", "quote"],
                "additionalProperties": False,
            },
        },
        "summary": {"type": "string"},
    },
    "required": ["values", "steps", "summary"],
    "additionalProperties": False,
}


def request_messages(pdf: bytes, focus: str) -> list[dict]:
    """보낼 메시지: PDF 문서 블록(글자 앞) + 요청 글."""
    data = base64.standard_b64encode(pdf).decode("ascii")
    ask = "Extract the structural values and the synthesis steps for the 3D model."
    if focus:
        ask += f" Focus on: {focus}"
    return [{"role": "user", "content": [
        {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}},
        {"type": "text", "text": ask},
    ]}]


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """달러 요금(표에 없는 모델은 None)."""
    price = PRICES.get(model)
    if price is None:
        return None
    return round(input_tokens / 1e6 * price[0] + output_tokens / 1e6 * price[1], 4)


async def estimate(client, model: str, pdf: bytes, focus: str) -> dict:
    """보내기 전 견적: 입력 토큰은 count_tokens 로 정확히, 출력은 상한(MAX_OUTPUT_TOKENS)으로 잡은 최대 요금."""
    counted = await client.messages.count_tokens(model=model, system=SYSTEM, messages=request_messages(pdf, focus))
    return {"model": model, "pages": len(quotes.page_texts(pdf)), "input_tokens": counted.input_tokens,
            "max_output_tokens": MAX_OUTPUT_TOKENS, "max_cost_usd": cost_usd(model, counted.input_tokens, MAX_OUTPUT_TOKENS)}


class Refused(Exception):
    """모델이 요청을 거절함(stop_reason = refusal)."""


async def extract(client, model: str, pdf: bytes, focus: str) -> dict:
    """Claude 에 보내고 결과를 돌려준다. 인용마다 verified(원문에 있음) · verified_page 를 붙인다."""
    response = await client.beta.messages.create(
        model=model,
        max_tokens=MAX_OUTPUT_TOKENS,
        system=SYSTEM,
        messages=request_messages(pdf, focus),
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
        betas=[FALLBACK_BETA],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        raise Refused(getattr(response.stop_details, "category", None) if response.stop_details else None)
    text = next((b.text for b in response.content if b.type == "text"), "")
    result = json.loads(text)
    pages = quotes.page_texts(pdf)
    for item in [*result["values"], *result["steps"]]:
        found = quotes.find_quote(item["quote"], pages, item.get("page"))
        item["verified"] = found is not None
        item["verified_page"] = found
    usage = response.usage
    result["usage"] = {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens,
                       "cost_usd": cost_usd(response.model, usage.input_tokens, usage.output_tokens)}
    result["model"] = response.model
    result["request_id"] = getattr(response, "_request_id", None)
    result["prompt_version"] = PROMPT_VERSION
    return result


def log_request(path: Path, *, project_id: int, filename: str, pdf: bytes, result: dict) -> None:
    """보낸 것 기록(내용은 남기지 않고 파일 지문만): 시각 · 프로젝트 · 파일 이름 · SHA-256 · 모델 · 토큰 · 요금 · 요청 번호."""
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "purpose": "paper_values", "project_id": project_id,
              "file": filename, "sha256": hashlib.sha256(pdf).hexdigest(), "bytes": len(pdf), "model": result.get("model"),
              "prompt_version": PROMPT_VERSION, "usage": result.get("usage"), "request_id": result.get("request_id")}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
