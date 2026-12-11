"""Claude 로 하는 작업(논문 읽기 · 줄거리 말고 나머지): 요약 · 개념 · 구조 분석, 내레이션, 과학 정확성 검토, 그림 분석, 최종 영상 품질 검토.

- 모두 구조화 출력(JSON 스키마)이고, 견적은 count_tokens(입력 정확) + 출력 상한이다.
- 인용이 있는 결과(요약 · 검토)는 PDF 원문과 대조해 verified 를 붙인다.
- Blender 파이썬 코드 만들기는 하지 않는다: 모델이 쓴 코드를 렌더 컴퓨터에서 그대로 돌리면 무엇이든 할 수 있어 위험하다.
  장면은 정해진 동작만 쓰는 줄거리 → 장면 생성기로 만든다.
"""

from __future__ import annotations

import base64
import json

from app.papers import quotes

MAX_OUTPUT = {"summary": 8000, "narration": 4000, "accuracy_check": 8000, "figure_analysis": 4000, "quality_review": 6000,
              "data_columns": 4000, "sim_conditions": 6000, "edit_by_words": 3000,
              "text_to_chart": 8000, "text_to_schematic": 6000, "text_to_scene": 8000}
# 글로 만들기(글 → 그래프 · 모식도 · 3D 장면). 말로 고치기처럼 보낼 때마다 요금 승인.
FROM_TEXT = ("text_to_chart", "text_to_schematic", "text_to_scene")
TASKS = tuple(MAX_OUTPUT)

_QUOTED = {"type": "object", "properties": {"text": {"type": "string"}, "page": {"type": ["integer", "null"]}, "quote": {"type": "string"}},
           "required": ["text", "page", "quote"], "additionalProperties": False}


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


