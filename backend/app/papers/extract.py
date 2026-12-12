"""논문 PDF → Claude API → 구조 값 · 합성 단계(쪽 번호 · 인용 · 근거 종류). 인용은 서버가 PDF 원문과 대조한다.

- PDF 는 저장하지 않고 메모리에서만 보낸다. 보낸 기록(파일 이름 · SHA-256 · 쪽 수 · 토큰 · 요금)은 ai_requests.jsonl 에 남긴다.
- 구조는 정해진 모형에서 고르지 않는다: AI 가 값 · 부품으로 직접 조립하고(app/composed), 서버는 부품마다 검사한다.
- 값마다 근거 종류: stated_in_text(본문 · 표에 적힌 값) · measured_from_figure(그림 축척 막대로 잰 추정값) · not_reported.
- AI 결과는 '제안'이다. 화면에서 사람이 보고 적용해야 장면에 들어간다.
"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from typing import get_args

from pydantic import ValidationError

from app.composed import reader as composed_reader
from app.papers import quotes
from app.storyboard import schema as sb_schema

PROMPT_VERSION = "paper-parts-storyboard-2026-12-12"
FIELDS = ("edge", "gap_width", "gap_depth", "corner_radius", "shell_thickness", "seed_diameter", "other")
BASES = ("stated_in_text", "measured_from_figure", "not_reported")
# 1M 토큰당 달러(입력, 출력) — claude-api 문서 2026-11-03 표. 모르는 모델은 요금을 계산하지 않는다.
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "claude-fable-5-2": (8.0, 40.0),
          "gemini-4-hydrogen": (1.50, 7.50), "gemini-4-neon": (3.00, 15.00), "gemini-3.5-flash-lite": (0.30, 2.50)}
MAX_OUTPUT_TOKENS = 24000  # 부품으로 적은 구조까지(생각 토큰 포함)


def _usage(response) -> dict:
    usage = getattr(response, "usage", None)
    return {"input_tokens": int(getattr(usage, "input_tokens", 0) or 0), "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
            "model": getattr(response, "model", None)}

SYSTEM = """You read a scientific paper (any field) and turn it into a 3D structure, its process steps and a video plan.
Rules:
- Never present a guess as fact. If the paper does not give a number the drawing needs, choose a sensible one and mark it "assumed".
- "stated_in_text": the number is written in the text, a table or a caption. "quote" must be copied verbatim (exact characters) from that sentence.
- "measured_from_figure": you estimated it from an image using its scale bar. Name the figure panel in "label"
  and copy the caption sentence that gives the scale bar into "quote".
- Units: nanometres for lengths. "page" is the PDF page number (1 = first page of the file).
""" + composed_reader.PROMPT + """- "steps": the synthesis or fabrication steps in order, with conditions (reagents, temperature, time) exactly as reported, each with a verbatim quote.
""" + composed_reader.STEP_PROMPT + """- "storyboard": a short explanatory video plan built ONLY from these parts:
  subject.model is always "composed": the structure you assembled above. subject.material: the main metal, or Au when there is none.
  shots (in order, 3-8 shots, 2-6 s each): intro | add_parts | remove_parts | show_parts | vary | compare_materials | compare_handedness
  | size_series | compare_variants | note. Prefer shots where something visibly changes, using what this paper reports:
  intro = the finished structure.
  add_parts / remove_parts = parts appear / disappear, parts = part ids in order: layer-by-layer fabrication, coating, loading, template removal, etching, lift-off.
  show_parts = the object changes into exactly these parts (the others disappear): growth through intermediate shapes, where each stage is its own part.
  vary = the same structure with one value changed, side by side; vary_name = a structure value name, vary_values = 2-5 numbers the paper reports.
  compare_materials = the structure in other metals; metals = 2-4 metals. compare_handedness = right and left versions.
  size_series = the whole structure at several sizes; sizes = 2-5 overall widths in nm.
  compare_variants = results that differ by a condition; variants = 2-4 {label: the condition, handedness, material, size (nm)}, setting only what differs (null otherwise).
  Use note only when nothing visible changes.
  Titles are short; subtitles give conditions and the figure number. Use only what the paper reports.
  palette: the lighting for a calm documentary-style video of this paper; all four are a black background with the particle picked out by light:
  doc_ink (neutral warm light, quiet and serious), doc_slate (cool blue-grey edge light, technical), doc_ember (warm amber light, organic
  and chemical), doc_moon (cold white top light on pure black, stark and minimal). Pick the one that best suits the paper's subject."""

