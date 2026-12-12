"""물질 이름 → 보기 색 · 마감. 금속은 측정 굴절률(optics)이 있으면 그 색, 나머지는 실제 물질의 흔한 색(모르면 구별되는 색을 차례로)."""

from __future__ import annotations

import re

from app.chiral import optics
from app.composed.schema import Part

# (찾을 이름, 색, 마감, 불투명도)
MATERIALS: list[tuple[str, str, str, float]] = [
    (r"^ito\b|indium tin oxide|^fto\b", "#b9d4c4", "glass", 0.55),
    (r"\bsio2\b|silica|\bglass\b|quartz|fused", "#dcebf5", "glass", 0.35),
    (r"^si\b|silicon(?! (?:di)?oxide)", "#6d7686", "glossy", 1.0),
    (r"\bcu\b|copper", "#d08a63", "metal", 1.0), (r"\bal\b|alumini?um(?! oxide)", "#cfd3d8", "metal", 1.0),
    (r"\bti\b|titanium(?! (?:di)?oxide)", "#a9a7a3", "metal", 1.0), (r"\bni\b|nickel", "#c9c0b1", "metal", 1.0),
    (r"\bfe\b|\biron\b(?! oxide)|steel", "#a3a5a8", "metal", 1.0), (r"\bw\b|tungsten", "#b3b2ad", "metal", 1.0), (r"\bcr\b|chromium", "#b7babd", "metal", 1.0),
    (r"tio2|titania|titanium dioxide|zno|zinc oxide|al2o3|alumina", "#eceff2", "matte", 1.0), (r"fe3o4|fe2o3|iron oxide|magnetite|hematite", "#6e3b2c", "matte", 1.0),
    (r"graphen|graphite|carbon|\bcnt", "#565d66", "glossy", 1.0), (r"mos2|ws2|mose2|wse2", "#4f7f78", "glossy", 1.0),
    (r"perovskite|pbi3|pbbr3", "#5a3a34", "glossy", 1.0), (r"\bdna\b|\brna\b", "#5d8fd1", "matte", 1.0),
    (r"lipid|bilayer|membrane|liposome", "#e9b872", "matte", 1.0), (r"protein|antibod|enzyme|peptide", "#8fbf8a", "matte", 1.0),
    (r"pdms|hydrogel|\bgel\b|water|electrolyte", "#bfe0ea", "glass", 0.4), (r"polystyrene|pmma|polymer|\bpeg\b|resist|su-?8|polyimide", "#c7d0e6", "matte", 1.0),
    (r"cell|tissue|bacteri", "#e7a9a0", "matte", 1.0), (r"cdse|cds|quantum dot", "#d9604c", "glossy", 1.0),
]
PALETTE = ("#4c78a8", "#e0913c", "#57a773", "#c65b5b", "#8b72be", "#4aa3a2", "#b98b5e", "#7f8a99")
NAMES = {"gold": "Au", "silver": "Ag", "palladium": "Pd", "platinum": "Pt"}


def metal_of(material: str) -> str | None:
    """측정 굴절률이 있는 금속이면 그 기호."""
    low = material.strip()
    for symbol in optics.FILES:
        if re.fullmatch(rf"{symbol}(?:\s*\(.*\))?", low) or any(re.fullmatch(rf"{w}(?:\s.*)?", low.lower()) for w, s in NAMES.items() if s == symbol):
            return symbol
    return None


def look_of(part: Part, index: int) -> dict:
    """{label, color, opacity, finish, metal, material}. metal 은 렌더가 물리 도체 재질로 그릴 때 쓴다(색을 직접 정하면 안 씀)."""
    metal = metal_of(part.material)
    if metal:
        color, finish, opacity = optics.conductor(metal)["srgb"], "metal", 1.0
    else:
        found = next(((c, f, o) for pattern, c, f, o in MATERIALS if re.search(pattern, part.material.strip(), re.I)), None)
        color, finish, opacity = found or (PALETTE[index % len(PALETTE)], "matte", 1.0)
    return {
        "label": part.label or part.id,
        "material": part.material,
        "color": part.color or color,
        "finish": part.finish or finish,
        "opacity": round((opacity if part.finish in (None, "glass") else 1.0) * part.opacity, 4),
        "metal": metal if metal and not part.color and (part.finish in (None, "metal")) else None,
    }
