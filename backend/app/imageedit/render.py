"""그림 파일 편집 결과 만들기: 원본 읽기 → 편집 적용 → 레이어 얹기 → PNG · TIFF · SVG · PDF, 편집 기록(JSON).

- PNG · TIFF: 편집한 픽셀은 그대로 두고, 레이어만 matplotlib 로 투명하게 그려 위에 합친다(원본 픽셀이 다시 샘플링되지 않음).
- SVG · PDF: 편집한 픽셀을 원래 해상도로 넣고, 레이어는 벡터(글자는 글자로 남아 다른 프로그램에서 고칠 수 있음).
"""

import hashlib
import io
from datetime import UTC, datetime
from collections.abc import Callable
from functools import lru_cache
from math import cos, radians, sin
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402
from matplotlib import rc_context  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.font_manager import FontProperties, findfont, get_font  # noqa: E402
from matplotlib.ft2font import FT2Font, LoadFlags  # noqa: E402
from matplotlib.patches import Ellipse, FancyArrowPatch, PathPatch, Polygon, Rectangle  # noqa: E402
from matplotlib.path import Path as MplPath  # noqa: E402
from matplotlib.transforms import Affine2D  # noqa: E402
from PIL import Image  # noqa: E402

from app.figures.compose import _fonts  # noqa: E402
from app.imageedit import pathdata, pixels  # noqa: E402
from app.imageedit.schemas import PARTIAL_OPS  # noqa: E402

MAX_IMAGE_PIXELS = 100_000_000
LINE_HEIGHT = 1.15  # 글자 줄 간격(화면 textSize.ts 와 같게)
CONVERT_MODES = {"P", "PA", "CMYK", "YCbCr", "LAB", "HSV", "RGBX", "La"}
MEDIA = {"png": "image/png", "tiff": "image/tiff", "svg": "image/svg+xml", "pdf": "application/pdf", "json": "application/json"}


class ScaleBarError(ValueError):
    """축척 막대가 있는데 보정(픽셀 크기)이 없음."""


class LayerImageError(ValueError):
    """그림 조각 파일이 없거나 열 수 없음."""


class InsetError(ValueError):
    """확대 삽입의 원래 네모가 그림 밖."""


# 글꼴 이름(앞에서부터 이 컴퓨터에 있는 것). 화면 textSize.ts FONTS 와 같은 순서.
FAMILIES = {"sans": ["DejaVu Sans"], "arial": ["Arial", "Liberation Sans", "DejaVu Sans"], "serif": ["Times New Roman", "DejaVu Serif"]}


def load(path: Path) -> tuple[np.ndarray, dict]:
    """원본 → 8비트 RGBA 배열 + 원본 정보(형식 · 모드 · 크기 · 경고)."""
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    with Image.open(path) as image:
        info = {"format": image.format, "mode": image.mode, "width": image.width, "height": image.height}
        if image.mode in CONVERT_MODES:
            image = image.convert("RGBA")
        array = np.asarray(image)
    rgba, warnings = pixels.to_rgba(array)
    return rgba, {**info, "warnings": warnings}


def source_png(path: Path) -> bytes:
    """화면에서 쓸 원본(브라우저가 TIFF 를 못 열어서 PNG 로)."""
    rgba, _ = load(path)
    buf = io.BytesIO()
    Image.fromarray(rgba, "RGBA").save(buf, format="PNG", compress_level=1)
    return buf.getvalue()


def partial_ops(spec: dict) -> list[dict]:
    return [{"index": i, "kind": op["kind"]} for i, op in enumerate(spec.get("ops", [])) if op["kind"] in PARTIAL_OPS]


def _pt(px: float, dpi: int) -> float:
    """픽셀 → 포인트(그림이 W/dpi 인치이므로 1 픽셀 = 72/dpi 포인트)."""
    return px * 72 / dpi


def scale_bar_pixels(layer: dict, calibration: dict | None) -> float:
    if not calibration:
        raise ScaleBarError("scale bar needs calibration")
    return layer["length"] / calibration["pixel_size"]


def scale_bar_label(layer: dict, calibration: dict) -> str:
    return f"{layer['length']:g} {calibration['unit']}"


