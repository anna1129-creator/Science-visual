"""견본 구조. 값마다 논문 문장을 그대로 인용하고 쪽을 적는다. 논문에 없는 값은 unstated 에 이름을 적고 출처를 비워 둔다.

확인 방법: 논문 PDF 의 글자를 이 컴퓨터에서 읽어 문장을 옮겼다(2026-11-24).
"""

KUZYK_FIG1 = (
    "Left- and right-handed nanohelices (diameter 34 nm, helical pitch 57 nm) are formed by nine gold nanoparticles "
    "each of diameter 10 nm that are attached to the surface of DNA origami 24-helix bundles (each of diameter 16 nm)."
)
KUZYK_REF = "Kuzyk et al., Nature 483, 311–314 (2012), doi:10.1038/nature10889"


def _quote(value, note: str | None = None) -> dict:
    return {"kind": "preset", "value": value, "label": f"{KUZYK_REF}, Fig. 1a", "page": 312, "quote": KUZYK_FIG1, "note": note}


PRESETS = [
    {
        "id": "kuzyk2012_au_helix",
        "model": "particle_helix",
        "reference": KUZYK_REF,
        "structure": {
            "model": "particle_helix",
            "handedness": "right",
            "material": "Au",
            "particle_diameter": 10.0,
            "count": 9,
            "turns": 1.0,
            "helix_radius": 17.0,
            "pitch": 57.0,
            "scaffold_diameter": 16.0,
        },
        "sources": {
            "material": _quote("Au"),
            "particle_diameter": _quote(10.0),
            "count": _quote(9),
            "helix_radius": _quote(17.0, "half of the stated helix diameter 34 nm, read as the diameter of the particle-centre helix"),
            "pitch": _quote(57.0),
            "scaffold_diameter": _quote(16.0),
        },
        "unstated": ["turns"],
        "notes": [
            {
                "page": 312,
                "label": f"{KUZYK_REF}, Fig. 1c",
                "quote": "Circular dichroism is measured as the difference in absorbance ΔA = ALCP − ARCP of left-hand-circularly "
                         "polarized (LCP) and right-hand-circularly polarized (RCP) light as a function of wavelength.",
            },
            {
                "page": 312,
                "label": f"{KUZYK_REF}, Fig. 2",
                "quote": "Experimental (a and c) and theoretical (b and d) CD spectra of left-handed (red lines) and right-handed "
                         "(blue lines) helices of nine gold nanoparticles show characteristic bisignate signatures in the visible.",
            },
        ],
    },
]
