"""그림 파일 편집 결과 만들기: 원본 읽기 → 편집 적용 → 레이어 얹기 → PNG · TIFF · SVG · PDF, 편집 기록(JSON).

- PNG · TIFF: 편집한 픽셀은 그대로 두고, 레이어만 matplotlib 로 투명하게 그려 위에 합친다(원본 픽셀이 다시 샘플링되지 않음).
- SVG · PDF: 편집한 픽셀을 원래 해상도로 넣고, 레이어는 벡터(글자는 글자로 남아 다른 프로그램에서 고칠 수 있음).
"""

import hashlib
import io
from datetime import UTC, datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402
from matplotlib import rc_context  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.patches import Ellipse, FancyArrowPatch, Rectangle  # noqa: E402
from PIL import Image  # noqa: E402

from app.figures.compose import _fonts  # noqa: E402
from app.imageedit import pixels  # noqa: E402
from app.imageedit.schemas import PARTIAL_OPS  # noqa: E402

MAX_IMAGE_PIXELS = 100_000_000
CONVERT_MODES = {"P", "PA", "CMYK", "YCbCr", "LAB", "HSV", "RGBX", "La"}
MEDIA = {"png": "image/png", "tiff": "image/tiff", "svg": "image/svg+xml", "pdf": "application/pdf", "json": "application/json"}


class ScaleBarError(ValueError):
    """축척 막대가 있는데 보정(픽셀 크기)이 없음."""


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


def _layer_texts(spec: dict) -> list[str]:
    out = [layer["text"] for layer in spec.get("layers", []) if layer["kind"] == "text"]
    if spec.get("calibration"):
        out.append(spec["calibration"]["unit"])
    return out


def _draw_layers(ax, spec: dict, fonts: list[str]) -> None:
    dpi = spec.get("dpi", 300)
    cal = spec.get("calibration")
    for layer in spec.get("layers", []):
        if not layer.get("visible", True):
            continue
        alpha = layer.get("opacity", 1)
        kind = layer["kind"]
        if kind == "text":
            ax.text(layer["x"], layer["y"], layer["text"], fontsize=_pt(layer["size"], dpi), color=layer["color"], alpha=alpha,
                    fontweight="bold" if layer.get("bold") else "normal", va="top", ha="left", fontfamily=fonts, linespacing=1.15)
        elif kind == "line":
            ax.plot([layer["x1"], layer["x2"]], [layer["y1"], layer["y2"]], color=layer["color"], alpha=alpha,
                    linewidth=_pt(layer["width"], dpi), solid_capstyle="butt")
        elif kind == "arrow":
            head = _pt(layer.get("head", 20), dpi)
            ax.add_patch(FancyArrowPatch((layer["x1"], layer["y1"]), (layer["x2"], layer["y2"]), color=layer["color"], alpha=alpha,
                                         linewidth=_pt(layer["width"], dpi), shrinkA=0, shrinkB=0,
                                         arrowstyle=f"-|>,head_length={head / 10:.4f},head_width={head / 20:.4f}", mutation_scale=10))
        elif kind in ("rect", "ellipse"):
            common = {"edgecolor": layer["color"] if layer.get("width", 0) > 0 else "none", "linewidth": _pt(layer.get("width", 0), dpi),
                      "facecolor": layer.get("fill") or "none", "alpha": alpha}
            if kind == "rect":
                ax.add_patch(Rectangle((layer["x"], layer["y"]), layer["w"], layer["h"], **common))
            else:
                ax.add_patch(Ellipse((layer["x"] + layer["w"] / 2, layer["y"] + layer["h"] / 2), layer["w"], layer["h"], **common))
        elif kind == "scale_bar":
            length = scale_bar_pixels(layer, cal)
            ax.add_patch(Rectangle((layer["x"], layer["y"] - layer["thickness"]), length, layer["thickness"],
                                   facecolor=layer["color"], edgecolor="none", alpha=alpha))
            if layer.get("show_label", True):
                ax.text(layer["x"] + length / 2, layer["y"] - layer["thickness"] - layer["label_size"] * 0.25, scale_bar_label(layer, cal),
                        fontsize=_pt(layer["label_size"], dpi), color=layer["color"], alpha=alpha, va="bottom", ha="center", fontfamily=fonts)


def _figure(width: int, height: int, dpi: int, transparent: bool) -> tuple[Figure, object]:
    fig = Figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor="none" if transparent else "white")
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.axis("off")
    ax.set_facecolor("none")
    return fig, ax


RC = {"pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none", "svg.image_inline": True}


def overlay_rgba(spec: dict, width: int, height: int) -> np.ndarray | None:
    """레이어만 투명 배경에 그린 RGBA(정확히 width × height). 레이어가 없으면 None."""
    if not any(layer.get("visible", True) for layer in spec.get("layers", [])):
        return None
    dpi = spec.get("dpi", 300)
    with rc_context(RC):
        fig, ax = _figure(width, height, dpi, transparent=True)
        _draw_layers(ax, spec, _fonts(_layer_texts(spec)))
        canvas = FigureCanvasAgg(fig)
        canvas.draw()
        buf = np.asarray(canvas.buffer_rgba())
    if buf.shape[:2] != (height, width):  # 인치 반올림으로 1px 어긋나면 맞춤
        buf = np.asarray(Image.fromarray(buf, "RGBA").resize((width, height), Image.Resampling.NEAREST))
    return buf


def flatten(base: np.ndarray, spec: dict) -> np.ndarray:
    """편집한 픽셀 + 레이어 → RGBA."""
    over = overlay_rgba(spec, base.shape[1], base.shape[0])
    if over is None:
        return base
    return np.asarray(Image.alpha_composite(Image.fromarray(base, "RGBA"), Image.fromarray(np.ascontiguousarray(over), "RGBA")))


def export(path: Path, spec: dict, fmt: str) -> bytes:
    rgba, _ = load(path)
    base = pixels.apply_all(rgba, spec.get("ops", []), spec.get("adjust", {}))
    dpi = spec.get("dpi", 300)
    if fmt in ("png", "tiff"):
        image = Image.fromarray(flatten(base, spec), "RGBA")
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
        fig, ax = _figure(width, height, dpi, transparent=False)
        ax.imshow(base, interpolation="none", extent=(0, width, height, 0), resample=False)
        _draw_layers(ax, spec, _fonts(_layer_texts(spec)))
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
