"""AI 영상 · 이미지(Google Gemini API) — 과학 구조가 아닌 배경 · 전환 · 표지용. 과학 구조는 늘 Blender 로 그린다.

가격(2026-11-26 aistudio.google.com/docs/pricing 에서 확인, 바뀌면 여기와 비용 화면에서 고친다):
- gemini-omni-1.2-flash(영상): 입력 $1.50 / 1M 토큰, 영상 출력 $12.00 / 1M 토큰, 출력 토큰 = 초당 360p 1,931 · 720p 5,792 · 1080p 8,688 · 4K 17,376.
  유료 등급만(무료 없음). 길이 3~15 초, 16:9 · 9:16.
- gemini-3.1-flash-image(이미지): 입력 $0.50 / 1M, 이미지 한 장 0.5K $0.045 · 1K $0.067 · 2K $0.101 · 4K $0.151.
- Veo · Imagen 은 Gemini API 에서 종료됨(Veo 3.1 Preview 2026-10-22). 업스케일 기능은 Gemini API 에 없음.
- 만든 영상 · 이미지에는 SynthID 워터마크가 들어간다(공식 문서).
"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

CHECKED = "2026-11-26"
SOURCE = f"Gemini API pricing page (aistudio.google.com/docs/pricing), checked {CHECKED}"
VIDEO_MODEL = "gemini-omni-1.2-flash"
IMAGE_MODEL = "gemini-3.1-flash-image"
VIDEO_TOKENS_PER_SECOND = {"360p": 1931, "720p": 5792, "1080p": 8688, "4k": 17376}
VIDEO_OUTPUT_PER_M = 12.00
VIDEO_INPUT_PER_M = 1.50
IMAGE_PRICE = {"0.5K": 0.045, "1K": 0.067, "2K": 0.101, "4K": 0.151}
IMAGE_INPUT_PER_M = 0.50
PROMPT_MARGIN = 2.0  # 글자 → 토큰 수를 정확히 모르니 입력 토큰을 넉넉히(글자 수의 두 배)
SAFETY_NOTE = ("Background / transition footage only — not a scientific structure. "
               "No molecules, particles, measured data, text, numbers or labels.")


def video_cost(seconds: int, resolution: str, prompt: str) -> dict:
    """공식 계산식: 출력 토큰 = 초 × 초당 토큰, 요금 = 출력 토큰 × $12/1M (+ 입력 텍스트)."""
    out_tokens = seconds * VIDEO_TOKENS_PER_SECOND[resolution]
    in_tokens = int(len(prompt) * PROMPT_MARGIN) + 50
    usd = out_tokens / 1e6 * VIDEO_OUTPUT_PER_M + in_tokens / 1e6 * VIDEO_INPUT_PER_M
    return {"output_tokens": out_tokens, "input_tokens": in_tokens, "usd": round(usd, 4)}


def image_cost(size: str, prompt: str, count: int = 1) -> dict:
    in_tokens = int(len(prompt) * PROMPT_MARGIN) + 50
    usd = IMAGE_PRICE[size] * count + in_tokens / 1e6 * IMAGE_INPUT_PER_M
    return {"input_tokens": in_tokens, "usd": round(usd, 4)}


def spec_extra(kind: str, params: dict) -> dict:
    """승인 대상(이 값이 바뀌면 다시 승인)."""
    return {"kind": kind, **{k: params[k] for k in sorted(params)}}


def generate_video(client, prompt: str, seconds: int, resolution: str, aspect: str, image: bytes | None = None,
                   image_mime: str = "image/png") -> tuple[bytes, dict]:
    """Gemini Omni 로 영상 하나(mp4 바이트, 사용량)."""
    text = f"{prompt}\n\n{SAFETY_NOTE}"
    content = text if image is None else [{"type": "image", "data": base64.b64encode(image).decode("ascii"), "mime_type": image_mime},
                                          {"type": "text", "text": text}]
    interaction = client.interactions.create(model=VIDEO_MODEL, input=content,
                                             response_format={"type": "video", "duration": f"{int(seconds)}s", "resolution": resolution,
                                                              "aspect_ratio": aspect})
    data = base64.b64decode(interaction.output_video.data)
    return data, _usage(interaction)


def generate_image(client, prompt: str, size: str, aspect: str) -> tuple[bytes, dict]:
    """Gemini 이미지(Nano Banana 2) 한 장(png 바이트, 사용량)."""
    interaction = client.interactions.create(model=IMAGE_MODEL, input=f"{prompt}\n\n{SAFETY_NOTE}",
                                             response_format={"type": "image", "mime_type": "image/png", "aspect_ratio": aspect, "image_size": size})
    return base64.b64decode(interaction.output_image.data), _usage(interaction)


def _usage(interaction) -> dict:
    usage = getattr(interaction, "usage", None)
    if usage is None:
        return {}
    out = {}
    for name in ("input_tokens", "output_tokens", "total_input_tokens", "total_output_tokens"):
        value = getattr(usage, name, None)
        if isinstance(value, int):
            out[name] = value
    return out


def store(folder: Path, kind: str, data: bytes, meta: dict) -> dict:
    """프로젝트 AI 생성물 폴더에 저장(파일 + 설명 json). 파일 이름은 내용 해시."""
    folder.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(data).hexdigest()[:16]
    ext = "mp4" if kind == "video" else "png"
    path = folder / f"{kind}_{digest}.{ext}"
    path.write_bytes(data)
    info = {"id": path.stem, "kind": kind, "file": path.name, "bytes": len(data), "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "ai_generated": True, "watermark": "SynthID (Google)", **meta}
    (folder / f"{path.stem}.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return info


def listing(folder: Path) -> list[dict]:
    if not folder.is_dir():
        return []
    items = []
    for meta in sorted(folder.glob("*.json")):
        try:
            items.append(json.loads(meta.read_text(encoding="utf-8")))
        except ValueError:
            continue
    return sorted(items, key=lambda m: m.get("created_at", ""), reverse=True)