@lru_cache(maxsize=32)
def _face_path(font: str, bold: bool, italic: bool) -> str:
    return findfont(FontProperties(family=FAMILIES[font], weight="bold" if bold else "normal", style="italic" if italic else "normal"))


def font_extent(font: str, bold: bool, italic: bool) -> tuple[float, float]:
    """(위쪽 끝 → 밑줄, 밑줄 → 아래쪽 끝), 글자 크기에 대한 비율. 브라우저와 같은 글꼴 값."""
    face = get_font(_face_path(font, bold, italic))
    return face.ascender / face.units_per_EM, -face.descender / face.units_per_EM


@lru_cache(maxsize=1024)
def left_gap(line: str, font: str, bold: bool, italic: bool) -> float:
    """첫 글자의 왼쪽 빈틈, 글자 크기에 대한 비율(글꼴에 없는 글자는 0). get_font 는 가로 값을 8로 나눠 주므로 직접 연다."""
    face = FT2Font(_face_path(font, bold, italic), hinting_factor=1)
    if not line or not face.get_char_index(ord(line[0])):
        return 0.0
    return face.load_char(ord(line[0]), flags=LoadFlags.NO_SCALE).horiBearingX / face.units_per_EM


def _layer_texts(spec: dict) -> list[str]:
    out = [layer["text"] for layer in spec.get("layers", []) if layer["kind"] == "text"]
    if spec.get("calibration"):
        out.append(spec["calibration"]["unit"])
    return out


def inset_source(layer: dict, width: int, height: int) -> tuple[int, int, int, int]:
    """확대 삽입의 원래 네모(정수, 편집 목록과 같은 반올림)."""
    box = pixels._box({"x": layer["sx"], "y": layer["sy"], "w": layer["sw"], "h": layer["sh"]}, width, height)
    if box is None:
        raise InsetError("inset source outside the image")
    return box


def mpl_path(d: str) -> MplPath:
    """d → matplotlib Path(M · L · C · Z)."""
    verts: list[tuple[float, float]] = []
    codes: list[int] = []
    start = (0.0, 0.0)
    for cmd, nums in pathdata.parse(d):
        if cmd == "M":
            start = (nums[0], nums[1])
            verts.append(start)
            codes.append(MplPath.MOVETO)
        elif cmd == "L":
            verts.append((nums[0], nums[1]))
            codes.append(MplPath.LINETO)
        elif cmd == "C":
            verts += [(nums[0], nums[1]), (nums[2], nums[3]), (nums[4], nums[5])]
            codes += [MplPath.CURVE4] * 3
        else:
            verts.append(start)
            codes.append(MplPath.CLOSEPOLY)
    return MplPath(verts, codes)


def _draw_text(ax, layer: dict, family: list[str], dpi: int, z: int, raster: bool) -> None:
    """글자. matplotlib 의 va="top" 은 글자 'l' 높이 기준이라 화면보다 올라가므로 줄마다 밑줄 자리를 직접 정한다(화면 textSize.ts 와 같은 계산)."""
    size, alpha = layer["size"], layer.get("opacity", 1)
    face = (layer.get("font", "sans"), bool(layer.get("bold")), bool(layer.get("italic")))
    up, down = font_extent(*face)
    turn = radians(layer.get("rotation", 0))

    def at(dx: float, dy: float) -> tuple[float, float]:
        """글자 왼쪽 위에서 (dx, dy) 만큼 간 점을, 왼쪽 위를 축으로 시계 방향으로 돌린 자리."""
        return layer["x"] + dx * cos(turn) - dy * sin(turn), layer["y"] + dx * sin(turn) + dy * cos(turn)

    lines = layer["text"].split("\n")
    drawn = [ax.text(*at(0, (up + i * LINE_HEIGHT) * size), line, fontsize=_pt(size, dpi), color=layer["color"], alpha=alpha,
                     fontweight="bold" if layer.get("bold") else "normal", fontstyle="italic" if layer.get("italic") else "normal",
                     va="baseline", ha="left", fontfamily=family, zorder=z) for i, line in enumerate(lines)]
    if layer.get("background"):
        renderer = FigureCanvasAgg(ax.figure).get_renderer()
        width = max(t.get_window_extent(renderer).width for t in drawn) * dpi / ax.figure.dpi
        pad = size * 0.15
        right, bottom = width + pad, ((len(lines) - 1) * LINE_HEIGHT + up + down) * size + pad
        ax.add_artist(Polygon([at(-pad, -pad), at(right, -pad), at(right, bottom), at(-pad, bottom)], closed=True,
                             facecolor=layer["background"], edgecolor="none", linewidth=0, alpha=alpha, zorder=z - 0.5))
    for t, line in zip(drawn, lines, strict=True):
        t.set(rotation=-layer.get("rotation", 0), rotation_mode="anchor")
        if raster and turn:
            # matplotlib 의 픽셀 그리기는 첫 글자의 왼쪽 빈틈을 돌리지 않고 더한다(SVG · PDF 는 맞음) → 그만큼 되돌림
            gap = left_gap(line, *face) * size
            x, y = t.get_position()
            t.set_position((x - gap * (1 - cos(turn)), y + gap * sin(turn)))