SCHEMAS = {
    "summary": _obj({"summary": {"type": "string"}, "concepts": {"type": "array", "items": _QUOTED},
                     "structures": {"type": "array", "items": _QUOTED}, "materials": {"type": "array", "items": {"type": "string"}}}),
    "narration": _obj({"lines": {"type": "array", "items": _obj({"shot": {"type": "integer"}, "text": {"type": "string"}})}}),
    "accuracy_check": _obj({"verdict": {"type": "string", "enum": ["ok", "minor_issues", "major_issues"]},
                            "issues": {"type": "array", "items": _obj({"target": {"type": "string"}, "problem": {"type": "string"},
                                                                       "severity": {"type": "string", "enum": ["low", "medium", "high"]},
                                                                       "suggestion": {"type": "string"}, "page": {"type": ["integer", "null"]},
                                                                       "quote": {"type": "string"}})}}),
    "figure_analysis": _obj({"description": {"type": "string"},
                             "measurements": {"type": "array", "items": _obj({"name": {"type": "string"}, "value": {"type": ["number", "null"]},
                                                                              "unit": {"type": "string"}, "uncertainty": {"type": "string"},
                                                                              "method": {"type": "string"}})}}),
    # 데이터 시각화: 열 이름 · 단위 · 앞 몇 행만 보고 뜻을 짐작 + 그래프 추천(값은 고치지 않음, 사용자가 확인)
    "data_columns": _obj({"columns": {"type": "array", "items": _obj({
                              "key": {"type": "string"}, "meaning": {"type": "string"},
                              "kind": {"type": "string", "enum": ["independent", "measured", "uncertainty", "category", "identifier", "other"]},
                              "unit_guess": {"type": ["string", "null"]}, "needs_confirmation": {"type": "boolean"}})},
                          "recommendations": {"type": "array", "items": _obj({
                              "kind": {"type": "string", "enum": ["line", "scatter", "bar", "histogram", "box"]},
                              "x": {"type": ["string", "null"]}, "y": {"type": "array", "items": {"type": "string"}},
                              "error": {"type": ["string", "null"]}, "reason": {"type": "string"}})},
                          "suspicious": {"type": "array", "items": _obj({"key": {"type": "string"}, "problem": {"type": "string"}})}}),
    # 과학 시뮬레이션: 논문에서 계산 조건(모형에 넣을 값)을 쪽 · 인용과 함께. 없으면 null.
    "sim_conditions": _obj({"model": {"type": "string", "enum": ["diffusion2d", "sphere_growth", "none"]},
                            "params": {"type": "array", "items": _obj({
                                "name": {"type": "string"}, "value": {"type": ["number", "null"]}, "unit": {"type": "string"},
                                "basis": {"type": "string", "enum": ["stated_in_text", "measured_from_figure", "not_reported"]},
                                "page": {"type": ["integer", "null"]}, "quote": {"type": "string"}})},
                            "notes": {"type": "string"}}),
    # 말로 고치기: 바꿀 값 목록(JSON 경로 + 값을 JSON 글로). 적용 · 검사는 edit_patch 가 한다.
    "edit_by_words": _obj({"reply": {"type": "string"},
                           "patch": {"type": "array", "items": _obj({"op": {"type": "string", "enum": ["add", "replace", "remove"]},
                                                                      "path": {"type": "string"}, "value_json": {"type": "string"}})}}),
    # 글 → 그래프: 글 속 숫자를 표로(칸마다 원문 인용). 그리는 건 이 표로만.
    "text_to_chart": _obj({"columns": {"type": "array", "items": _obj({"key": {"type": "string"}, "name": {"type": "string"},
                                                                       "unit": {"type": ["string", "null"]},
                                                                       "kind": {"type": "string", "enum": ["number", "text"]}})},
                           "rows": {"type": "array", "items": _obj({"cells": {"type": "array", "items": _obj({
                               "column": {"type": "string"}, "value": {"type": ["number", "null"]}, "label": {"type": ["string", "null"]},
                               "quote": {"type": "string"}, "page": {"type": ["integer", "null"]}})}})},
                           "chart": _obj({"kind": {"type": "string", "enum": ["line", "scatter", "bar", "histogram", "box"]},
                                          "x": {"type": ["string", "null"]}, "y": {"type": "array", "items": {"type": "string"}},
                                          "title": {"type": "string"}}),
                           "notes": {"type": "string"}}),
    # 글 → 모식도: 그림 편집 문서에 레이어를 더하는 값 목록(말로 고치기와 같은 모양)
    "text_to_schematic": _obj({"reply": {"type": "string"},
                               "patch": {"type": "array", "items": _obj({"op": {"type": "string", "enum": ["add", "replace", "remove"]},
                                                                          "path": {"type": "string"}, "value_json": {"type": "string"}})}}),
    # 글 → 3D 장면: 값 목록 + 글에서 온 값마다 출처(경로 · 인용)
    "text_to_scene": _obj({"reply": {"type": "string"},
                           "patch": {"type": "array", "items": _obj({"op": {"type": "string", "enum": ["add", "replace", "remove"]},
                                                                      "path": {"type": "string"}, "value_json": {"type": "string"}})},
                           "sources": {"type": "array", "items": _obj({"path": {"type": "string"}, "quote": {"type": "string"},
                                                                        "page": {"type": ["integer", "null"]}})}}),
    "quality_review": _obj({"overall": {"type": "string"},
                            "items": {"type": "array", "items": _obj({"frame": {"type": "integer"},
                                                                      "category": {"type": "string", "enum": ["lighting", "camera", "model", "noise", "caption", "composition", "other"]},
                                                                      "problem": {"type": "string"}, "suggestion": {"type": "string"}})}}),
}

