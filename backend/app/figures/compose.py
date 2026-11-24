"""논문 그림 만들기(matplotlib, 화면 없이). 패널 이미지는 그대로 두고, 글자 · 색 막대 · 축척 막대 · 표시는 벡터로 그린다.

- 색 막대: 렌더에 기록된 색 지도 기준 색 · 범위 · 단위를 그대로 쓴다(값을 다시 계산하지 않음).
- 축척 막대 · 길이 재기: 픽셀 크기를 알 때만(정사영 렌더 또는 사용자가 적은 이미지 픽셀 크기). 원근 렌더에는 그리지 않고 경고.
- PDF · SVG 의 글자는 글자로 남긴다(편집 가능): pdf.fonttype 42, svg.fonttype none.
"""

import io
import math
import re

import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402
from matplotlib import font_manager, rc_context  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.cm import ScalarMappable  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, Normalize  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from mpl_toolkits.axes_grid1.anchored_artists import AnchoredSizeBar  # noqa: E402

from app.render.colors import COLOR_MAP_STOPS  # noqa: E402

CJK = re.compile(r"[ᄀ-ᇿ぀-ヿ㄰-㆏㐀-鿿가-힯]")
CJK_FONTS = ("Malgun Gothic", "Microsoft YaHei", "Yu Gothic", "Noto Sans CJK KR", "Noto Sans CJK JP", "Noto Sans CJK SC")
FORMATS = {"png": "png", "tiff": "tiff", "svg": "svg", "pdf": "pdf"}
MEDIA = {"png": "image/png", "tiff": "image/tiff", "svg": "image/svg+xml", "pdf": "application/pdf"}


def colormap(name: str) -> LinearSegmentedColormap:
    """화면 · 렌더와 같은 색 지도(같은 간격의 기준 색을 선형으로 잇는다)."""
    return LinearSegmentedColormap.from_list(name, COLOR_MAP_STOPS[name], N=1024)


def _fonts(texts: list[str]) -> list[str]:
    """글꼴: 기본 DejaVu Sans, 한중일 글자가 있으면 이 컴퓨터에 있는 한중일 글꼴을 뒤에 붙인다."""
    families = ["DejaVu Sans"]
    if any(CJK.search(t or "") for t in texts):
        names = {f.name for f in font_manager.fontManager.ttflist}
        families += [n for n in CJK_FONTS if n in names]
    return families


def _texts(spec: dict) -> list[str]:
    out = [i["label"] for i in spec["legend"]]
    for p in spec["panels"]:
        out += [p["title"], p["label"], p["x_label"], p["y_label"], p["scale_bar"]["unit"], p["colorbar"].get("label") or ""]
        out += [a["text"] for a in p["annotations"]]
    return out


def _letter(index: int) -> str:
    return chr(ord("A") + index) if index < 26 else str(index + 1)


def _colorbar_label(info: dict) -> str:
    """'pressure [Pa]', 성분이면 'U (magnitude) [m/s]'. 단위가 없으면 그렇다고 적는다."""
    name = info["variable"]
    comp = info.get("component")
    if comp == "magnitude":
        name += " (magnitude)"
    elif comp is not None:
        name += f" [{comp}]" if not isinstance(comp, int) else f" (component {comp})"
    unit = info.get("unit")
    return f"{name} [{unit}]" if unit else f"{name} (unit not set)"