def _draw_image(ax, layer: dict, images: "Images | None", z: int, raster: bool) -> None:
    """그림 조각. 픽셀 그림은 놓을 크기로 줄이고 돌린 뒤 정수 자리에, SVG · PDF 는 원래 픽셀 그대로 자리 변환만."""
    try:
        image = Image.open(io.BytesIO(images(layer["src"]))).convert("RGBA") if images else None
    except (OSError, ValueError) as exc:
        raise LayerImageError(layer["src"]) from exc
    if image is None:
        raise LayerImageError(layer["src"])
    if layer.get("flip_h"):
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if layer.get("flip_v"):
        image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if layer.get("adjust"):
        image = Image.fromarray(pixels.apply_adjust(np.asarray(image), layer["adjust"]), "RGBA")
    x, y, w, h, turn = layer["x"], layer["y"], layer["w"], layer["h"], layer.get("rotation", 0)
    alpha = layer.get("opacity", 1)
    if raster:
        image = image.resize((max(1, round(w)), max(1, round(h))), Image.Resampling.LANCZOS if image.width > w else Image.Resampling.BICUBIC)
        if turn:
            image = image.rotate(-turn, Image.Resampling.BICUBIC, expand=True)
        left, top = round(x + w / 2 - image.width / 2), round(y + h / 2 - image.height / 2)
        ax.imshow(np.asarray(image), extent=(left, left + image.width, top + image.height, top), interpolation="nearest", resample=False, alpha=alpha, zorder=z)
        return
    shown = ax.imshow(np.asarray(image), extent=(x, x + w, y + h, y), interpolation="none", alpha=alpha, zorder=z)
    if turn:
        shown.set_transform(Affine2D().rotate_deg_around(x + w / 2, y + h / 2, turn) + ax.transData)


Images = Callable[[str], bytes]  # 그림 조각 해시 → PNG 바이트


