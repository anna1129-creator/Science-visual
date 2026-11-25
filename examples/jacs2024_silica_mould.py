"""Ha et al., JACS 2024, 146, 30741 그림 1 과정 모식도 장면을 서버 API 로 만든다.

실행(서버가 켜진 상태): python examples/jacs2024_silica_mould.py [프로젝트 번호]
- 번호를 주지 않으면 새 프로젝트를 만든다. 주면 그 프로젝트의 장면을 통째로 바꾼다.
- 모양 값은 6-1 헬리코이드 견본과 같고, 시간표 · 씨앗 크기는 논문 값이 아니다(자막에 적음).
"""

import json
import math
import sys
import urllib.request

API = "http://127.0.0.1:8000"
PROJECT = int(sys.argv[1]) if len(sys.argv) > 1 else None

LOOK = {
    "Au": {"base_color": "#fae6ab", "roughness": 0.28, "metalness": 1},
    "Ag": {"base_color": "#fefdfd", "roughness": 0.25, "metalness": 1},
    "Pd": {"base_color": "#ddd9d3", "roughness": 0.3, "metalness": 1},
    "Pt": {"base_color": "#d7d2ca", "roughness": 0.3, "metalness": 1},
}
REF = "Ha et al., J. Am. Chem. Soc. 2024, 146, 30741-30747"
ROT = [15.0, 30.0, 0.0]