SYSTEM = {
    "summary": "Summarise this materials-science paper for someone making a 3D explanatory video. Give key scientific concepts and the 3D structures "
               "involved (shapes, sizes, symmetry, chirality), each with the PDF page number (1 = first page of the file) and a verbatim quote. "
               "Never invent values.",
    "narration": "Write calm, precise narration for each shot of a scientific explainer video (one or two short sentences per shot, present tense, "
                 "no hype, no claims beyond what the shot titles and subtitles say). Return one line per shot number (1-based).",
    "accuracy_check": "You check a video storyboard against the paper. List every place where a structure value, process step, condition, figure "
                      "reference or claim disagrees with the paper or is not supported by it. Cite the page and copy a verbatim quote. "
                      "If everything matches, return verdict ok with no issues.",
    "figure_analysis": "Analyse the scientific figure. If there is a scale bar, measure the requested features against it, say how you measured, "
                       "and give a realistic uncertainty. Never guess values that cannot be measured; use null.",
    "data_columns": "You see the column names, units and the first rows of a scientific data table. For each column, say what it most likely "
                    "means and its role (independent variable, measured value, uncertainty, category, identifier). Mark needs_confirmation when "
                    "unsure. Recommend up to 3 charts that show the data honestly. List suspicious columns (mixed units, impossible values). "
                    "Never change, invent or fill in values.",
    "sim_conditions": "Find the conditions needed to compute the process in this paper with one of these models: diffusion2d (2D diffusion of "
                      "a species: params D [m^2/s], size [m], total_time [s], initial_concentration, boundary) or sphere_growth (diffusion-limited "
                      "growth of a spherical particle: params D [m^2/s], molar_volume [m^3/mol], c_bulk [mol/m^3], c_surface [mol/m^3], "
                      "r0 [m], total_time [s]). Give each value with its unit, the PDF page (1 = first page of the file) and a verbatim quote. "
                      "Use null when the paper does not state it; never invent values. Choose model none if neither fits.",
    "edit_by_words": "You edit a document for a scientific figure, chart or video by changing values only. The user writes an instruction; "
                     "the payload has the target, a guide to its fields and the current document. Return a JSON-Patch-like list: op add | "
                     "replace | remove, path as a JSON pointer into the document (use /layers/- or /objects/- to append), value_json = the "
                     "new value encoded as JSON text (empty for remove). Change only what the instruction asks; keep ids and every other "
                     "value; prefer replacing single fields over whole objects. Positions must stay inside the image or near the scene. "
                     "Never invent measured or scientific values (calibration, data, structure sizes). If the instruction cannot be done "
                     "with the allowed fields, return no patch and say why. reply = one short sentence, in the language of the "
                     "instruction, saying what you changed.",
    "text_to_chart": "Extract a data table from the scientific text (or PDF) so it can be plotted. Only use numbers that are written in "
                     "the text; never compute, convert, average, estimate or read values off a figure. For every cell copy the sentence that "
                     "contains the value as quote, verbatim and unchanged (it is checked against the source), and give the PDF page "
                     "(1 = first page of the file) or null for pasted text. Put units in the column unit, not in the value. Use kind text "
                     "for category columns (e.g. sample names) and give their value in label. Suggest one honest chart: kind, x column, "
                     "y columns, a short title. If the user gives an instruction, follow it. If there is nothing to tabulate, return no "
                     "rows and explain in notes, in the language of the text.",
    "text_to_schematic": "You draw a clean scientific schematic (explanatory diagram) on a figure canvas by adding layers only: text labels, "
                         "arrows, lines, rectangles and ellipses. The payload has the description, a guide to the layer fields and the "
                         "current document (its canvas width and height are in context). Return a JSON-Patch-like list that appends layers "
                         "with op add and path /layers/-; value_json = one layer as JSON text. Lay things out on a tidy grid with generous "
                         "margins, keep everything inside the canvas, use at most 4 colours, readable text (size at least 2.5% of the "
                         "canvas height), and arrows for processes or flows. Do not draw data, measured values or scale bars, and do not "
                         "invent numbers that are not in the description. reply = one short sentence, in the language of the "
                         "description, saying what you drew.",
    "text_to_scene": "You build a simple explanatory 3D scene from a scientific text by changing values in the scene document. The payload "
                     "has the text (or a PDF), an optional instruction, a guide to the scene fields and the current scene. Add geometry "
                     "objects (shape kinds box, sphere, plane, helix, tube) with names, sizes, positions, materials and colours, set the "
                     "view, camera and, if asked, animation and captions. Return a JSON-Patch-like list (op add | replace | remove, path "
                     "as a JSON pointer, use /objects/- to append, value_json = the new value as JSON text). Every number that comes from "
                     "the text (a size, count, angle, pitch, handedness, ...) must be listed in sources with the JSON pointer of the value "
                     "after your patch, a verbatim quote containing it and the PDF page (or null). Values you choose for looks (colours, "
                     "camera, positions) need no source. Never invent measured values: if the text does not give a size, use relative "
                     "sizes and say so. reply = one or two short sentences, in the language of the text, saying what you built and what "
                     "was assumed.",
    "quality_review": "Review frames from a scientific 3D video for visual quality (lighting, camera framing, model artefacts, render noise, "
                      "caption readability, composition). Be specific and practical; do not comment on scientific content.",
}