def _draw_layers(ax, spec: dict, fonts: list[str], base: np.ndarray | None = None, raster: bool = False, images: Images | None = None) -> None:
    """레이어를 목록 순서대로(zorder = 순서, 뒤에 있는 것이 위). 화면 LayerShape.tsx 와 같은 기준."""
    dpi = spec.get("dpi", 300)
    cal = spec.get("calibration")
    extra = [f for f in fonts if f != "DejaVu Sans"]  # 한중일 글꼴
    for z, layer in enumerate(spec.get("layers", []), start=2):
        if not layer.get("visible", True):
            continue
        alpha = layer.get("opacity", 1)
        kind = layer["kind"]
        tone = layer.get("adjust")
        if tone:
            layer = {**layer, **{k: pixels.tone_color(layer[k], tone) for k in ("color", "fill", "background") if layer.get(k)}}
        if kind == "text":
            _draw_text(ax, layer, FAMILIES[layer.get("font", "sans")] + extra, dpi, z, raster)
        elif kind == "line":
            ax.plot([layer["x1"], layer["x2"]], [layer["y1"], layer["y2"]], color=layer["color"], alpha=alpha,
                    linewidth=_pt(layer["width"], dpi), solid_capstyle="butt", linestyle=(0, (4, 3)) if layer.get("dash") else "-", zorder=z)
        elif kind == "arrow":
            head = _pt(layer.get("head", 20), dpi)
            tips = "<|-|>" if layer.get("both") else "-|>"
            ax.add_artist(FancyArrowPatch((layer["x1"], layer["y1"]), (layer["x2"], layer["y2"]), color=layer["color"], alpha=alpha,
                                         linewidth=_pt(layer["width"], dpi), shrinkA=0, shrinkB=0, zorder=z,
                                         linestyle=(0, (4, 3)) if layer.get("dash") else "-",
                                         arrowstyle=f"{tips},head_length={head / 10:.4f},head_width={head / 20:.4f}", mutation_scale=10))
        elif kind == "image":
            _draw_image(ax, layer, images, z, raster)
        elif kind == "inset":
            if base is None:
                continue
            x0, y0, x1, y1 = inset_source(layer, base.shape[1], base.shape[0])
            w = layer["w"]
            h = w * (y1 - y0) / (x1 - x0)
            ax.imshow(pixels.apply_adjust(base[y0:y1, x0:x1], tone or {}), extent=(layer["x"], layer["x"] + w, layer["y"] + h, layer["y"]), interpolation="nearest",
                      resample=False, alpha=alpha, zorder=z)
            lw = _pt(layer.get("width", 3), dpi)
            if lw > 0:
                ax.add_artist(Rectangle((layer["x"], layer["y"]), w, h, facecolor="none", edgecolor=layer["color"], linewidth=lw, alpha=alpha, zorder=z))
                if layer.get("show_source", True):
                    ax.add_artist(Rectangle((x0, y0), x1 - x0, y1 - y0, facecolor="none", edgecolor=layer["color"], linewidth=lw, alpha=alpha, zorder=z))
        elif kind == "path":
            path = mpl_path(layer["d"])
            width = layer.get("width", 0)
            ax.add_artist(PathPatch(path, facecolor=layer.get("fill") or "none", edgecolor=layer["color"] if width > 0 else "none",
                                   linewidth=_pt(width, dpi), linestyle=(0, (4, 3)) if layer.get("dash") else "-", alpha=alpha,
                                   joinstyle="round", capstyle="butt", zorder=z))
        elif kind in ("rect", "ellipse"):
            common = {"edgecolor": layer["color"] if layer.get("width", 0) > 0 else "none", "linewidth": _pt(layer.get("width", 0), dpi),
                      "facecolor": layer.get("fill") or "none", "alpha": alpha, "zorder": z}
            if kind == "rect":
                ax.add_artist(Rectangle((layer["x"], layer["y"]), layer["w"], layer["h"], **common))
            else:
                ax.add_artist(Ellipse((layer["x"] + layer["w"] / 2, layer["y"] + layer["h"] / 2), layer["w"], layer["h"], **common))
        elif kind == "scale_bar":
            length = scale_bar_pixels(layer, cal)
            ax.add_artist(Rectangle((layer["x"], layer["y"] - layer["thickness"]), length, layer["thickness"],
                                   facecolor=layer["color"], edgecolor="none", alpha=alpha, zorder=z))
            if layer.get("show_label", True):
                ax.text(layer["x"] + length / 2, layer["y"] - layer["thickness"] - layer["label_size"] * 0.25, scale_bar_label(layer, cal),
                        fontsize=_pt(layer["label_size"], dpi), color=layer["color"], alpha=alpha, va="bottom", ha="center", fontfamily=fonts, zorder=z)


def _figure(width: int, height: int, dpi: int, transparent: bool) -> tuple[Figure, object]:
    fig = Figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor="none" if transparent else "white")
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.axis("off")
    ax.set_facecolor("none")
    return fig, ax


RC = {"pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none", "svg.image_inline": True, "image.composite_image": False}


