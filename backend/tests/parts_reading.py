"""AI 가 논문을 읽고 돌려준 것처럼 만든 답(부품으로 적은 구조). 분야가 다른 두 가지. 실제 논문의 값이 아니다."""

import json


def S(kind, dims=None, at=None, **rest):
    return {"kind": kind, "dims": dims or {}, **({"position": at} if at else {}), **rest}


def V(name, label, value, unit="nm", basis="stated_in_text", page=1, quote=""):
    return {"name": name, "label": label, "value": value, "unit": unit, "basis": basis, "page": page, "quote": quote}


def P(pid, label, material, shape, page=1, quote="", **rest):
    return {"id": pid, "label": label, "material": material, "color": "", "finish": "auto", "opacity": 1, **rest, "shape_json": json.dumps(shape), "page": page, "quote": quote}


def step(order, name, conditions, parts, apparatus="none"):
    return {"order": order, "name": name, "conditions": conditions, "parts": parts, "apparatus": apparatus, "page": 1, "quote": ""}


def shot(kind, title, subtitle="", **rest):
    return {"kind": kind, "duration": 3, "title": title, "subtitle": subtitle, "metal": None, "metals": [], "amount": None, "stages": [], "sizes": [],
            "variants": [], "parts": [], "vary_name": "", "vary_values": [], "page": 1, "quote": "", **rest}


def layer(below: str, thick: str):
    return S("box", {"x": "w", "y": thick, "z": "w"}, [0, f"{below} + {thick} / 2", 0])


TEXT = ("The perovskite layer was 500 nm thick and the ITO was 150 nm thick. "
        "The hole transport layer was 40 nm thick. Gold contacts of 80 nm were evaporated.")

SOLAR_CELL = {
    "values": [], "summary": "",
    "structure": {
        "name": "Perovskite solar cell", "handedness": "right",
        "values": [V("w", "Drawn width", 1600, basis="assumed", page=0), V("glass", "Drawn glass thickness", 300, basis="assumed", page=0),
                   V("ito", "ITO thickness", 150, quote="the ITO was 150 nm thick"), V("etl", "SnO2 thickness", 60, basis="assumed", page=0),
                   V("pvk", "Perovskite thickness", 500, quote="The perovskite layer was 500 nm thick"),
                   V("htl", "Hole transport layer", 40, quote="The hole transport layer was 40 nm thick"),
                   V("gold", "Gold contact", 80, quote="Gold contacts of 80 nm were evaporated")],
        "parts": [P("glass_slide", "Glass", "glass", {"solid": layer("0", "glass")}), P("ito_film", "ITO", "ITO", {"solid": layer("glass", "ito")}),
                  P("sno2", "SnO2", "SnO2", {"solid": layer("glass + ito", "etl")}),
                  P("perovskite", "Perovskite", "perovskite", {"solid": layer("glass + ito + etl", "pvk")}),
                  P("spiro", "Hole transport layer", "Spiro-OMeTAD", {"solid": layer("glass + ito + etl + pvk", "htl")}),
                  P("contacts", "Gold contacts", "Au", {"solid": S("box", {"x": "w / 6", "y": "gold", "z": "w * 0.8"},
                                                                   [0, "glass + ito + etl + pvk + htl + gold / 2", 0], repeats=[{"kind": "grid", "dims": {"nx": 3, "dx": "w / 3.2"}}])}),
                  P("broken", "Broken part", "", {"solid": S("sphere", {"radius": "nothing"})})],
        "final_parts": ["glass_slide", "ito_film", "sno2", "perovskite", "spiro", "contacts"]},
    "steps": [step(1, "Clean the ITO glass", "Sonicated in acetone and ethanol, 15 min each", ["glass_slide", "ito_film"]),
              step(2, "Spin-coat SnO2", "SnO2 colloid, 4000 rpm for 30 s, annealed at 150 °C for 30 min", ["glass_slide", "ito_film", "sno2"], "spin_coater"),
              step(3, "Deposit the perovskite", "PbI2 and FAI in DMF, annealed at 100 °C for 60 min", ["glass_slide", "ito_film", "sno2", "perovskite"]),
              step(4, "Spin-coat the hole transport layer", "Spiro-OMeTAD, 3000 rpm for 30 s", ["glass_slide", "ito_film", "sno2", "perovskite", "spiro"]),
              step(5, "Evaporate gold contacts", "Thermal evaporation under vacuum", ["glass_slide", "ito_film", "sno2", "perovskite", "spiro", "contacts"], "chamber"),
              step(6, "Measure the J–V curve", "AM 1.5G, 100 mW per square centimetre", [], "light")],
    "storyboard": {"title": "Planar perovskite solar cell", "reference": "Made-up test paper", "note": "", "palette": "doc_slate",
                   "subject": {"model": "composed", "material": "Au", "handedness": "right", "params": []},
                   "shots": [shot("intro", "ITO glass"), shot("add_parts", "Layer by layer", parts=["sno2", "perovskite", "spiro"]),
                             shot("add_parts", "Gold contacts", parts=["contacts"]), shot("coat", "Not possible here", amount=5),
                             shot("vary", "Absorber thickness", "Three film thicknesses", vary_name="pvk", vary_values=[300, 500, 900])]},
}