# AI 가 고를 수 있는 장면: 조립 구조로 만들 수 있는 것만(헬리코이드 전용 동작 · 정해진 결정 모양은 예전 줄거리에만 남김)
SHOTS = ("intro", "add_parts", "remove_parts", "show_parts", "vary", "compare_materials", "compare_handedness", "size_series", "compare_variants", "note")

SCHEMA = {
    "type": "object",
    "properties": {
        "structure": composed_reader.SCHEMA,
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "order": {"type": "integer"},
                    "name": {"type": "string"},
                    "conditions": {"type": "string"},
                    "parts": {"type": "array", "items": {"type": "string"}},
                    "apparatus": {"type": "string", "enum": list(composed_reader.APPARATUS)},
                    "page": {"type": ["integer", "null"]},
                    "quote": {"type": "string"},
                },
                "required": ["order", "name", "conditions", "parts", "apparatus", "page", "quote"],
                "additionalProperties": False,
            },
        },
        "summary": {"type": "string"},
        "storyboard": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "reference": {"type": "string"},
                "subject": {
                    "type": "object",
                    "properties": {
                        "model": {"type": "string", "enum": ["composed"]},
                        "material": {"type": "string", "enum": list(get_args(sb_schema.Metal))},
                        "handedness": {"type": "string", "enum": ["right", "left"]},
                    },
                    "required": ["model", "material", "handedness"],
                    "additionalProperties": False,
                },
                "shots": {"type": "array", "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": list(SHOTS)},
                        "duration": {"type": "number"},
                        "title": {"type": "string"},
                        "subtitle": {"type": "string"},
                        "metals": {"type": "array", "items": {"type": "string", "enum": list(get_args(sb_schema.Metal))}},
                        "sizes": {"type": "array", "items": {"type": "number"}},
                        "variants": {"type": "array", "items": {
                            "type": "object",
                            "properties": {"label": {"type": "string"},
                                           "handedness": {"anyOf": [{"type": "string", "enum": ["right", "left"]}, {"type": "null"}]},
                                           "material": {"anyOf": [{"type": "string", "enum": list(get_args(sb_schema.Metal))}, {"type": "null"}]},
                                           "size": {"type": ["number", "null"]}},
                            "required": ["label", "handedness", "material", "size"], "additionalProperties": False}},
                        "parts": {"type": "array", "items": {"type": "string"}},
                        "vary_name": {"type": "string"},
                        "vary_values": {"type": "array", "items": {"type": "number"}},
                        "page": {"type": ["integer", "null"]},
                        "quote": {"type": "string"},
                    },
                    "required": ["kind", "duration", "title", "subtitle", "metals", "sizes", "variants",
                                 "parts", "vary_name", "vary_values", "page", "quote"],
                    "additionalProperties": False,
                }},
                "note": {"type": "string"},
                "palette": {"type": "string", "enum": list(get_args(sb_schema.Palette))},
            },
            "required": ["title", "reference", "subject", "shots", "note", "palette"],
            "additionalProperties": False,
        },
    },
    "required": ["structure", "steps", "summary", "storyboard"],
    "additionalProperties": False,
}