def overlay_rgba(spec: dict, width: int, height: int, base: np.ndarray | None = None, images: Images | None = None) -> np.ndarray | None:
    """레이어만 투명 배경에 그린 RGBA(정확히 width × height). 레이어가 없으면 None."""
    if not any(layer.get("visible", True) for layer in spec.get("layers", [])):
        return None
    dpi = spec.get("dpi", 300)
    with rc_context(RC):
        fig, ax = _figure(width, height, dpi, transparent=True)
        _draw_layers(ax, spec, _fonts(_layer_texts(spec)), base, raster=True, images=images)
        canvas = FigureCanvasAgg(fig)
        canvas.draw()
        buf = np.asarray(canvas.buffer_rgba())
    if buf.shape[:2] != (height, width):  # 인치 반올림으로 1px 어긋나면 맞춤
        buf = np.asarray(Image.fromarray(buf, "RGBA").resize((width, height), Image.Resampling.NEAREST))
    return buf


def flatten(base: np.ndarray, spec: dict, images: Images | None = None) -> np.ndarray:
    """편집한 픽셀 + 레이어 → RGBA."""
    over = overlay_rgba(spec, base.shape[1], base.shape[0], base, images)
    if over is None:
        return base
    return np.asarray(Image.alpha_composite(Image.fromarray(base, "RGBA"), Image.fromarray(np.ascontiguousarray(over), "RGBA")))


def export(path: Path, spec: dict, fmt: str, images: Images | None = None, area: tuple[int, int, int, int] | None = None) -> bytes:
    """area = (x, y, 폭, 높이): 그림의 이 네모만(장면 하나를 따로 내보낼 때)."""
    rgba, _ = load(path)
    base = pixels.apply_all(rgba, spec.get("ops", []), spec.get("adjust", {}))
    dpi = spec.get("dpi", 300)
    if fmt in ("png", "tiff"):
        image = Image.fromarray(flatten(base, spec, images), "RGBA")
        if area:
            image = image.crop((area[0], area[1], area[0] + area[2], area[1] + area[3]))
        if image.getchannel("A").getextrema() == (255, 255):
            image = image.convert("RGB")
        buf = io.BytesIO()
        if fmt == "png":
            image.save(buf, format="PNG", dpi=(dpi, dpi))
        else:
            image.save(buf, format="TIFF", dpi=(dpi, dpi), compression="tiff_lzw")
        return buf.getvalue()
    height, width = base.shape[:2]
    with rc_context(RC):
        fig, ax = _figure(*(area[2:] if area else (width, height)), dpi, transparent=False)
        ax.imshow(base, interpolation="none", extent=(0, width, height, 0), resample=False, zorder=1)
        _draw_layers(ax, spec, _fonts(_layer_texts(spec)), base, images=images)
        if area:
            ax.set_xlim(area[0], area[0] + area[2])
            ax.set_ylim(area[1] + area[3], area[1])
        canvas = FigureCanvasAgg(fig)
        buf = io.BytesIO()
        fig.savefig(buf, format=fmt, dpi=dpi, metadata={"Creator": "Science Visual Studio"} if fmt == "pdf" else None)
        del canvas
    return buf.getvalue()


def record(path: Path, asset: dict, spec: dict, venue: str | None) -> dict:
    """편집 기록: 원본 해시 · 크기 · 편집 순서 · 부분 보정 여부. 학술지가 원본과 처리 과정을 물을 때 낸다."""
    rgba, info = load(path)
    base = pixels.apply_all(rgba, spec.get("ops", []), spec.get("adjust", {}))
    return {
        "app": "Science Visual Studio",
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "original": {"filename": asset["filename"], "sha256": asset["sha256"], "format": info["format"], "mode": info["mode"],
                     "width": info["width"], "height": info["height"], "conversion_warnings": info["warnings"]},
        "result": {"width": int(base.shape[1]), "height": int(base.shape[0]),
                   "pixels_sha256": hashlib.sha256(np.ascontiguousarray(base).tobytes()).hexdigest()},
        "content": spec.get("content"),
        "ops": spec.get("ops", []),
        "whole_image_adjust": spec.get("adjust", {}),
        "partial_ops": partial_ops(spec),
        "layers": spec.get("layers", []),
        "calibration": spec.get("calibration"),
        "venue": venue,
        "formula": "v1 = clip((v - 0.5) * (100 + contrast) / 100 + 0.5 + brightness / 200, 0, 1); out = floor(v1 ** (1 / gamma) * 255 + 0.5)",
    }