def compose(spec: dict, images: dict[str, dict], fmt: str, dpi: int | None = None) -> tuple[bytes, list[dict], list[dict]]:
    """그림 → (파일 내용, 패널 위치, 경고). images: 패널 id → {array, pixel_size, unit, colorbars, projection}."""
    warnings: list[dict] = []
    width_in, height_in = spec["width_mm"] / 25.4, spec["height_mm"] / 25.4
    dpi = dpi or spec["dpi"]
    rc = {
        "font.size": spec["font_pt"],
        "font.family": _fonts(_texts(spec)),
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "text.color": spec["text_color"],
        "axes.labelcolor": spec["text_color"],
        "axes.edgecolor": spec["text_color"],
        "xtick.color": spec["text_color"],
        "ytick.color": spec["text_color"],
    }
    with rc_context(rc):
        fig = Figure(figsize=(width_in, height_in), dpi=dpi, facecolor=spec["background"], layout="constrained")
        fig.get_layout_engine().set(w_pad=0.04, h_pad=0.04, wspace=0.06, hspace=0.06)
        canvas = FigureCanvasAgg(fig)
        grid = fig.add_gridspec(spec["rows"], spec["cols"])
        axes = []
        for index, panel in enumerate(spec["panels"]):
            ax = fig.add_subplot(grid[index // spec["cols"], index % spec["cols"]])
            axes.append((panel, ax))
            ax.set_facecolor(spec["background"])
            image = images.get(panel["id"])
            if image is not None:
                ax.imshow(image["array"], interpolation="none")
            else:
                ax.set_xlim(0, 1)
                ax.set_ylim(1, 0)
            ax.set_xticks([])
            ax.set_yticks([])
            for spine in ax.spines.values():
                spine.set_visible(image is None)
            if panel["title"]:
                ax.set_title(panel["title"], fontsize=spec["font_pt"])
            if panel["x_label"]:
                ax.set_xlabel(panel["x_label"])
            if panel["y_label"]:
                ax.set_ylabel(panel["y_label"])
            ax.text(-0.02, 1.02, panel["label"] or _letter(index), transform=ax.transAxes, fontsize=spec["font_pt"] + 2,
                    fontweight="bold", ha="right", va="bottom")
            if image is not None:
                _decorate(fig, ax, panel, image, spec, warnings)
        if spec["legend"] and spec["legend_position"] != "none":
            handles = [_handle(item) for item in spec["legend"]]
            if spec["legend_position"] == "bottom":
                fig.legend(handles=handles, loc="outside lower center", ncol=min(4, len(handles)), frameon=False)
            else:
                fig.legend(handles=handles, loc="outside right center", frameon=False)
        canvas.draw()
        boxes = []
        for panel, ax in axes:
            x0, y0, x1, y1 = ax.get_position().extents
            boxes.append({"id": panel["id"], "box": [x0, 1 - y1, x1, 1 - y0]})
        buf = io.BytesIO()
        options = {"format": FORMATS[fmt], "dpi": dpi, "facecolor": spec["background"]}
        if fmt == "tiff":
            options["pil_kwargs"] = {"compression": "tiff_lzw"}
        if fmt in ("pdf", "svg"):
            options["metadata"] = {"Creator": "Science Visual Studio"}
        fig.savefig(buf, **options)
    return buf.getvalue(), boxes, warnings


def _handle(item: dict):
    if item["kind"] == "line":
        return Line2D([0], [0], color=item["color"], lw=1.5, label=item["label"])
    if item["kind"] == "marker":
        return Line2D([0], [0], color=item["color"], marker="o", lw=0, label=item["label"])
    return Patch(facecolor=item["color"], edgecolor="none", label=item["label"])


def _decorate(fig: Figure, ax, panel: dict, image: dict, spec: dict, warnings: list[dict]) -> None:
    """한 패널의 표시 · 축척 막대 · 색 막대."""
    height, width = image["array"].shape[:2]
    pixel = image.get("pixel_size")
    unit = image.get("unit") or ""
    exact_scale = pixel is not None and image.get("projection", "orthographic") == "orthographic"
    for note in panel["annotations"]:
        x, y = note["x"] * width, note["y"] * height
        if note["kind"] == "text":
            ax.text(x, y, note["text"], color=note["color"], fontsize=spec["font_pt"], ha="left", va="center")
        elif note["kind"] == "label":
            ax.text(x, y, note["text"], color=note["color"], fontsize=spec["font_pt"], ha="left", va="center",
                    bbox={"boxstyle": "round,pad=0.25", "fc": "black", "ec": note["color"], "alpha": 0.6, "lw": 0.6})
        else:
            x2, y2 = note["x2"] * width, note["y2"] * height
            if note["kind"] == "arrow":
                ax.annotate(note["text"], xy=(x2, y2), xytext=(x, y), color=note["color"], fontsize=spec["font_pt"],
                            arrowprops={"arrowstyle": "->", "color": note["color"], "lw": 1.0})
            else:
                ax.plot([x, x2], [y, y2], color=note["color"], lw=1.0)
                ax.plot([x, x2], [y, y2], color=note["color"], lw=0, marker="|", markersize=5)
                length_px = math.hypot(x2 - x, y2 - y)
                if exact_scale:
                    label = note["text"] or f"{length_px * pixel:.3g} {unit}".strip()
                else:
                    label = note["text"] or f"{length_px:.0f} px"
                    if not note["text"]:
                        warnings.append({"code": "figure_measure_pixels", "params": {"panel": panel["label"] or panel["id"]}})
                ax.text((x + x2) / 2, (y + y2) / 2, label, color=note["color"], fontsize=spec["font_pt"], ha="center", va="bottom")
    bar = panel["scale_bar"]
    if bar["show"]:
        if not exact_scale:
            warnings.append({"code": "figure_scale_unknown", "params": {"panel": panel["label"] or panel["id"]}})
        else:
            length_px = bar["length"] / pixel
            label = f"{bar['length']:g} {bar['unit'] or unit}".strip()
            sizebar = AnchoredSizeBar(ax.transData, length_px, label, bar["position"], pad=0.4, sep=3, frameon=False,
                                      color=bar["color"], size_vertical=max(1.0, height / 150), fontproperties={"size": spec["font_pt"]})
            ax.add_artist(sizebar)
    cb = panel["colorbar"]
    if cb["show"]:
        infos = image.get("colorbars") or []
        info = next((c for c in infos if c["object_id"] == cb["object_id"]), infos[0] if infos and not cb["object_id"] else None)
        if info is None:
            warnings.append({"code": "figure_colorbar_missing", "params": {"panel": panel["label"] or panel["id"]}})
            return
        mappable = ScalarMappable(norm=Normalize(*info["range"]), cmap=colormap(info["colormap"]))
        bar_ = fig.colorbar(mappable, ax=ax, orientation=cb["orientation"], fraction=0.046, pad=0.03)
        bar_.set_label(cb["label"] or _colorbar_label(info))
        bar_.ax.tick_params(labelsize=spec["font_pt"] - 1)


def to_rgb(array: np.ndarray) -> np.ndarray:
    """이미지 배열 → 8비트 RGB(16비트 TIFF 는 비율대로 줄임, 알파는 배경 없이 그대로 버림)."""
    a = np.asarray(array)
    if a.dtype == np.uint16:
        a = (a / 257).round().astype(np.uint8)
    elif a.dtype != np.uint8:
        a = np.clip(a, 0, 255).astype(np.uint8)
    if a.ndim == 2:
        a = np.stack([a] * 3, axis=-1)
    return a[..., :3]