def call(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as res:
        return json.loads(res.read() or b"null")


def helicoid(metal, shell=0.0, core="filled"):
    return {"model": "helicoid", "handedness": "right", "material": metal, "edge": 150.0, "gap_width": 15.0, "gap_depth": 35.0,
            "twist": 60.0, "tilt": 30.0, "reach": 1.3, "corner_radius": 18.0, "shell_thickness": shell, "core": core, "resolution": 96}


def obj(oid, name, shape, material, position=(0.0, 0.0, 0.0)):
    return {"id": oid, "name": name, "type": "geometry", "visible": True, "opacity": 1.0,
            "transform": {"position": list(position), "rotation": ROT, "scale": [1.0, 1.0, 1.0]},
            "material": material, "shape": shape}


def track(oid, keys, position=(0.0, 0.0, 0.0)):
    """keys: (시각, 불투명도, 보임, 크기)."""
    return {"object_id": oid, "color_range": [], "transform": [
        {"time": t, "position": list(position), "rotation": ROT, "scale": [s, s, s], "opacity": o, "visible": v} for t, o, v, s in keys]}


SIDE = 240.0
objects = [
    obj("au", "1 Au helicoid (template)", {"kind": "chiral", "chiral": helicoid("Au")}, LOOK["Au"]),
    obj("mould", "2 Silica coating -> chiral silica mould", {"kind": "chiral", "chiral": helicoid("Au", shell=22.0, core="hollow")},
        {"base_color": "#bfe3ff", "roughness": 0.05, "metalness": 0}),
    obj("seed", "3 Achiral Au seed (size schematic)", {"kind": "sphere", "size": [40.0, 40.0, 40.0]}, {**LOOK["Au"], "measured_metal": "Au"}),
    obj("ag_early", "4 Ag early growth (achiral, schematic)", {"kind": "sphere", "size": [40.0, 40.0, 40.0]}, {**LOOK["Ag"], "measured_metal": "Ag"}),
    obj("ag", "5 Ag helicoid", {"kind": "chiral", "chiral": helicoid("Ag")}, LOOK["Ag"]),
    obj("pd", "6 Pd helicoid", {"kind": "chiral", "chiral": helicoid("Pd")}, LOOK["Pd"], (-SIDE, 0.0, -40.0)),
    obj("pt", "6 Pt helicoid", {"kind": "chiral", "chiral": helicoid("Pt")}, LOOK["Pt"], (SIDE, 0.0, -40.0)),
]

# 시각표(초): 0 Au · 2-3.5 실리카 코팅 · 3.5-5.5 다공화(보이는 변화 없음) · 5.5-8 금 녹이기(작아짐) · 8 씨앗만
#            8.5-10 Ag 초기 성장(공) · 10-11.5 주형에 갇혀 헬리코이드 · 12-13 실리카 제거 · 13.5-15 Pd · Pt 등장 · 15-17 셋
CORE = 0.99  # 주형 안쪽 면과 겹쳐 그려지지 않게 1 % 작게
tracks = [
    track("au", [(0, 1, True, 1.0), (2.0, 1, True, CORE), (5.5, 1, True, CORE), (7.6, 1, True, 0.42), (8.0, 0, True, 0.40), (8.05, 0, False, 0.40)]),
    track("mould", [(0, 0, False, 1.0), (2.0, 0, True, 1.0), (3.5, 1, True, 1.0), (12.0, 1, True, 1.0), (13.0, 0, True, 1.0), (13.05, 0, False, 1.0)]),
    track("seed", [(0, 0, False, 1.0), (7.4, 0, True, 1.0), (8.0, 1, True, 1.0), (10.4, 1, True, 1.0), (10.5, 1, False, 1.0)]),
    track("ag_early", [(0, 0, False, 1.0), (8.5, 0, True, 1.0), (8.7, 1, True, 1.1), (10.0, 1, True, 2.4), (11.0, 0, True, 2.6), (11.05, 0, False, 2.6)]),
    track("ag", [(0, 0, False, CORE), (9.8, 0, True, CORE), (11.5, 1, True, CORE), (12.0, 1, True, CORE), (13.0, 1, True, 1.0)]),
    track("pd", [(0, 0, False, 1.0), (13.5, 0, True, 1.0), (15.0, 1, True, 1.0)], (-SIDE, 0.0, -40.0)),
    track("pt", [(0, 0, False, 1.0), (13.5, 0, True, 1.0), (15.0, 1, True, 1.0)], (SIDE, 0.0, -40.0)),
]


def orbit(t, angle_deg, radius, height, target=(0.0, -30.0, 0.0), fov=30.0):
    a = math.radians(angle_deg)
    return {"time": t, "position": [target[0] + radius * math.sin(a), target[1] + height, target[2] + radius * math.cos(a)],
            "target": list(target), "fov": fov}


camera = [orbit(0, -40, 620, 150), orbit(4, -20, 660, 150), orbit(8, 0, 640, 140), orbit(12, 20, 660, 150),
          orbit(13.5, 25, 780, 180), orbit(17, 10, 1120, 240)]
SCHEMATIC = "Schematic: timing and seed size are not from the paper"
captions = [
    {"start": 0.0, "end": 2.2, "place": "upper_left", "title": "Chiral Ag, Pd and Pt helicoids from a chiral silica mould",
     "subtitle": f"{REF} - schematic of Figure 1"},
    {"start": 0.4, "end": 2.2, "place": "lower_left", "title": "1  Au 432 helicoid III (template)",
     "subtitle": "Shape model: rounded cube, 4 tilted gaps per face, 432 symmetry"},
    {"start": 2.2, "end": 5.5, "place": "lower_left", "title": "2  Uniform silica coating, then pores",
     "subtitle": "PEG-thiol capping; silica fills the chiral gaps; hot water (95 °C) makes the shell porous"},
    {"start": 5.5, "end": 8.3, "place": "lower_left", "title": "3  Au etching (5-fold diluted aqua regia, 30 min)",
     "subtitle": "The chiral Au motif is removed; an achiral Au seed remains in the chiral void"},
    {"start": 8.3, "end": 11.8, "place": "lower_left", "title": "4  Seed-mediated Ag growth inside the mould",
     "subtitle": "Ag-nitrile complex added dropwise; growth starts achiral, then the mould confines it"},
    {"start": 11.8, "end": 13.6, "place": "lower_left", "title": "5  Silica shell removed (NaOH with PVP)",
     "subtitle": "Ag helicoid: Ag grown on the Au seed (core-shell)"},
    {"start": 13.6, "end": 17.0, "place": "lower_left", "title": "6  Pd, Ag and Pt helicoids (left to right)",
     "subtitle": SCHEMATIC},
]
scene = {
    "objects": objects,
    "view": {"grid": False, "axes": False, "up_axis": "y", "background": "#05080e"},
    "camera": {k: camera[0][k] for k in ("position", "target", "fov")},
    "animation": {"duration": 17.0, "fps": 24, "interpolation": "smooth", "camera": camera, "tracks": tracks, "captions": captions},
}

if PROJECT is None:
    PROJECT = call("POST", "/projects", {"name": "JACS 2024 silica-mould synthesis (schematic)",
                                         "description": f"Schematic of the process in Figure 1 of {REF}. Timing and seed size are not from the paper."})["id"]
current = call("GET", f"/projects/{PROJECT}")
call("PUT", f"/projects/{PROJECT}/scene", {"scene": scene, "base_revision": current["scene_revision"]})
print(PROJECT)