MAX_TEXT = 20000
MAX_EDIT_TEXT = 60000


class PayloadTooLarge(ValueError):
    pass


def text(task: str, payload: dict) -> str:
    """AI 에 보낼 글. 말로 고치기 · 글로 만들기는 안내 + 줄인 문서(끝을 자르면 JSON 이 깨지므로 너무 크면 거절)."""
    if task in FROM_TEXT:
        return _from_text(task, payload)
    if task != "edit_by_words":
        return json.dumps(payload, ensure_ascii=False)[:MAX_TEXT]
    from app.ai import edit_patch

    target = payload["target"]
    doc = edit_patch.compact_scene(payload["doc"]) if target == "scene" else payload["doc"]
    out = json.dumps({"instruction": payload["instruction"], "target": target, "guide": edit_patch.GUIDE[target],
                      "context": payload.get("context") or {}, "document": doc}, ensure_ascii=False)
    if len(out) > MAX_EDIT_TEXT:
        raise PayloadTooLarge(len(out))
    return out


def _from_text(task: str, payload: dict) -> str:
    from app.ai import edit_patch

    body: dict = {"text": payload.get("text") or "", "instruction": payload.get("instruction") or ""}
    if task == "text_to_schematic":
        body = {"description": payload.get("text") or "", "target": "image", "guide": edit_patch.GUIDE["image"],
                "context": payload.get("context") or {}, "document": payload["doc"]}
    elif task == "text_to_scene":
        body.update(target="scene", guide=edit_patch.GUIDE["scene"], context=payload.get("context") or {},
                    document=edit_patch.compact_scene(payload["doc"]))
    out = json.dumps(body, ensure_ascii=False)
    if len(out) > MAX_EDIT_TEXT:
        raise PayloadTooLarge(len(out))
    return out


def messages(task: str, *, payload: dict, pdf: bytes | None, images: list[tuple[bytes, str]]) -> list[dict]:
    content: list[dict] = []
    if pdf is not None:
        content.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.standard_b64encode(pdf).decode("ascii")}})
    for data, mime in images:
        content.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": base64.standard_b64encode(data).decode("ascii")}})
    content.append({"type": "text", "text": text(task, payload)})
    return [{"role": "user", "content": content}]


async def count(client, model: str, task: str, msgs: list[dict]) -> int:
    counted = await client.messages.count_tokens(model=model, system=SYSTEM[task], messages=msgs)
    return int(counted.input_tokens)


async def run(client, model: str, task: str, msgs: list[dict], pdf: bytes | None) -> tuple[dict, dict]:
    response = await client.messages.create(model=model, max_tokens=MAX_OUTPUT[task], system=SYSTEM[task], messages=msgs,
                                            output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMAS[task]}})
    usage = {"input_tokens": int(getattr(response.usage, "input_tokens", 0) or 0), "output_tokens": int(getattr(response.usage, "output_tokens", 0) or 0),
             "model": getattr(response, "model", model)}
    if response.stop_reason == "refusal":
        return {"refused": True}, usage
    text = next((b.text for b in response.content if b.type == "text"), "{}")
    return verify(json.loads(text), pdf), usage


def verify(result: dict, pdf: bytes | None) -> dict:
    """인용이 있는 결과는 PDF 원문과 대조(두 공급자 공통)."""
    if pdf is not None:
        pages = quotes.page_texts(pdf)
        for key in ("concepts", "structures", "issues", "params"):
            for item in result.get(key, []):
                found = quotes.find_quote(item.get("quote", ""), pages, item.get("page"))
                item["verified"], item["verified_page"] = found is not None, found
    return result
