"""표(CSV · 엑셀) 읽기 · 그래프 데이터 · 그림(matplotlib) · 영상.

원칙: 원본 파일은 그대로 두고(해시 기록), 그릴 때만 사본에서 거른다. 거른 단계마다 행 수를 남긴다.
없는 측정값을 만들거나 값을 고치지 않는다 — 빈칸은 빈칸으로 두고 그 점만 그리지 않는다(몇 개인지 기록).
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import secrets
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from app.lazy import lazy
from app.charts.schema import ChartSpec
from app.datasets.units import split_header

pd = lazy("pandas")

TABLE_EXTS = ("csv", "xlsx")
PREVIEW_ROWS = 50
MAX_POINTS = 50_000  # 화면에 보낼 최대 점 수(넘으면 앞부분만 보내고 알림 — 내보내기는 전체)
FIT_MIN = 3


class TableError(Exception):
    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code, self.params = code, params


def tables_dir(storage_dir: Path, project_id: int) -> Path:
    return storage_dir / "tables" / str(int(project_id))


def read_frame(path: Path, ext: str) -> pd.DataFrame:
    if ext == "csv":
        return pd.read_csv(path, sep=None, engine="python", encoding_errors="replace")
    if ext == "xlsx":
        return pd.read_excel(path, sheet_name=0, engine="openpyxl")
    raise TableError("table_bad_format", ext=ext)


def _columns(df: pd.DataFrame) -> list[dict]:
    out = []
    for col in df.columns:
        name, unit = split_header(str(col))
        series = df[col]
        numeric = pd.api.types.is_numeric_dtype(series)
        info = {"key": str(col), "name": name, "unit": unit, "dtype": "number" if numeric else "text",
                "missing": int(series.isna().sum())}
        if numeric and series.notna().any():
            values = series.dropna().to_numpy(dtype=float)
            q1, q3 = np.percentile(values, [25, 75])
            iqr = q3 - q1
            outliers = int(((values < q1 - 1.5 * iqr) | (values > q3 + 1.5 * iqr)).sum()) if iqr > 0 else 0
            info.update(min=float(values.min()), max=float(values.max()), mean=float(values.mean()), outliers=outliers)
        out.append(info)
    return out


def save_table(storage_dir: Path, project_id: int, filename: str, data: bytes) -> dict:
    """원본을 그대로 저장하고 열 정보(이름 · 단위 · 숫자 여부 · 빈칸 · 범위 · 이상치 수)를 만든다."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in TABLE_EXTS:
        raise TableError("table_bad_format", ext=ext)
    table_id = secrets.token_hex(6)
    folder = tables_dir(storage_dir, project_id) / table_id
    folder.mkdir(parents=True, exist_ok=True)
    raw = folder / f"raw.{ext}"
    raw.write_bytes(data)
    try:
        df = read_frame(raw, ext)
    except Exception as exc:  # noqa: BLE001 — 읽지 못한 파일은 남기지 않음
        shutil.rmtree(folder, ignore_errors=True)
        raise TableError("table_unreadable", message=str(exc)[:200]) from exc
    if df.empty or len(df.columns) == 0:
        shutil.rmtree(folder, ignore_errors=True)
        raise TableError("table_empty")
    meta = {"id": table_id, "file": filename[:200], "ext": ext, "sha256": hashlib.sha256(data).hexdigest(), "rows": int(len(df)),
            "columns": _columns(df), "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    (folder / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return meta


def list_tables(storage_dir: Path, project_id: int) -> list[dict]:
    base = tables_dir(storage_dir, project_id)
    if not base.is_dir():
        return []
    metas = [json.loads(p.read_text(encoding="utf-8")) for p in base.glob("*/meta.json")]
    return sorted(metas, key=lambda m: m["created_at"], reverse=True)


def load(storage_dir: Path, project_id: int, table_id: str) -> tuple[dict, pd.DataFrame]:
    folder = tables_dir(storage_dir, project_id) / table_id
    meta_path = folder / "meta.json"
    if not meta_path.is_file():
        raise TableError("table_not_found", table=table_id)
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    return meta, read_frame(folder / f"raw.{meta['ext']}", meta["ext"])


def preview(df: pd.DataFrame) -> list[list]:
    head = df.head(PREVIEW_ROWS)
    return [[None if (isinstance(v, float) and math.isnan(v)) else (v if isinstance(v, (int, float, str)) else str(v)) for v in row]
            for row in head.itertuples(index=False)]


def _unit(meta: dict, key: str | None) -> str | None:
    return next((c["unit"] for c in meta["columns"] if c["key"] == key), None) if key else None


def _label(meta: dict, key: str | None) -> str:
    if not key:
        return ""
    col = next((c for c in meta["columns"] if c["key"] == key), None)
    return f"{col['name']} [{col['unit']}]" if col and col["unit"] else (col["name"] if col else key)


def apply(meta: dict, df: pd.DataFrame, spec: ChartSpec) -> tuple[pd.DataFrame, list[dict], list[dict]]:
    """사본에 거르기 → (거른 표, 변환 기록, 알림). 원본 df 는 바꾸지 않는다."""
    keys = {c["key"] for c in meta["columns"]}
    need = [k for k in [spec.x, *(s.y for s in spec.series), *(s.error for s in spec.series if s.error), *(f.column for f in spec.filters)] if k]
    unknown = sorted(set(need) - keys)
    if unknown:
        raise TableError("chart_unknown_column", columns=", ".join(unknown[:5]))
    work = df.copy()
    log: list[dict] = [{"step": "raw", "rows": int(len(work)), "sha256": meta["sha256"]}]
    for f in spec.filters:
        before = len(work)
        col = work[f.column]
        value = f.value
        if pd.api.types.is_numeric_dtype(col) and isinstance(value, str):
            try:
                value = float(value)
            except ValueError as exc:
                raise TableError("chart_bad_filter", column=f.column) from exc
        ops = {">": col > value, ">=": col >= value, "<": col < value, "<=": col <= value, "==": col == value, "!=": col != value}
        work = work[ops[f.op]]
        log.append({"step": "filter", "column": f.column, "op": f.op, "value": f.value, "rows_before": before, "rows_after": int(len(work))})
    warnings = []
    for s in spec.series:
        if not pd.api.types.is_numeric_dtype(work[s.y]) and spec.kind != "bar":
            warnings.append({"code": "chart_not_numeric", "params": {"column": s.y}})
    return work, log, warnings


def _xy(work: pd.DataFrame, spec: ChartSpec, y: str, error: str | None) -> tuple[list, list, list | None, int]:
    cols = [c for c in (spec.x, y, error) if c]
    clean = work.dropna(subset=cols)
    dropped = int(len(work) - len(clean))
    if spec.x and pd.api.types.is_numeric_dtype(clean[spec.x]) and spec.kind in ("line", "scatter"):
        clean = clean.sort_values(spec.x) if spec.kind == "line" else clean
    x = clean[spec.x].tolist() if spec.x else list(range(1, len(clean) + 1))
    return x, clean[y].tolist(), (clean[error].tolist() if error else None), dropped


def fit_line(x: list, y: list) -> dict | None:
    """직선 맞춤 y = a x + b, R²(점이 3개 미만이거나 x 가 숫자가 아니면 None)."""
    try:
        xs, ys = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    except (TypeError, ValueError):
        return None
    if len(xs) < FIT_MIN or np.ptp(xs) == 0:
        return None
    a, b = np.polyfit(xs, ys, 1)
    pred = a * xs + b
    ss_res, ss_tot = float(((ys - pred) ** 2).sum()), float(((ys - ys.mean()) ** 2).sum())
    return {"slope": float(a), "intercept": float(b), "r2": (1 - ss_res / ss_tot) if ss_tot > 0 else 1.0, "n": int(len(xs))}


def chart_data(meta: dict, df: pd.DataFrame, spec: ChartSpec) -> dict:
    """화면(Plotly)용 시리즈 · 변환 기록 · 통계 · 축 이름."""
    work, log, warnings = apply(meta, df, spec)
    series = []
    for s in spec.series:
        if not s.visible:
            continue
        x, y, err, dropped = _xy(work, spec, s.y, s.error)
        if dropped:
            log.append({"step": "skip_missing", "series": s.label or s.y, "rows": dropped})
        if len(y) > MAX_POINTS:
            warnings.append({"code": "chart_points_capped", "params": {"shown": MAX_POINTS, "total": len(y)}})
            x, y, err = x[:MAX_POINTS], y[:MAX_POINTS], (err[:MAX_POINTS] if err else None)
        series.append({"label": s.label or _label(meta, s.y), "color": s.color, "x": x, "y": y, "error": err, "y_key": s.y})
    stats = {}
    if series:
        first = series[0]
        try:
            ys = np.asarray(first["y"], dtype=float)
            stats["mean"] = float(ys.mean()) if len(ys) else None
        except (TypeError, ValueError):
            stats["mean"] = None
        if spec.stats.fit == "linear":
            stats["fit"] = fit_line(first["x"], first["y"])
    return {"series": series, "log": log, "warnings": warnings, "stats": stats,
            "x_label": spec.texts.x_label or _label(meta, spec.x) or "index", "y_label": spec.texts.y_label or (_label(meta, spec.series[0].y) if spec.series else ""),
            "x_unit": _unit(meta, spec.x), "y_unit": _unit(meta, spec.series[0].y) if spec.series else None}


def _figure(spec: ChartSpec, data: dict, upto: float | None = None):
    """matplotlib 그림(내보내기 · 영상 공통). upto 는 영상에서 보여 줄 x 비율(0~1)."""
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib.figure import Figure

    dark = spec.style.theme == "dark"
    fg, bg = ("#e6edf3", "#0d1117") if dark else ("#1f2328", "#ffffff")
    fig = Figure(figsize=(8, 4.5), dpi=150, facecolor=bg)
    ax = fig.add_subplot(111, facecolor=bg)
    fs = spec.style.font_size
    for s in data["series"]:
        x, y, err = s["x"], s["y"], s["error"]
        if upto is not None and spec.kind in ("line", "scatter"):
            n = max(1, math.ceil(len(x) * upto))
            x, y, err = x[:n], y[:n], (err[:n] if err else None)
        if spec.kind == "line":
            ax.plot(x, y, color=s["color"], lw=spec.style.line_width, label=s["label"])
            if err:
                ax.errorbar(x, y, yerr=err, fmt="none", ecolor=s["color"], elinewidth=1, capsize=3)
        elif spec.kind == "scatter":
            ax.scatter(x, y, color=s["color"], s=spec.style.marker_size ** 2, label=s["label"])
            if err:
                ax.errorbar(x, y, yerr=err, fmt="none", ecolor=s["color"], elinewidth=1, capsize=3)
        elif spec.kind == "bar":
            ax.bar([str(v) for v in x], y, color=s["color"], yerr=err, capsize=3, label=s["label"])
        elif spec.kind == "histogram":
            ax.hist([v for v in y if v is not None], bins=spec.style.bins, color=s["color"], alpha=0.8, label=s["label"])
        elif spec.kind == "box":
            ax.boxplot([[v for v in y if v is not None]], labels=[s["label"]])
    st = data["stats"]
    if spec.stats.mean_line and st.get("mean") is not None and spec.kind in ("line", "scatter", "bar"):
        ax.axhline(st["mean"], color=fg, ls="--", lw=1, label=f"mean = {st['mean']:.4g}")
    fit = st.get("fit")
    if fit and spec.kind in ("line", "scatter") and data["series"]:
        xs = np.asarray(data["series"][0]["x"], dtype=float)
        ax.plot([xs.min(), xs.max()], [fit["slope"] * xs.min() + fit["intercept"], fit["slope"] * xs.max() + fit["intercept"]],
                color=fg, ls=":", lw=1.2, label=f"y = {fit['slope']:.4g}x + {fit['intercept']:.4g} (R² = {fit['r2']:.3f})")
    if spec.x_range:
        ax.set_xlim(*spec.x_range)
    if spec.y_range:
        ax.set_ylim(*spec.y_range)
    if spec.log_x:
        ax.set_xscale("log")
    if spec.log_y:
        ax.set_yscale("log")
    if spec.texts.axis_labels_on:
        ax.set_xlabel(data["x_label"], color=fg, fontsize=fs)
        ax.set_ylabel(data["y_label"], color=fg, fontsize=fs)
    if spec.texts.title_on and spec.texts.title:
        ax.set_title(spec.texts.title, color=fg, fontsize=fs * 1.25)
    ax.tick_params(colors=fg, labelsize=fs * 0.85)
    for side in ax.spines.values():
        side.set_color(fg)
    if spec.style.grid:
        ax.grid(True, alpha=0.25, color=fg)
    if spec.texts.legend_on and (len(data["series"]) > 1 or spec.stats.mean_line or fit):
        if spec.texts.legend_position == "outside":
            ax.legend(loc="center left", bbox_to_anchor=(1.01, 0.5), fontsize=fs * 0.8, frameon=False, labelcolor=fg)
        else:
            ax.legend(loc=spec.texts.legend_position, fontsize=fs * 0.8, frameon=False, labelcolor=fg)
    if spec.texts.caption_on and spec.texts.caption:
        fig.text(0.01, 0.01, spec.texts.caption, color=fg, fontsize=fs * 0.75, ha="left", va="bottom")
    fig.tight_layout()
    return fig


def export(spec: ChartSpec, data: dict, fmt: str) -> bytes:
    """논문용 그림(PNG 300 dpi · SVG · PDF — 글자는 글자로 남김)."""
    import matplotlib

    with matplotlib.rc_context({"pdf.fonttype": 42, "svg.fonttype": "none"}):
        fig = _figure(spec, data)
        buf = io.BytesIO()
        fig.savefig(buf, format=fmt, dpi=300 if fmt == "png" else None, facecolor=fig.get_facecolor())
    return buf.getvalue()


def animate(spec: ChartSpec, data: dict, fps: int = 24) -> bytes:
    """x 순서대로 점 · 선이 나타나는 mp4(마지막 1초는 전체를 보여 줌)."""
    from app.render.pipeline import _ffmpeg

    frames = max(2, round(spec.animate.seconds * fps))
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for i in range(frames + fps):
            fig = _figure(spec, data, upto=min(1.0, (i + 1) / frames))
            fig.set_size_inches(12.8, 7.2)
            fig.savefig(folder / f"f_{i:05d}.png", dpi=100, facecolor=fig.get_facecolor())
        out = folder / "chart.mp4"
        done = subprocess.run([_ffmpeg(), "-y", "-framerate", str(fps), "-i", str(folder / "f_%05d.png"), "-vf", "scale=1280:720,format=yuv420p",
                               "-c:v", "libx264", "-crf", "18", "-movflags", "+faststart", str(out)], capture_output=True, text=True)
        if done.returncode != 0:
            raise RuntimeError("ffmpeg failed: " + done.stderr[-300:])
        return out.read_bytes()