def request_messages(pdf: bytes, focus: str) -> list[dict]:
    """보낼 메시지: PDF 문서 블록(글자 앞) + 요청 글."""
    data = base64.standard_b64encode(pdf).decode("ascii")
    ask = "Assemble the 3D structure of this paper from parts, and list its process steps and a video plan."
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
    # 거절 시 다른 모델로 넘기는 fallback 은 쓰지 않는다: 단가가 다른 모델이 돌면 승인한 비용 범위를 넘을 수 있다(비용 통제 규칙)
    response = await client.messages.create(
        model=model,
        max_tokens=MAX_OUTPUT_TOKENS,
        system=SYSTEM,
        messages=request_messages(pdf, focus),
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if response.stop_reason == "refusal":
        raise Refused(getattr(response.stop_details, "category", None) if response.stop_details else None, _usage(response))
    text = next((b.text for b in response.content if b.type == "text"), "")
    usage = response.usage
    return finish(json.loads(text), pdf, {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens},
                  response.model, getattr(response, "_request_id", None))


def ask_text(focus: str) -> str:
    ask = "Assemble the 3D structure of this paper from parts, and list its process steps and a video plan."
    return ask + (f" Focus on: {focus}" if focus else "")


async def estimate_google(client, model: str, pdf: bytes, focus: str) -> dict:
    from app.llm import google_text

    texts = quotes.page_texts(pdf)
    pages = len(texts)
    tokens, exact = await google_text.count(client, model, SYSTEM, pdf, [], ask_text(focus), pages,
                                            pdf_chars=sum(len(t) for t in texts), schema=SCHEMA)
    return {"model": model, "pages": pages, "input_tokens": tokens, "input_exact": exact, "max_output_tokens": MAX_OUTPUT_TOKENS,
            "max_cost_usd": cost_usd(model, tokens, MAX_OUTPUT_TOKENS)}


async def extract_google(client, model: str, pdf: bytes, focus: str) -> dict:
    """Gemini 로 같은 일(같은 스키마 · 같은 인용 대조)."""
    from app.llm import google_text

    text, usage = await google_text.generate(client, model, SYSTEM, pdf, [], ask_text(focus), SCHEMA, MAX_OUTPUT_TOKENS)
    return finish(google_text.parse(text), pdf, usage, model, None)


def finish(result: dict, pdf: bytes, usage: dict, model: str, request_id) -> dict:
    """인용 대조 · 줄거리 검사 · 사용량(두 공급자 공통)."""
    # AI 가 적은 그대로도 남긴다: 검사 방법을 고치면 돈을 다시 내지 않고 finish(raw) 로 되살린다
    raw = json.loads(json.dumps(result))
    result.setdefault("values", [])
    result.setdefault("steps", [])
    pages = quotes.page_texts(pdf)
    for item in [*result["values"], *result["steps"]]:
        found = quotes.find_quote(item["quote"], pages, item.get("page"))
        item["verified"] = found is not None
        item["verified_page"] = found
    composed, result["structure_notes"] = composed_reader.to_composed(result.get("structure"))
    composed_reader.check_quotes(composed, pages)
    composed_reader.step_parts(result["steps"], composed)
    result["structure"] = composed.model_dump() if composed else None
    if composed and not result["values"]:
        result["values"] = values_from(composed)
    result["storyboard"], result["storyboard_error"], result["storyboard_quotes"] = check_storyboard(result.get("storyboard"), pages, result["structure"])
    result["usage"] = {"input_tokens": usage["input_tokens"], "output_tokens": usage["output_tokens"],
                       "cost_usd": cost_usd(model, usage["input_tokens"], usage["output_tokens"])}
    result["model"] = model
    result["request_id"] = request_id
    result["prompt_version"] = PROMPT_VERSION
    result["raw"] = raw
    return result


def check_storyboard(raw: dict | None, pages: list[str], structure: dict | None = None) -> tuple[dict | None, str | None, list[dict]]:
    """AI 줄거리를 서버 형식으로 검사(길이 · 글자 수를 맞추고), 값마다 인용을 원문과 대조."""
    if not raw:
        return None, "storyboard_missing", []
    fixed = json.loads(json.dumps(raw))
    fixed["title"] = (fixed.get("title") or "Untitled")[:160]
    fixed["reference"] = (fixed.get("reference") or "")[:300]
    fixed["note"] = (fixed.get("note") or "Schematic: timing, camera and lighting are not from the paper.")[:240]
    fixed["shots"] = list(fixed.get("shots") or [])[:20]
    for shot in fixed["shots"]:
        shot["duration"] = min(max(float(shot.get("duration") or 3), 1.0), 30.0)
        shot["title"] = (shot.get("title") or shot.get("kind") or "Step")[:120]
        shot["subtitle"] = (shot.get("subtitle") or "")[:240]
        shot["quote"] = (shot.get("quote") or "")[:600]
        shot["metals"] = list(shot.get("metals") or [])[:4]
        shot["stages"] = [{**st, "size": st.get("size") if (st.get("size") or 0) > 0 else None} for st in (shot.get("stages") or [])][:6]
        shot["sizes"] = [v for v in (shot.get("sizes") or []) if isinstance(v, (int, float)) and v > 0][:5]
        shot["variants"] = [{**v, "label": (v.get("label") or "?")[:60], "size": v.get("size") if (v.get("size") or 0) > 0 else None}
                            for v in (shot.get("variants") or [])][:4]
        shot["parts"] = [composed_reader._slug(i) for i in (shot.get("parts") or [])][:20]
        shot["vary_name"] = str(shot.get("vary_name") or "")[:40]
        shot["vary_values"] = list(shot.get("vary_values") or [])[:5]
        if shot.get("amount") is not None and shot["amount"] <= 0:
            shot["amount"] = None
    subject = fixed.get("subject") or {}
    if subject.get("model") == "composed":
        if structure is None:
            return None, "structure_missing", []
        subject["composed"], subject["params"] = structure, []
        subject["handedness"] = structure["handedness"]
        fixed["shots"] = usable_shots(fixed["shots"], structure)
        if not fixed["shots"]:
            return None, "storyboard_missing", []
    subject["params"] = list(subject.get("params") or [])[:30]
    for param in subject["params"]:
        param["quote"] = (param.get("quote") or "")[:600]
    try:
        board = sb_schema.Storyboard.model_validate(fixed).model_dump()
    except ValidationError as exc:
        return None, str(exc)[:500], []
    checks = []
    for param in board["subject"]["params"]:
        found = quotes.find_quote(param["quote"], pages, param["page"]) if param["basis"] != "assumed" else None
        checks.append({"name": param["name"], "basis": param["basis"], "verified": found is not None, "verified_page": found})
    return board, None, checks


def values_from(composed) -> list[dict]:
    """구조의 값 가운데 논문에서 온 것 → 값 목록(보관함 · 값 옮기기 화면이 읽는 모양). 같은 값을 AI 에게 두 번 쓰게 하지 않는다."""
    return [{"field": v.name if v.name in FIELDS else "other", "value": v.value, "unit": v.unit, "basis": v.basis, "page": v.page, "figure": "",
             "quote": v.quote, "note": v.label or v.name, "verified": v.verified, "verified_page": v.page if v.verified else None}
            for v in composed.values if v.basis in BASES]


def usable_shots(shots: list[dict], structure: dict) -> list[dict]:
    """조립 구조로 만들 수 없는 장면(없는 부품 · 값, 헬리코이드 전용 동작)은 자막만 있는 장면으로 바꾼다."""
    ids, names = {p["id"] for p in structure["parts"]}, {v["name"] for v in structure["values"]}
    out = []
    for shot in shots:
        kind = shot.get("kind")
        shot["parts"] = [i for i in shot["parts"] if i in ids]
        broken = (kind in sb_schema.SHELL_SHOTS or (kind in ("add_parts", "remove_parts", "show_parts") and not shot["parts"])
                  or (kind == "vary" and (shot["vary_name"] not in names or len(shot["vary_values"]) < 2)))
        out.append({**shot, "kind": "note"} if broken else shot)
    return out


def log_request(path: Path, *, project_id: int, filename: str, pdf: bytes, result: dict) -> None:
    """보낸 것 기록(내용은 남기지 않고 파일 지문만): 시각 · 프로젝트 · 파일 이름 · SHA-256 · 모델 · 토큰 · 요금 · 요청 번호."""
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "purpose": "paper_values", "project_id": project_id,
              "file": filename, "sha256": hashlib.sha256(pdf).hexdigest(), "bytes": len(pdf), "model": result.get("model"),
              "prompt_version": PROMPT_VERSION, "usage": result.get("usage"), "request_id": result.get("request_id")}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
