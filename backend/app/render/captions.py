"""자막 · 제목을 프레임 그림 위에 얹기(렌더 뒤, 영상으로 묶기 전).

표준 라이브러리 + Pillow 만 쓴다(클라우드 작업 svs_worker.py 도 같은 파일을 쓴다).
- 나타나고 사라질 때 FADE 초 동안 서서히(화면 evaluate.ts 의 captionsAt 와 같은 규칙).
- 글꼴은 이 컴퓨터에 있는 한글 글꼴을 찾아 쓴다. 없으면 Pillow 기본 글꼴(영문만)이고 보고서에 남긴다.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

FADE = 0.4
FONT_CANDIDATES = {
    "regular": [
        "C:/Windows/Fonts/malgun.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ],
    "bold": [
        "C:/Windows/Fonts/malgunbd.ttf",
        "/System/Library/Fonts/AppleSDGothicNeo.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ],
}


def active(captions: list[dict], t: float) -> list[dict]:
    """시각 t 에 보이는 자막과 불투명도(0~1). 시작 · 끝에서 FADE 초 동안 서서히."""
    shown = []
    for c in captions:
        start, end = float(c["start"]), float(c["end"])
        if not start <= t < end:
            continue
        fade = min(FADE, (end - start) / 2)
        alpha = 1.0 if fade <= 0 else min(1.0, (t - start) / fade, (end - t) / fade)
        shown.append({"title": c["title"], "subtitle": c.get("subtitle", ""), "place": c.get("place", "lower_left"),
                      "alpha": round(max(0.0, alpha), 4)})
    return shown


def find_font(weight: str) -> str | None:
    """있는 글꼴 경로 하나(없으면 None)."""
    for path in FONT_CANDIDATES[weight]:
        if os.path.isfile(path):
            return path
    return None


def _font(weight: str, size: int):
    from PIL import ImageFont

    path = find_font(weight)
    if path is None:
        return ImageFont.load_default()
    return ImageFont.truetype(path, size)


def burn(path: Path, items: list[dict]) -> None:
    """그림 한 장에 자막 얹기(제자리). 투명 배경 그림은 투명도를 지킨다."""
    if not items:
        return
    from PIL import Image, ImageDraw

    image = Image.open(path)
    image.load()
    mode = image.mode
    base = image.convert("RGBA")
    w, h = base.size
    unit = h / 1080
    title_font = _font("bold", max(10, round(46 * unit)))
    sub_font = _font("regular", max(8, round(26 * unit)))
    margin_x, margin_y = round(96 * unit), round(84 * unit)
    gap = round(12 * unit)
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    stack = {"lower_left": 0, "lower_center": 0, "upper_left": 0, "upper_right": 0}
    for item in items:
        a = item["alpha"]
        lines = [(item["title"], title_font, (255, 255, 255)), *([(item["subtitle"], sub_font, (196, 214, 240))] if item["subtitle"] else [])]
        sizes = [draw.textbbox((0, 0), text, font=font) for text, font, _ in lines]
        block_h = sum(b[3] - b[1] for b in sizes) + gap * (len(lines) - 1)
        place = item["place"]
        if place in ("upper_left", "upper_right"):
            y = margin_y + stack[place]
        else:
            y = h - margin_y - block_h - stack[place]
        stack[place] += block_h + 3 * gap
        if place in ("lower_left", "upper_left"):
            bar_h = block_h
            draw.rectangle([margin_x - round(22 * unit), y + round(4 * unit), margin_x - round(16 * unit), y + bar_h],
                           fill=(122, 176, 255, round(230 * a)))
        for (text, font, color), box in zip(lines, sizes):
            tw = box[2] - box[0]
            x = (w - tw) / 2 if place == "lower_center" else (w - margin_x - tw) if place == "upper_right" else margin_x
            shadow = max(1, round(2 * unit))
            draw.text((x + shadow, y + shadow - box[1]), text, font=font, fill=(0, 0, 0, round(150 * a)))
            draw.text((x, y - box[1]), text, font=font, fill=(*color, round(255 * a)))
            y += box[3] - box[1] + gap
    out = Image.alpha_composite(base, layer)
    if mode != "RGBA":
        out = out.convert(mode if mode in ("RGB", "L") else "RGB")
    out.save(path)


def burn_frames(frames_dir: Path, frames: list[dict], pattern: str = "frame_{index:05d}") -> int:
    """프레임 폴더의 그림마다 그 프레임의 자막을 얹는다. 얹은 그림 수."""
    count = 0
    for index, frame in enumerate(frames):
        items = frame.get("captions") or []
        if not items:
            continue
        for path in frames_dir.glob(pattern.format(index=index) + ".*"):
            burn(path, items)
            count += 1
    return count


def font_report() -> dict:
    """보고서용: 쓴 글꼴(없으면 기본 글꼴 — 한글이 안 나올 수 있음)."""
    return {"title": find_font("bold"), "text": find_font("regular"), "platform": sys.platform}