HALF = S("box", {"x": 400, "y": 400, "z": 400}, [0, 0, 200])
HOLLOW_CARRIER = {
    "values": [], "summary": "",
    "structure": {
        "name": "Drug-loaded hollow silica carrier", "handedness": "right",
        "values": [V("template", "Template diameter", 120), V("shell", "Silica shell", 25), V("pore", "Pore diameter", 12, basis="measured_from_figure"),
                   V("drug", "Drawn drug size", 9, basis="assumed", page=0)],
        "parts": [P("ps", "Polystyrene template", "polystyrene", {"solid": S("sphere", {"radius": "template / 2"})}),
                  P("silica", "Mesoporous silica", "SiO2", {"coat": {"of": "ps", "thickness": "shell"}, "cuts": [HALF, S(
                      "cylinder", {"radius": "pore / 2", "height": "4 * shell"}, repeats=[{"kind": "on_sphere", "dims": {"count": 60, "radius": "template / 2 + shell / 2"}}])]},
                    finish="matte"),
                  P("dox", "Doxorubicin", "", {"solid": S("sphere", {"radius": "drug / 2"}, repeats=[{"kind": "scatter", "dims": {"count": 40, "x": 70, "y": 70, "z": 70, "gap": "drug"}}])}, color="#d1495b"),
                  P("peg", "PEG chains", "PEG", {"solid": S("tube", {"radius": 1.6, "turns": 1.5, "coil_radius": 3, "pitch": 12}, repeats=[
                      {"kind": "on_sphere", "dims": {"count": 120, "radius": "template / 2 + shell + 8"}}]), "within": [S("box", {"x": 400, "y": 400, "z": 400}, [0, 0, -200])]})],
        "final_parts": ["silica", "dox", "peg"]},
    "steps": [step(1, "Polystyrene templates", "Styrene polymerised with KPS at 70 °C for 12 h", ["ps"], "beaker"),
              step(2, "Silica coating", "TEOS, CTAB and ammonia at 25 °C for 24 h", ["ps", "silica"], "beaker"),
              step(3, "Remove the template", "Calcined at 550 °C for 6 h", ["silica"], "furnace"),
              step(4, "Load the drug", "Doxorubicin in PBS, stirred for 24 h", ["silica", "dox"], "beaker"),
              step(5, "PEG coating", "PEG-silane in ethanol for 12 h", ["silica", "dox", "peg"], "beaker"),
              step(6, "Image by TEM", "200 kV", [], "microscope")],
    "storyboard": {"title": "Hollow silica carriers for drug delivery", "reference": "Made-up test paper", "note": "", "palette": "doc_ink",
                   "subject": {"model": "composed", "material": "Au", "handedness": "right", "params": []},
                   "shots": [shot("intro", "Template"), shot("add_parts", "Silica shell", parts=["silica"]), shot("remove_parts", "Template removed", parts=["ps"]),
                             shot("add_parts", "Drug loading", parts=["dox", "peg"]),
                             shot("vary", "Shell thickness", vary_name="shell", vary_values=[10, 25, 40])]},
}
