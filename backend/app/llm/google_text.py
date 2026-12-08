"""Google Gemini 텍스트 모델로 논문 · 그림 읽기(Claude 대신 고를 수 있음). 2026-11-26 공식 문서 기준.

- 호출: client.interactions.create(model, input=[document · image · text], system_instruction, response_format={type: text,
  mime_type: application/json, schema}, generation_config={max_output_tokens})
- 토큰 세기: client.models.count_tokens(model, contents) — 입력만. 실패하면 쪽 수로 넉넉히 잡고 '예상치'로 표시.
  count_tokens 는 PDF 를 쪽당 560 으로만 세고 PDF 안의 글자 · 응답 스키마는 빼서, 실제 사용량보다 3~4 배 적게 나왔다
  (2026-12-08 논문 4편: 예상 6,299~9,099 → 실제 15,431~25,376). 실제 ≈ 쪽당 560 + 글자 수 / 3.1~3.5 라서 글자 수 / 3 과
  스키마 글자 수 / 3 을 더해 위로 잡는다(이때는 '예상치').
- 사용량: interaction.usage.total_input_tokens · total_output_tokens · total_thought_tokens(생각 토큰은 출력 요금으로 셈)
- 가격(표준 유료): gemini-4-hydrogen 입력 $1.50 · 출력 $7.50 / 1M 토큰. 무료 등급은 쓰지 않는다(무료 등급 데이터는 제품 개선에 쓰일 수 있어
  아직 발표하지 않은 연구 자료에 맞지 않음 — 유료 키를 쓸 것).
"""

from __future__ import annotations

import asyncio
import base64
import copy
import json

TOKENS_PER_PAGE_MAX = 1120  # 문서: Gemini 4 · 3 은 쪽당 280(낮음) · 560(기본) · 1,120(높음) — 세기 실패 때 가장 큰 값으로
TOKENS_PER_IMAGE_MAX = 258 * 6
CHARS_PER_TOKEN_MIN = 3  # PDF 글자 · 스키마: 논문 4편에서 3.08~3.48 자당 1 토큰 → 3 으로 나눠 조금 넉넉히


def clean_schema(schema: dict) -> dict:
    """Gemini 가 확실히 받는 모양으로: anyOf[{type: X, enum}, {type: null}] → type [X, null] + enum(+None)."""
    out = copy.deepcopy(schema)

    def walk(node):
        if isinstance(node, dict):
            any_of = node.get("anyOf")
            if isinstance(any_of, list) and len(any_of) == 2 and {"type": "null"} in any_of:
                other = next(a for a in any_of if a != {"type": "null"})
                node.pop("anyOf")
                node["type"] = [other.get("type"), "null"]
                if "enum" in other:
                    node["enum"] = [*other["enum"], None]
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(out)
    return out


def _input(pdf: bytes | None, images: list[tuple[bytes, str]], text: str) -> list[dict]:
    parts: list[dict] = []
    if pdf is not None:
        parts.append({"type": "document", "data": base64.b64encode(pdf).decode("ascii"), "mime_type": "application/pdf"})
    for data, mime in images:
        parts.append({"type": "image", "data": base64.b64encode(data).decode("ascii"), "mime_type": mime})
    parts.append({"type": "text", "text": text})
    return parts


async def count(client, model: str, system: str, pdf: bytes | None, images: list[tuple[bytes, str]], text: str, pages: int,
                pdf_chars: int = 0, schema: dict | None = None) -> tuple[int, bool]:
    """입력 토큰. (수, 정확한가). count_tokens 가 빼는 PDF 글자(pdf_chars) · 응답 스키마는 글자 수로 더한다(그러면 예상치).
    count_tokens 가 안 되면 쪽 · 그림 수 × 최대 토큰 + 글자 수로 넉넉히(예상치)."""
    extra = (pdf_chars + (len(json.dumps(schema)) if schema else 0)) // CHARS_PER_TOKEN_MIN
    try:
        from google.genai import types

        contents = []
        if pdf is not None:
            contents.append(types.Part.from_bytes(data=pdf, mime_type="application/pdf"))
        for data, mime in images:
            contents.append(types.Part.from_bytes(data=data, mime_type=mime))
        contents.append(f"{system}\n\n{text}")
        counted = await asyncio.to_thread(client.models.count_tokens, model=model, contents=contents)
        return int(counted.total_tokens) + extra, extra == 0
    except Exception:  # noqa: BLE001 — 세기가 안 되면 넉넉한 예상치
        return pages * TOKENS_PER_PAGE_MAX + len(images) * TOKENS_PER_IMAGE_MAX + (len(system) + len(text)) // 2 + 200 + extra, False


async def generate(client, model: str, system: str, pdf: bytes | None, images: list[tuple[bytes, str]], text: str, schema: dict,
                   max_output: int) -> tuple[str, dict]:
    """JSON 글과 사용량(input_tokens · output_tokens(생각 포함) · model)."""
    interaction = await asyncio.to_thread(
        client.interactions.create, model=model, input=_input(pdf, images, text), system_instruction=system,
        response_format={"type": "text", "mime_type": "application/json", "schema": clean_schema(schema)},
        generation_config={"max_output_tokens": max_output})
    usage = getattr(interaction, "usage", None)
    out = int(getattr(usage, "total_output_tokens", 0) or 0) + int(getattr(usage, "total_thought_tokens", 0) or 0)
    return interaction.output_text or "{}", {"input_tokens": int(getattr(usage, "total_input_tokens", 0) or 0), "output_tokens": out, "model": model}


def parse(text: str) -> dict:
    try:
        return json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        return json.loads(text[start:end + 1]) if start >= 0 and end > start else {}
