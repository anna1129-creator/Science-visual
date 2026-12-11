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
from matplotlib.patches import Ellipse, FancyArrowPatch, PathPatch, Rectangle  # noqa: E402
from matplotlib.path import Path as MplPath  # noqa: E402
from PIL import Image  # noqa: E402

from app.figures.compose import _fonts  # noqa: E402
from app.imageedit import pathdata, pixels  # noqa: E402
from app.imageedit.schemas import PARTIAL_OPS  # noqa: E402

MAX_IMAGE_PIXELS = 100_000_000
CONVERT_MODES = {"P", "PA", "CMYK", "YCbCr", "LAB", "HSV", "RGBX", "La"}
MEDIA = {"png": "image/png", "tiff": "image/tiff", "svg": "image/svg+xml", "pdf": "application/pdf", "json": "application/json"}


class ScaleBarError(ValueError):
    """축척 막대가 있는데 보정(픽셀 크기)이 없음."""


class InsetError(ValueError):
    """확대 삽입의 원래 네모가 그림 밖."""


# 글꼴 이름(앞에서부터 이 컴퓨터에 있는 것). 화면 LayerShape.tsx FONTS 와 같은 순서.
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


def _draw_layers(ax, spec: dict, fonts: list[str], base: np.ndarray | None = None) -> None:
    """레이어를 목록 순서대로(zorder = 순서, 뒤에 있는 것이 위). 화면 LayerShape.tsx 와 같은 기준."""
    dpi = spec.get("dpi", 300)
    cal = spec.get("calibration")
    extra = [f for f in fonts if f != "DejaVu Sans"]  # 한중일 글꼴
    for z, layer in enumerate(spec.get("layers", []), start=2):
        if not layer.get("visible", True):
            continue
        alpha = layer.get("opacity", 1)
        kind = layer["kind"]
        if kind == "text":
            family = FAMILIES[layer.get("font", "sans")] + extra
            box = None
            if layer.get("background"):
                box = {"boxstyle": "square,pad=0.15", "facecolor": layer["background"], "edgecolor": "none", "alpha": alpha}
            ax.text(layer["x"], layer["y"], layer["text"], fontsize=_pt(layer["size"], dpi), color=layer["color"], alpha=alpha,
                    fontweight="bold" if layer.get("bold") else "normal", fontstyle="italic" if layer.get("italic") else "normal",
                    va="top", ha="left", fontfamily=family, linespacing=1.15, bbox=box, zorder=z,
                    rotation=-layer.get("rotation", 0), rotation_mode="anchor")
        elif kind == "line":
            ax.plot([layer["x1"], layer["x2"]], [layer["y1"], layer["y2"]], color=layer["color"], alpha=alpha,
                    linewidth=_pt(layer["width"], dpi), solid_capstyle="butt", linestyle=(0, (4, 3)) if layer.get("dash") else "-", zorder=z)
        elif kind == "arrow":
            head = _pt(layer.get("head", 20), dpi)
            tips = "<|-|>" if layer.get("both") else "-|>"
            ax.add_patch(FancyArrowPatch((layer["x1"], layer["y1"]), (layer["x2"], layer["y2"]), color=layer["color"], alpha=alpha,
                                         linewidth=_pt(layer["width"], dpi), shrinkA=0, shrinkB=0, zorder=z,
                                         linestyle=(0, (4, 3)) if layer.get("dash") else "-",
                                         arrowstyle=f"{tips},head_length={head / 10:.4f},head_width={head / 20:.4f}", mutation_scale=10))
        elif kind == "inset":
            if base is None:
                continue
            x0, y0, x1, y1 = inset_source(layer, base.shape[1], base.shape[0])
            w = layer["w"]
            h = w * (y1 - y0) / (x1 - x0)
            ax.imshow(base[y0:y1, x0:x1], extent=(layer["x"], layer["x"] + w, layer["y"] + h, layer["y"]), interpolation="nearest",
                      resample=False, alpha=alpha, zorder=z)
            lw = _pt(layer.get("width", 3), dpi)
            if lw > 0:
                ax.add_patch(Rectangle((layer["x"], layer["y"]), w, h, facecolor="none", edgecolor=layer["color"], linewidth=lw, alpha=alpha, zorder=z))
                if layer.get("show_source", True):
                    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, facecolor="none", edgecolor=layer["color"], linewidth=lw, alpha=alpha, zorder=z))
        elif kind == "path":
            path = mpl_path(layer["d"])
            width = layer.get("width", 0)
            ax.add_patch(PathPatch(path, facecolor=layer.get("fill") or "none", edgecolor=layer["color"] if width > 0 else "none",
                                   linewidth=_pt(width, dpi), linestyle=(0, (4, 3)) if layer.get("dash") else "-", alpha=alpha,
                                   joinstyle="round", capstyle="butt", zorder=z))
        elif kind in ("rect", "ellipse"):
            common = {"edgecolor": layer["color"] if layer.get("width", 0) > 0 else "none", "linewidth": _pt(layer.get("width", 0), dpi),
                      "facecolor": layer.get("fill") or "none", "alpha": alpha, "zorder": z}
            if kind == "rect":
                ax.add_patch(Rectangle((layer["x"], layer["y"]), layer["w"], layer["h"], **common))
            else:
                ax.add_patch(Ellipse((layer["x"] + layer["w"] / 2, layer["y"] + layer["h"] / 2), layer["w"], layer["h"], **common))
        elif kind == "scale_bar":
            length = scale_bar_pixels(layer, cal)
            ax.add_patch(Rectangle((layer["x"], layer["y"] - layer["thickness"]), length, layer["thickness"],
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


RC = {"pdf.fonttype": 42, "ps.fonttype": 42, "svg.fonttype": "none", "svg.image_inline": True}


def overlay_rgba(spec: dict, width: int, height: int, base: np.ndarray | None = None) -> np.ndarray | None:
    """레이어만 투명 배경에 그린 RGBA(정확히 width × height). 레이어가 없으면 None."""
    if not any(layer.get("visible", True) for layer in spec.get("layers", [])):
        return None
    dpi = spec.get("dpi", 300)
    with rc_context(RC):
        fig, ax = _figure(width, height, dpi, transparent=True)
        _draw_layers(ax, spec, _fonts(_layer_texts(spec)), base)
        canvas = FigureCanvasAgg(fig)
        canvas.draw()
        buf = np.asarray(canvas.buffer_rgba())
    if buf.shape[:2] != (height, width):  # 인치 반올림으로 1px 어긋나면 맞춤
        buf = np.asarray(Image.fromarray(buf, "RGBA").resize((width, height), Image.Resampling.NEAREST))
    return buf


def flatten(base: np.ndarray, spec: dict) -> np.ndarray:
    """편집한 픽셀 + 레이어 → RGBA."""
    over = overlay_rgba(spec, base.shape[1], base.shape[0], base)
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
        ax.imshow(base, interpolation="none", extent=(0, width, height, 0), resample=False, zorder=1)
        _draw_layers(ax, spec, _fonts(_layer_texts(spec)), base)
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
