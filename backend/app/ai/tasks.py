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

MAX_OUTPUT = {"summary": 8000, "narration": 4000, "accuracy_check": 8000, "figure_analysis": 4000, "quality_review": 6000}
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
    "quality_review": "Review frames from a scientific 3D video for visual quality (lighting, camera framing, model artefacts, render noise, "
                      "caption readability, composition). Be specific and practical; do not comment on scientific content.",
}


def messages(task: str, *, payload: dict, pdf: bytes | None, images: list[tuple[bytes, str]]) -> list[dict]:
    content: list[dict] = []
    if pdf is not None:
        content.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": base64.standard_b64encode(pdf).decode("ascii")}})
    for data, mime in images:
        content.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": base64.standard_b64encode(data).decode("ascii")}})
    content.append({"type": "text", "text": json.dumps(payload, ensure_ascii=False)[:20000]})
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
        for key in ("concepts", "structures", "issues"):
            for item in result.get(key, []):
                found = quotes.find_quote(item.get("quote", ""), pages, item.get("page"))
                item["verified"], item["verified_page"] = found is not None, found
    return result
