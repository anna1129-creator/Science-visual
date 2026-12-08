"""자막 · 제목을 프레임 그림 위에 얹기(렌더 뒤, 영상으로 묶기 전).

표준 라이브러리 + Pillow 만 쓴다(클라우드 작업 svs_worker.py 도 같은 파일을 쓴다).
- 나타나고 사라질 때 FADE 초 동안 서서히(화면 evaluate.ts 의 captionsAt 와 같은 규칙).
- 글꼴은 이 컴퓨터에 있는 한글 글꼴을 찾아 쓴다. 없으면 Pillow 기본 글꼴(영문만)이고 보고서에 남긴다.
"""

from __future__ import annotations

import math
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


def _matplotlib_font(weight: str) -> str | None:
    """matplotlib 에 들어 있는 DejaVu 글꼴(Colab · Kaggle 처럼 시스템 글꼴이 없는 곳에도 있다. ≥ · ° · μ · ± 포함)."""
    try:
        import matplotlib
    except ImportError:
        return None
    name = "DejaVuSans-Bold.ttf" if weight == "bold" else "DejaVuSans.ttf"
    path = Path(matplotlib.__file__).parent / "mpl-data" / "fonts" / "ttf" / name
    return str(path) if path.is_file() else None


def find_font(weight: str) -> str | None:
    """있는 글꼴 경로 하나(없으면 None). 시스템 글꼴 → matplotlib 의 DejaVu 순서.
    Pillow 기본 글꼴은 ≥ 같은 기호가 없어 □ 로 나오므로 마지막 수단으로만 쓴다."""
    for path in FONT_CANDIDATES[weight]:
        if os.path.isfile(path):
            return path
    return _matplotlib_font(weight)


def wrap(draw, text: str, font, max_width: float) -> list[str]:
    """폭 안에 들어가게 줄 나누기. 낱말 사이(공백)에서 나누고, 한 낱말이 너무 길면 글자 단위로 나눈다."""
    def width(s: str) -> float:
        box = draw.textbbox((0, 0), s, font=font)
        return box[2] - box[0]

    lines: list[str] = []
    current = ""
    for word in text.split(" "):
        candidate = f"{current} {word}" if current else word
        if width(candidate) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = ""
        for ch in word:
            if current and width(current + ch) > max_width:
                lines.append(current)
                current = ch
            else:
                current += ch
    if current or not lines:
        lines.append(current)
    return lines


def _font(weight: str, size: int):
    from PIL import ImageFont

    path = find_font(weight)
    if path is None:
        return ImageFont.load_default()
    return ImageFont.truetype(path, size)


NICE_NM = (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000)


def scale_length(px_per_nm: float, width: int) -> int:
    """축척 막대 길이(nm): 화면 폭의 8~18 % 에 들어가는 깔끔한 값."""
    target = width * 0.12 / px_per_nm
    return min(NICE_NM, key=lambda n: abs(math.log(n / target)))


def burn(path: Path, items: list[dict], overlay: dict | None = None) -> None:
    """그림 한 장에 자막 · 축척 막대 · 장면 전환 어둡기 얹기(제자리). 투명 배경 그림은 투명도를 지킨다."""
    overlay = overlay or {}
    if not items and not overlay.get("px_per_nm") and not overlay.get("fade"):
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
    dark = overlay.get("ink") == "dark"
    title_rgb, sub_rgb, shadow_rgb = ((22, 26, 33), (62, 72, 88), (255, 255, 255)) if dark else ((255, 255, 255), (196, 214, 240), (0, 0, 0))
    for item in items or []:
        a = item["alpha"]
        room = w - 2 * margin_x
        lines = [(line, title_font, title_rgb) for line in wrap(draw, item["title"], title_font, room)]
        if item["subtitle"]:
            lines += [(line, sub_font, sub_rgb) for line in wrap(draw, item["subtitle"], sub_font, room)]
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
            draw.text((x + shadow, y + shadow - box[1]), text, font=font, fill=(*shadow_rgb, round(150 * a)))
            draw.text((x, y - box[1]), text, font=font, fill=(*color, round(255 * a)))
            y += box[3] - box[1] + gap
    if overlay.get("px_per_nm"):
        nm = scale_length(overlay["px_per_nm"], w)
        bar = nm * overlay["px_per_nm"]
        x1, y1 = w - margin_x, h - margin_y
        thick = max(2, round(6 * unit))
        ink = (22, 26, 33, 235) if dark else (255, 255, 255, 235)
        draw.rectangle([x1 - bar, y1 - thick, x1, y1], fill=ink)
        label = f"{nm} nm"
        box = draw.textbbox((0, 0), label, font=sub_font)
        draw.text((x1 - bar / 2 - (box[2] - box[0]) / 2, y1 - thick - gap - (box[3] - box[1]) - box[1]), label, font=sub_font, fill=ink)
    out = Image.alpha_composite(base, layer)
    if overlay.get("fade"):
        black = Image.new("RGBA", base.size, (0, 0, 0, round(255 * min(1.0, overlay["fade"]))))
        out = Image.alpha_composite(out, black)
    if mode != "RGBA":
        out = out.convert(mode if mode in ("RGB", "L") else "RGB")
    out.save(path)


def burn_frames(frames_dir: Path, frames: list[dict], pattern: str = "frame_{index:05d}") -> int:
    """프레임 폴더의 그림마다 그 프레임의 자막을 얹는다. 얹은 그림 수."""
    count = 0
    for index, frame in enumerate(frames):
        items = frame.get("captions") or []
        overlay = frame.get("overlay") or {}
        if not needs_burn(frame):
            continue
        for path in frames_dir.glob(pattern.format(index=index) + ".*"):
            burn(path, items, overlay)
            count += 1
    return count


def needs_burn(frame: dict) -> bool:
    """자막 · 축척 막대 · 어둡기 중 하나라도 있으면 얹는다."""
    overlay = frame.get("overlay") or {}
    return bool(frame.get("captions") or overlay.get("px_per_nm") or overlay.get("fade"))


def font_report() -> dict:
    """보고서용: 쓴 글꼴(없으면 기본 글꼴 — 한글이 안 나올 수 있음)."""
    return {"title": find_font("bold"), "text": find_font("regular"), "platform": sys.platform}
