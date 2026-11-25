"""예시 줄거리(API 키 없이 흐름을 시험하는 용도). 값의 근거는 사람이 PDF 를 읽고 적었다(2026-11-25).

- ha2024_silica_mould: Ha 외, JACS 2024 — 금 헬리코이드 → 실리카 주형 → Ag · Pd · Pt 헬리코이드(그림 1 과정).
  한 변 · 껍질 두께는 TEM 그림의 100 nm 축척 막대로 잰 추정값, 틈 폭은 본문 값(10–20 nm 의 위쪽).
- kuzyk2012_helix: Kuzyk 외, Nature 2012 — DNA 오리가미 위 금 나노입자 9개 나선, 오른손 · 왼손.
"""

from app.chiral.presets import KUZYK_FIG1, KUZYK_REF

HA_REF = "Ha et al., J. Am. Chem. Soc. 2024, 146, 30741–30747"
HA_TEM = "(c), (d) TEM images of Au helicoids before (c) and after (d) silica coating (scale bar: 100 nm)."
HA_GAPS = "complex nanometer gaps (10−20 nm) in the Au helicoids were almost entirely preserved during the transfer process."

EXAMPLES = {
    "ha2024_silica_mould": {
        "title": "Chiral Ag, Pd and Pt helicoids grown in a chiral silica mould",
        "reference": HA_REF,
        "subject": {
            "model": "helicoid", "material": "Au", "handedness": "right",
            "params": [
                {"name": "edge", "value": 190, "basis": "measured_from_figure", "page": 2, "quote": HA_TEM},
                {"name": "gap_width", "value": 20, "basis": "stated_in_text", "page": 4, "quote": HA_GAPS},
                {"name": "gap_depth", "value": 50, "basis": "assumed", "page": None, "quote": ""},
                {"name": "shell_thickness", "value": 50, "basis": "measured_from_figure", "page": 2, "quote": HA_TEM},
            ],
        },
        "shots": [
            {"kind": "intro", "duration": 3, "title": "Au 432 helicoid III (template)",
             "subtitle": "Cube with chiral tilted gaps at each edge (Figure 1, Figure 2b)"},
            {"kind": "coat", "duration": 3, "amount": 50, "title": "Uniform silica coating",
             "subtitle": "PEG capping, Stöber method; silica fills the chiral gaps (Figure 2d)"},
            {"kind": "note", "duration": 2, "title": "Porous structure formation",
             "subtitle": "Hot water incubation (Si–O–Si bond dissolution)"},
            {"kind": "etch_to_seed", "duration": 3.5, "amount": 18, "title": "Au etching",
             "subtitle": "5-fold diluted aqua regia; an achiral Au seed remains in the chiral void (Figure 3)"},
            {"kind": "grow_fill", "duration": 4, "metal": "Ag", "title": "Ag growth inside the mould",
             "subtitle": "Ag-nitrile complex added dropwise; growth starts achiral, then the mould confines it (Figure 4)"},
            {"kind": "remove_shell", "duration": 2.5, "title": "Silica etching",
             "subtitle": "NaOH with PVP; Ag helicoid (Ag on the Au seed)"},
            {"kind": "compare_materials", "duration": 4, "metals": ["Pd", "Ag", "Pt"], "title": "Pd, Ag and Pt helicoids",
             "subtitle": "The same mould route for each metal (left to right)"},
        ],
        "note": "Schematic: timing, seed size and camera are not from the paper; sizes measured on TEM scale bars.",
    },
    "kuzyk2012_helix": {
        "title": "Gold nanoparticle helices on DNA origami",
        "reference": KUZYK_REF,
        "subject": {
            "model": "particle_helix", "material": "Au", "handedness": "right",
            "params": [
                {"name": "particle_diameter", "value": 10, "basis": "stated_in_text", "page": 312, "quote": KUZYK_FIG1},
                {"name": "count", "value": 9, "basis": "stated_in_text", "page": 312, "quote": KUZYK_FIG1},
                {"name": "helix_radius", "value": 17, "basis": "stated_in_text", "page": 312, "quote": KUZYK_FIG1},
                {"name": "pitch", "value": 57, "basis": "stated_in_text", "page": 312, "quote": KUZYK_FIG1},
                {"name": "scaffold_diameter", "value": 16, "basis": "stated_in_text", "page": 312, "quote": KUZYK_FIG1},
            ],
        },
        "shots": [
            {"kind": "intro", "duration": 4, "title": "Nine gold nanoparticles on a DNA origami bundle",
             "subtitle": "Helix diameter 34 nm, pitch 57 nm, particles 10 nm (Fig. 1a)"},
            {"kind": "compare_handedness", "duration": 5, "title": "Left- and right-handed nanohelices",
             "subtitle": "Mirror images give opposite circular dichroism (Fig. 2)"},
        ],
        "note": "Schematic: timing and camera are not from the paper.",
    },
}
