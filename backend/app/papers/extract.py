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

from typing import get_args

from pydantic import ValidationError

from app.papers import quotes
from app.storyboard import schema as sb_schema

PROMPT_VERSION = "paper-values-storyboard-2026-12-08b"
FIELDS = ("edge", "gap_width", "gap_depth", "corner_radius", "shell_thickness", "seed_diameter", "other")
BASES = ("stated_in_text", "measured_from_figure", "not_reported")
# 1M 토큰당 달러(입력, 출력) — claude-api 문서 2026-11-03 표. 모르는 모델은 요금을 계산하지 않는다.
PRICES = {"claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50), "claude-fable-5-2": (8.0, 40.0),
          "gemini-4-hydrogen": (1.50, 7.50), "gemini-4-neon": (3.00, 15.00), "gemini-3.5-flash-lite": (0.30, 2.50)}
MAX_OUTPUT_TOKENS = 16000


def _usage(response) -> dict:
    usage = getattr(response, "usage", None)
    return {"input_tokens": int(getattr(usage, "input_tokens", 0) or 0), "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
            "model": getattr(response, "model", None)}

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
- "steps": the synthesis or fabrication steps in order, with conditions (reagents, temperature, time) exactly as reported, each with a verbatim quote.
- "storyboard": a short explanatory video plan built ONLY from these parts:
  subject.model: helicoid (cube-like particle with chiral gaps) | particle_helix (nanoparticles on a helix) | rod_stack (twisted rods)
  | gammadion (planar metamaterial) | helix_array (array of helices). Pick the closest; if none fits, still pick one and say so in "summary".
  subject.params: values for the model fields (helicoid: edge, gap_width, gap_depth, corner_radius, shell_thickness;
  particle_helix: particle_diameter, count, turns, helix_radius, pitch, scaffold_diameter; rod_stack: rods, length, diameter, separation, twist),
  each with basis stated_in_text | measured_from_figure | assumed and a verbatim quote when not assumed.
  shots (in order, 3-8 shots, 2-6 s each): intro | coat | etch_to_seed | grow_fill | remove_shell | compare_materials | compare_handedness
  | grow_stages | size_series | compare_variants | note.
  Prefer shots where something visibly changes, using what this paper reports:
  grow_stages = particles grown through intermediate shapes; stages in order, each {shape: sphere | cube | octahedron | rhombic_dodecahedron
  | cuboctahedron | rod | final, size: nm across or null}; "final" is the subject.
  size_series = the same shape made in several sizes; sizes = 2-5 values in nm.
  compare_variants = results that differ by a condition; variants = 2-4 {label: the condition (e.g. "L-GSH", "CTAC"), handedness, material,
  size (nm)}, setting only what differs (null otherwise).
  Use note only when nothing visible changes.
  coat/etch_to_seed/grow_fill/remove_shell are only for helicoid and need the earlier step (etch after coat, grow after etch).
  coat.amount = shell thickness (nm); etch_to_seed.amount = seed radius (nm); grow_fill.metal = grown metal; compare_materials.metals = 2-4 metals.
  Use "note" for steps with no shape change. Titles are short; subtitles give conditions and the figure number. Use only what the paper reports.
  palette: the lighting for a calm documentary-style video of this paper; all four are a black background with the particle picked out by light:
  doc_ink (neutral warm light, quiet and serious), doc_slate (cool blue-grey edge light, technical), doc_ember (warm amber light, organic
  and chemical), doc_moon (cold white top light on pure black, stark and minimal). Pick the one that best suits the paper's subject."""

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
        "storyboard": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "reference": {"type": "string"},
                "subject": {
                    "type": "object",
                    "properties": {
                        "model": {"type": "string", "enum": list(get_args(sb_schema.Model))},
                        "material": {"type": "string", "enum": list(get_args(sb_schema.Metal))},
                        "handedness": {"type": "string", "enum": ["right", "left"]},
                        "params": {"type": "array", "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "value": {"type": "number"},
                                "basis": {"type": "string", "enum": ["stated_in_text", "measured_from_figure", "assumed"]},
                                "page": {"type": ["integer", "null"]},
                                "quote": {"type": "string"},
                            },
                            "required": ["name", "value", "basis", "page", "quote"],
                            "additionalProperties": False,
                        }},
                    },
                    "required": ["model", "material", "handedness", "params"],
                    "additionalProperties": False,
                },
                "shots": {"type": "array", "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": list(get_args(sb_schema.ShotKind))},
                        "duration": {"type": "number"},
                        "title": {"type": "string"},
                        "subtitle": {"type": "string"},
                        "metal": {"anyOf": [{"type": "string", "enum": list(get_args(sb_schema.Metal))}, {"type": "null"}]},
                        "metals": {"type": "array", "items": {"type": "string", "enum": list(get_args(sb_schema.Metal))}},
                        "amount": {"type": ["number", "null"]},
                        "stages": {"type": "array", "items": {
                            "type": "object",
                            "properties": {"shape": {"type": "string", "enum": list(get_args(sb_schema.StageShape))}, "size": {"type": ["number", "null"]}},
                            "required": ["shape", "size"], "additionalProperties": False}},
                        "sizes": {"type": "array", "items": {"type": "number"}},
                        "variants": {"type": "array", "items": {
                            "type": "object",
                            "properties": {"label": {"type": "string"},
                                           "handedness": {"anyOf": [{"type": "string", "enum": ["right", "left"]}, {"type": "null"}]},
                                           "material": {"anyOf": [{"type": "string", "enum": list(get_args(sb_schema.Metal))}, {"type": "null"}]},
                                           "size": {"type": ["number", "null"]}},
                            "required": ["label", "handedness", "material", "size"], "additionalProperties": False}},
                        "page": {"type": ["integer", "null"]},
                        "quote": {"type": "string"},
                    },
                    "required": ["kind", "duration", "title", "subtitle", "metal", "metals", "amount", "stages", "sizes", "variants", "page", "quote"],
                    "additionalProperties": False,
                }},
                "note": {"type": "string"},
                "palette": {"type": "string", "enum": list(get_args(sb_schema.Palette))},
            },
            "required": ["title", "reference", "subject", "shots", "note", "palette"],
            "additionalProperties": False,
        },
    },
    "required": ["values", "steps", "summary", "storyboard"],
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
    ask = "Extract the structural values and the synthesis steps for the 3D model."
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
    result.setdefault("values", [])
    result.setdefault("steps", [])
    pages = quotes.page_texts(pdf)
    for item in [*result["values"], *result["steps"]]:
        found = quotes.find_quote(item["quote"], pages, item.get("page"))
        item["verified"] = found is not None
        item["verified_page"] = found
    result["storyboard"], result["storyboard_error"], result["storyboard_quotes"] = check_storyboard(result.get("storyboard"), pages)
    result["usage"] = {"input_tokens": usage["input_tokens"], "output_tokens": usage["output_tokens"],
                       "cost_usd": cost_usd(model, usage["input_tokens"], usage["output_tokens"])}
    result["model"] = model
    result["request_id"] = request_id
    result["prompt_version"] = PROMPT_VERSION
    return result


def check_storyboard(raw: dict | None, pages: list[str]) -> tuple[dict | None, str | None, list[dict]]:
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
        if shot.get("amount") is not None and shot["amount"] <= 0:
            shot["amount"] = None
    subject = fixed.get("subject") or {}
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


def log_request(path: Path, *, project_id: int, filename: str, pdf: bytes, result: dict) -> None:
    """보낸 것 기록(내용은 남기지 않고 파일 지문만): 시각 · 프로젝트 · 파일 이름 · SHA-256 · 모델 · 토큰 · 요금 · 요청 번호."""
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "purpose": "paper_values", "project_id": project_id,
              "file": filename, "sha256": hashlib.sha256(pdf).hexdigest(), "bytes": len(pdf), "model": result.get("model"),
              "prompt_version": PROMPT_VERSION, "usage": result.get("usage"), "request_id": result.get("request_id")}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
