"""조립 구조 견본. 분야가 서로 다른 구조를 같은 부품 말로 적은 것 — 값은 설명용으로 정한 것이지 특정 논문의 값이 아니다."""

from app.composed.schema import Composed


def v(name: str, label: str, value: float, unit: str = "nm") -> dict:
    return {"name": name, "label": label, "value": value, "unit": unit, "basis": "assumed"}


EXAMPLES: dict[str, dict] = {
    "chiral_cube": {
        "name": "Cube with a swirling groove on every face",
        "values": [v("edge", "Edge length", 180), v("gap_width", "Gap width", 18), v("gap_depth", "Gap depth", 45), v("corner", "Corner radius", 18)],
        "parts": [{"id": "body", "label": "Gold particle", "material": "Au",
                   "solid": {"kind": "box", "dims": {"x": "edge", "y": "edge", "z": "edge", "round": "corner"}},
                   "cuts": [{"kind": "extrude", "dims": {"height": "2 * gap_depth", "width": "gap_width", "round": "gap_width / 4"}, "position": [0, "edge / 2", 0],
                             "points": [["0.07 * edge", "0.05 * edge"], ["0.28 * edge", "0.11 * edge"], ["0.45 * edge", "0.26 * edge"], ["0.57 * edge", "0.46 * edge"]],
                             "repeats": [{"kind": "symmetry", "group": "cubic"}]}]}],
    },
    "core_shell_rod": {
        "name": "Gold nanorod in a mesoporous silica shell",
        "values": [v("rod_d", "Rod diameter", 20), v("rod_l", "Rod length", 70), v("shell", "Shell thickness", 18), v("pore", "Pore diameter", 4)],
        "parts": [
            {"id": "rod", "label": "Gold nanorod", "material": "Au", "solid": {"kind": "capsule", "dims": {"radius": "rod_d / 2", "length": "rod_l"}}},
            {"id": "silica", "label": "Mesoporous silica", "material": "mesoporous SiO2", "finish": "matte", "coat": {"of": "rod", "thickness": "shell"}, "cuts": [
                {"kind": "box", "dims": {"x": 200, "y": 200, "z": 100}, "position": [0, 0, 50]},
                {"kind": "cylinder", "dims": {"radius": "pore / 2", "height": "rod_d + 2 * shell + 4"}, "axis": [0, 0, 1],
                 "repeats": [{"kind": "grid", "dims": {"nx": 5, "ny": 12, "dx": "pore * 2", "dy": "pore * 2"}}]}]},
        ],
    },
    "hollow_sphere": {
        "name": "Hollow sphere with a movable core",
        "values": [v("outer", "Outer diameter", 260), v("wall", "Wall thickness", 22), v("core", "Core diameter", 90)],
        "parts": [
            {"id": "shell", "label": "Carbon shell", "material": "carbon", "solid": {"kind": "sphere", "dims": {"radius": "outer / 2"}}, "hollow": "wall",
             "cuts": [{"kind": "box", "dims": {"x": "outer", "y": "outer", "z": "outer"}, "position": ["outer / 2", "outer / 2", "outer / 2"]}]},
            {"id": "core", "label": "Silicon core", "material": "Si", "solid": {"kind": "sphere", "dims": {"radius": "core / 2"}, "position": [0, "-outer / 2 + wall + core / 2", 0]}},
        ],
    },
    "gyroid": {
        "name": "Gyroid scaffold",
        "values": [v("cell", "Unit cell", 100), v("wall", "Wall thickness", 18), v("size", "Block size", 260)],
        "parts": [{"id": "network", "label": "Gyroid network", "material": "TiO2", "color": "#7fa6c9",
                   "solid": {"kind": "network", "variant": "gyroid", "dims": {"cell": "cell", "wall": "wall"}},
                   "within": [{"kind": "box", "dims": {"x": "size", "y": "size", "z": "size"}}]}],
    },
    "microneedles": {
        "name": "Microneedle patch",
        "values": [v("height", "Needle height", 600), v("base", "Base width", 250), v("gap", "Needle pitch", 500), v("plate", "Backing thickness", 120)],
        "parts": [
            {"id": "needles", "label": "Dissolving needles", "material": "polymer", "color": "#8fc3d6",
             "solid": {"kind": "cone", "dims": {"bottom": "base / 2", "top": 6, "height": "height"}, "position": [0, "height / 2", 0],
                       "repeats": [{"kind": "grid", "dims": {"nx": 5, "nz": 5, "dx": "gap", "dz": "gap"}}]}},
            {"id": "backing", "label": "Backing layer", "material": "polyimide",
             "solid": {"kind": "box", "dims": {"x": "5 * gap", "y": "plate", "z": "5 * gap", "round": 30}, "position": [0, "-plate / 2", 0]}},
        ],
    },
    "dna_origami": {
        "name": "Gold particles on a DNA origami bundle",
        "values": [v("bundle", "Bundle length", 100), v("strand", "Helix diameter", 2.4), v("particle", "Particle diameter", 10), v("radius", "Helix radius of the particles", 14),
                   v("pitch", "Pitch", 57), v("count", "Particles", 9, "count")],
        "parts": [
            {"id": "helices", "label": "DNA helix bundle", "material": "DNA",
             "solid": {"kind": "cylinder", "dims": {"radius": "strand / 2", "height": "bundle"},
                       "repeats": [{"kind": "ring", "dims": {"count": 6, "radius": "strand"}}, {"kind": "ring", "dims": {"count": 1, "radius": 0}}]}},
            {"id": "particles", "label": "Gold nanoparticles", "material": "Au",
             "solid": {"kind": "sphere", "dims": {"radius": "particle / 2"},
                       "repeats": [{"kind": "helix", "dims": {"count": "count", "radius": "radius", "pitch": "pitch", "turns": 1}}]}},
        ],
    },
    "finfet": {
        "name": "FinFET",
        "values": [v("fin_w", "Fin width", 7), v("fin_h", "Fin height", 42), v("gate_l", "Gate length", 18), v("oxide", "Gate oxide", 2), v("pitch", "Fin pitch", 30)],
        "parts": [
            {"id": "substrate", "label": "Substrate", "material": "Si", "solid": {"kind": "box", "dims": {"x": 100, "y": 16, "z": 110}, "position": [0, -20, 0]}},
            {"id": "sti", "label": "Isolation oxide", "material": "SiO2", "opacity": 1, "finish": "matte", "solid": {"kind": "box", "dims": {"x": 100, "y": 12, "z": 110}, "position": [0, -6, 0]}},
            {"id": "fins", "label": "Fins", "material": "Si", "color": "#7b8fb5",
             "solid": {"kind": "box", "dims": {"x": "fin_w", "y": "fin_h + 12", "z": 110}, "position": [0, "fin_h / 2 - 6", 0], "repeats": [{"kind": "grid", "dims": {"nx": 3, "dx": "pitch"}}]}},
            {"id": "gate", "label": "Gate metal", "material": "W", "solid": {"kind": "box", "dims": {"x": 100, "y": "fin_h + 16", "z": "gate_l"}, "position": [0, "(fin_h + 16) / 2", 0]},
             "cuts": [{"kind": "box", "dims": {"x": "fin_w + 2 * oxide", "y": "2 * (fin_h + oxide)", "z": 200}, "repeats": [{"kind": "grid", "dims": {"nx": 3, "dx": "pitch"}}]}]},
            {"id": "oxide", "label": "Gate oxide", "material": "HfO2", "color": "#e2b04a",
             "solid": {"kind": "box", "dims": {"x": "fin_w + 2 * oxide", "y": "fin_h + oxide", "z": "gate_l + 3"}, "position": [0, "(fin_h + oxide) / 2", 0],
                       "repeats": [{"kind": "grid", "dims": {"nx": 3, "dx": "pitch"}}]}},
        ],
    },
    "liposome": {
        "name": "Liposome with a drug inside (cut open)",
        "values": [v("size", "Liposome diameter", 80), v("membrane", "Bilayer thickness", 5), v("head", "Head group diameter", 2.6)],
        "parts": [
            {"id": "outer", "label": "Outer head groups", "material": "lipid", "solid": {"kind": "sphere", "dims": {"radius": "head / 2"},
             "repeats": [{"kind": "on_sphere", "dims": {"count": 2600, "radius": "size / 2"}}]}, "within": [{"kind": "box", "dims": {"x": 200, "y": 200, "z": 100}, "position": [0, 0, -50]}]},
            {"id": "tails", "label": "Lipid tails", "material": "membrane", "color": "#f3dcae", "solid": {"kind": "sphere", "dims": {"radius": "size / 2 - head / 2"}}, "hollow": "membrane - head",
             "cuts": [{"kind": "box", "dims": {"x": 200, "y": 200, "z": 100}, "position": [0, 0, 50]}]},
            {"id": "drug", "label": "Drug molecules", "color": "#c65b5b", "solid": {"kind": "polyhedron", "facets": [{"h": 1, "k": 1, "l": 1, "distance": 2}],
             "repeats": [{"kind": "scatter", "dims": {"count": 26, "x": 42, "y": 42, "z": 20, "gap": 6, "seed": 3}}]}},
        ],
    },
    "microfluidic": {
        "name": "Microfluidic droplet chip",
        "values": [v("width", "Channel width", 100), v("depth", "Channel depth", 60)],
        "parts": [
            {"id": "chip", "label": "PDMS chip", "material": "PDMS", "opacity": 0.9, "solid": {"kind": "box", "dims": {"x": 2200, "y": 240, "z": 1200, "round": 20}},
             "cuts": [{"kind": "box", "dims": {"x": 2400, "y": "depth", "z": "width"}}, {"kind": "box", "dims": {"x": "width", "y": "depth", "z": 1400}, "position": [-500, 0, 0]}]},
            {"id": "droplets", "label": "Droplets", "color": "#e0913c", "solid": {"kind": "capsule", "dims": {"radius": "depth / 2", "length": 130}, "axis": [1, 0, 0],
             "position": [350, 0, 0], "repeats": [{"kind": "grid", "dims": {"nx": 5, "dx": 260}}]}},
            {"id": "glass", "label": "Glass slide", "material": "glass", "solid": {"kind": "box", "dims": {"x": 2400, "y": 100, "z": 1400}, "position": [0, -170, 0]}},
        ],
    },
}


def example(name: str) -> Composed:
    return Composed.model_validate(EXAMPLES[name])
