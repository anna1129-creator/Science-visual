"""논문에서 읽은 결과(단계 · 값 · 줄거리) → 그림 계획. AI 를 부르지 않고 적힌 글만 규칙으로 읽는다.

- 단계마다: 무엇이 만들어졌나(모양 · 물질 · 껍질), 무엇에서 왔나(화살표), 조건(시약 · 온도 · 시간), 크기, 쪽.
- 모양은 단계 이름 · 조건에 적힌 낱말에서만 정한다. 적혀 있지 않으면 모양 없이 용기(비커 · 원심관)로 둔다 — 지어내지 않는다.
- 한 단계가 두 가지 씨앗을 쓰거나(갈래가 만남) 씨앗을 새로 만들면(새 갈래) 화살표도 그렇게 잇는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

METALS = {"Au": ("au", "gold"), "Ag": ("ag", "silver"), "Pd": ("pd", "palladium"), "Pt": ("pt", "platinum"), "Cu": ("cu", "copper")}
SHAPES = [  # 앞에 있는 것이 먼저(육팔면체가 팔면체보다 먼저)
    ("cuboctahedron", r"cub[o-]?octahedr"), ("rhombic_dodecahedron", r"rhombic\s+dodecahedr"), ("octahedron", r"octahedr|\bocta-"),
    ("cube", r"\bcub(?:e|es|ic)\b|nanocube|\bcube-"), ("rod", r"nanorod|\brods?\b"), ("cluster", r"nanocluster|ultrafine|\bclusters?\b"),
    ("sphere", r"spheric|nanosphere|\bspheres?\b"),
]
SUBJECT = r"helicoid|\bchiral (?:growth|au|ag|gold|silver|nano)"
CHEMICAL = re.compile(r"(?<![\w-])(?:[A-Z][A-Za-z0-9]*(?:[·−-][A-Z0-9][A-Za-z0-9]*)+|[A-Z][a-z]?(?:[A-Z0-9][a-z0-9]?)+[A-Za-z0-9]*|\([RS]\)-[A-Z]\w+)")
WORD_CHEMICALS = ("ascorbic acid", "aqua regia", "acetonitrile", "ethanol", "hot water", "polyethylene glycol", "L-glutathione", "ammonia", "TEOS")
NOT_CHEMICAL = re.compile(r"^(?:UV|Milli-Q|Si[−-]O[−-]Si|Au\d|LSPR|CD|SEM|TEM|EDS|II+|IV|Milli|A|B|Protocol|PBS|AM|RT|RH|Stöber|Si[−-]?O|AuNCs?|AuNPs?|Octa.*|Cube.*|[A-Z]\d*)$|AuNP|AuNC|^\W")
TEMPERATURE = re.compile(r"(?<![\d.])(\d{1,4}(?:\s*[–−-]\s*\d{1,4})?)\s*°\s*C")
DURATION = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?(?:\s*[–−-]\s*\d+)?)\s*(h|hours?|min|minutes?|s|days?)\b")
SIZE = re.compile(r"~?\s*(\d+(?:\.\d+)?(?:\s*[–−-]\s*\d+(?:\.\d+)?)?)\s*nm\b")


@dataclass
class Look:
    """한 단계가 끝났을 때의 모습."""

    shape: str | None = None     # sphere · cluster · octahedron … · subject(주인공 구조) · None(모름)
    metal: str = "Au"
    shell: bool = False
    porous: bool = False
    cavity: bool = False         # 껍질 안에 주인공 모양의 빈 속
    seed: bool = False           # 빈 속에 남은 작은 씨앗
    tube: bool = False           # 원심관(씻기)
    parts: tuple[str, ...] = ()  # 조립 구조에서 이 단계에 있는 부품들
    apparatus: str = ""          # 부품이 없을 때 그릴 기구(빈 글이면 예전 규칙: 비커)
    view: tuple[float, float] | None = None  # 보는 방향(좌우 · 위아래 각도). 없으면 모양마다 정한 방향


@dataclass
class Node:
    index: int
    title: str
    look: Look
    page: int | None
    verified: bool
    chemicals: list[str] = field(default_factory=list)
    settings: list[str] = field(default_factory=list)  # 온도 · 시간
    size: str = ""
    inputs: list[int] = field(default_factory=list)


@dataclass
class Callout:
    label: str
    value: str
    estimated: bool
    page: int | None


@dataclass
class Sample:
    """나란히 놓는 비교 하나."""

    label: str
    metal: str
    handedness: str
    size: float | None = None
    values: dict | None = None   # 조립 구조에서 바꾼 값
    material: str | None = None  # 바꾼 금속(조립 구조)


@dataclass
class Plan:
    title: str
    reference: str
    nodes: list[Node]
    callouts: list[Callout]
    comparisons: list[tuple[str, str, list[Sample]]]  # (제목, 설명, 비교들)
    structure: dict                                   # 주인공 모형 설정


def _range(text: str) -> str:
    """45 - 60 → 45–60."""
    return re.sub(r"\s*[–−-]\s*", "–", text)


def shape_in(text: str) -> str | None:
    low = text.lower()
    if re.search(SUBJECT, low):
        return "subject"
    return next((name for name, pattern in SHAPES if re.search(pattern, low)), None)


def shapes_in(text: str) -> list[str]:
    return [name for name, pattern in SHAPES if re.search(pattern, text.lower())]


def metals_in(text: str) -> list[str]:
    found = []
    for symbol, (short, word) in METALS.items():
        at = re.search(rf"(?<![A-Za-z]){short.capitalize()}(?![a-z])", text) or re.search(word, text.lower())
        if at:
            found.append((at.start(), symbol))
    return [m for _, m in sorted(found)]


def chemicals_in(text: str, limit: int = 5) -> list[str]:
    """조건 글의 시약 이름(적힌 순서, 같은 것은 한 번)."""
    found: list[tuple[int, str]] = [(m.start(), m.group(0)) for m in CHEMICAL.finditer(text) if not NOT_CHEMICAL.match(m.group(0))]
    found += [(m.start(), word) for word in WORD_CHEMICALS for m in re.finditer(re.escape(word), text, re.I)]
    out: list[str] = []
    for _, name in sorted(found):
        name = re.sub(r"·\d?H2O.*$", "", name)
        if len(name) > 1 and not any(name.lower() in o.lower() or o.lower() in name.lower() for o in out):
            out.append(name)
    if "polyethylene glycol" in (o.lower() for o in out):  # 같은 것의 줄임말
        out = [o for o in out if o != "PEG"]
    return out[:limit]


def settings_in(text: str) -> list[str]:
    """온도와 가장 긴 시간."""
    out = []
    warm = [m.group(1) for m in TEMPERATURE.finditer(text) if not re.search(r"(?:stor(?:e|age)|kept|fridge)[^.;]*$", text[max(0, m.start() - 40):m.start()].lower())]
    if warm:
        mild = [w for w in warm if float(re.split(r"\s*[–−-]\s*", w)[-1]) >= 15]  # 얼음물 · 보관 온도보다 반응 온도
        out.append(f"{_range((mild or warm)[-1])} °C")
    per = {"h": 3600, "m": 60, "s": 1, "d": 86400}
    best = max(((float(re.split(r"[–−-]", m.group(1))[-1]) * per[m.group(2)[0]], m) for m in DURATION.finditer(text)), key=lambda x: x[0], default=None)
    if best and best[0] >= 30:
        out.append(f"{_range(best[1].group(1))} {'min' if best[1].group(2).startswith('m') else best[1].group(2)[0]}")
    return out


def size_near(text: str, shape: str | None) -> str:
    """모양 낱말 바로 앞뒤에 적힌 크기("38 nm octahedra", "octahedra (45–60 nm edges)")."""
    pattern = SUBJECT if shape == "subject" else dict(SHAPES).get(shape or "", "")
    if not pattern:
        return ""
    for m in SIZE.finditer(text):
        after = text[m.end():m.end() + 24].lower()
        if re.match(rf"\W*(?:au |gold |chiral |diameter )*(?:{pattern})", after) or (re.match(r"\W*edges?\b", after) and shape != "sphere"):
            return _range(m.group(1)) + " nm"
    return ""


def _short(name: str) -> str:
    name = re.sub(r"\s*\([^)]*\)", "", name).strip()
    return name[:1].upper() + name[1:]


def nodes_of(steps: list[dict], metal: str) -> list[Node]:
    nodes: list[Node] = []
    state = Look(metal=metal)
    for i, step in enumerate(sorted(steps, key=lambda s: s.get("order") or 0)):
        name, text = step.get("name") or "", step.get("conditions") or ""
        low = name.lower()
        named = shape_in(name)
        metals = metals_in(name)
        look = replace(state, tube=False)
        fresh = False
        if re.search(r"etch", low):
            if re.search(r"silica|sio2|shell|mou?ld", low):
                look = replace(look, shell=False, porous=False, cavity=False, seed=False)
            else:
                look = replace(look, cavity=look.shell, seed=bool(re.search(r"seed", text.lower())))
        elif re.search(r"coat|capping|encapsulat|shell (?:growth|formation)", low):
            look = replace(look, shell=True)
        elif re.search(r"porous|pore", low):
            look = replace(look, porous=True)
        elif re.search(r"purif|centrifug|wash|redispers", low):
            look = replace(look, tube=True, shape=named or look.shape)
        elif re.search(r"solution|stock|glassware", low) and not re.search(r"synthes|chiral growth", low):
            look, named = Look(metal=look.metal), None  # 용액 준비: 입자가 없다
        elif look.cavity and metals:
            look = replace(look, metal=metals[0], cavity=False, seed=False)
        elif named or re.search(r"grow|synthes|nucleat|prepar", low):
            shape = named or shape_in(text) or look.shape
            fresh = shape in ("cluster", "sphere") and any(n.look.shape for n in nodes) and not re.search(r"verif|decompos", low)
            look = Look(shape=shape, metal=metals[0] if metals else look.metal)
        previous = nodes[-1] if nodes else None
        inputs = [previous.index] if previous and not fresh else []
        # "octahedral or cubic seeds": 앞에서 만든 씨앗들에서 화살표가 모인다
        if look.shape == "subject" and not look.shell and re.search(r"seed", text.lower()) and not look.tube:
            wanted = [s for s in shapes_in(text) if s not in ("sphere", "cluster")]
            made = [max((n.index for n in nodes if n.look.shape == s), default=None) for s in wanted]
            made = [m for m in made if m is not None]
            parallel = previous is not None and previous.look.shape == "subject" and not previous.look.tube
            if made and (len(made) > 1 or parallel):
                inputs = made
        blob = f"{name}. {text}"
        nodes.append(Node(i, _short(name), look, step.get("page"), bool(step.get("verified")), chemicals_in(text),
                          settings_in(text), size_near(blob, look.shape) if not look.tube else "", inputs))
        if look.shape or look.shell:
            state = replace(look, tube=False)
    return nodes


def nodes_from_parts(steps: list[dict]) -> list[Node]:
    """단계마다 있는 부품이 적힌 읽기. 부품을 마지막으로 가진 단계에서 화살표가 온다(따로 만든 것은 새 갈래, 합치면 만남)."""
    nodes: list[Node] = []
    above: dict[int, set[int]] = {}
    for i, step in enumerate(sorted(steps, key=lambda s: s.get("order") or 0)):
        name, text = step.get("name") or "", step.get("conditions") or ""
        parts, vessel = tuple(step.get("parts") or ()), step.get("apparatus") or "none"
        last = {p: max((n.index for n in nodes if p in n.look.parts), default=None) for p in parts}
        found = sorted({v for v in last.values() if v is not None})
        inputs = [v for v in found if not any(v in above[o] for o in found if o != v)]
        if not inputs and nodes and not (parts and nodes[-1].look.parts):
            inputs = [nodes[-1].index]
        found_chemicals = chemicals_in(text)
        above[i] = set(inputs) | {a for v in inputs for a in above[v]}
        nodes.append(Node(i, _short(name), Look(tube=vessel == "tube", parts=parts, apparatus=vessel), step.get("page"), bool(step.get("verified")),
                          found_chemicals or conditions_of(text), settings_in(text) if found_chemicals else [], "", inputs))
    return nodes


def conditions_of(text: str) -> list[str]:
    """시약 이름이 없는 단계(장비 · 측정)는 조건 글의 첫 토막을 그대로."""
    first = re.split(r"[;.](?:\s|$)", text.strip())[0].strip()
    return [first] if first else []


LABELS = {"edge": "Edge length", "gap_width": "Gap width", "gap_depth": "Gap depth", "corner_radius": "Corner radius",
          "shell_thickness": "Shell thickness", "seed_diameter": "Seed diameter"}


def callouts_of(values: list[dict]) -> list[Callout]:
    out = []
    for v in values:
        if v.get("value") is None:
            continue
        label = LABELS.get(v["field"])
        if label is None:
            label = re.split(r"[,(:;.]| for | used ", v.get("note") or "")[0].strip()[:40]
        if label:
            estimated = v.get("basis") != "stated_in_text"
            unit = {"deg": "°", "degree": "°", "degrees": "°", "°": "°"}.get(v["unit"], f" {v['unit']}")
            out.append(Callout(label, f"{'≈ ' if estimated else ''}{v['value']:g}{unit}", estimated, v.get("page")))
    return out


def _length(value: float) -> str:
    """nm 값을 읽기 쉬운 단위로."""
    for size, unit in ((1e6, "mm"), (1e3, "µm")):
        if abs(value) >= size:
            return f"{value / size:g} {unit}"
    return f"{value:g} nm"


def callouts_from_values(values: list[dict]) -> list[Callout]:
    """조립 구조의 값 가운데 논문에서 온 것만(정한 값은 적지 않는다)."""
    out = []
    for v in values:
        if v["basis"] in ("stated_in_text", "measured_from_figure"):
            estimated = v["basis"] != "stated_in_text"
            text = _length(v["value"]) if v["unit"] == "nm" else f"{v['value']:g}{'°' if v['unit'] == 'deg' else ''}"
            out.append(Callout(v["label"] or v["name"], f"{'≈ ' if estimated else ''}{text}", estimated, v["page"]))
    return out[:9]


def comparisons_of(shots: list[dict], metal: str, hand: str) -> list[tuple[str, str, list[Sample]]]:
    """줄거리의 비교 장면들. 글에 크기가 여럿 적힌 장면("180, 115, and 85 nm helicoids")도 비교로."""
    out = []
    for shot in shots:
        kind, samples = shot.get("kind"), []
        if kind == "compare_materials":
            samples = [Sample(m, m, hand, material=m) for m in shot.get("metals") or []]
        elif kind == "compare_handedness":
            sides = [s.strip() for s in re.split(r"\s+vs\.?\s+", shot.get("title") or "")]
            first = [w for w in sides[0].split()][-1:] if len(sides) == 2 else []
            other = "left" if hand == "right" else "right"
            # 조건 이름이 있으면 이름만(어느 쪽이 어느 손잡이인지는 글에 없으면 적지 않는다). 첫째가 주인공
            names = [first[0], sides[1].split()[0]] if first else [f"{hand.capitalize()}-handed", f"{other.capitalize()}-handed"]
            samples = [Sample(names[0], metal, hand), Sample(names[1], metal, other)]
        elif kind == "compare_variants":
            samples = [Sample(v["label"], v.get("material") or metal, v.get("handedness") or hand, v.get("size"), material=v.get("material")) for v in shot.get("variants") or []]
        elif kind == "vary":
            samples = [Sample(_length(v), metal, hand, values={shot["vary_name"]: v}) for v in shot.get("vary_values") or []]
        elif kind == "size_series":
            samples = [Sample(f"{v:g} nm", metal, hand, v) for v in shot.get("sizes") or []]
        else:
            m = re.search(r"((?:\d+(?:\.\d+)?\s*,\s*(?:and\s+)?|\d+(?:\.\d+)?\s+and\s+)+\d+(?:\.\d+)?)\s*nm", shot.get("subtitle") or "")
            if m:
                samples = [Sample(f"{float(v):g} nm", metal, hand, float(v)) for v in re.findall(r"\d+(?:\.\d+)?", m.group(1))]
        if len(samples) >= 2:
            out.append((shot.get("title") or "", shot.get("subtitle") or "", samples[:5]))
    return out[:4]


def plan(result: dict, title: str) -> Plan:
    board = result.get("storyboard") or {}
    subject = board.get("subject") or {"model": "helicoid", "material": "Au", "handedness": "right", "params": []}
    metal = subject.get("material") or "Au"
    if subject["model"] == "composed" or (not board and result.get("structure")):
        structure = subject.get("composed") or result["structure"]
        shots = [s for s in board.get("shots") or [] if s.get("kind") != "size_series"]
        return Plan(board.get("title") or title or structure["name"], board.get("reference") or "", nodes_from_parts(result.get("steps") or []),
                    callouts_from_values(structure["values"]), comparisons_of(shots, metal, structure["handedness"]), structure)
    structure = {"model": subject["model"], "material": metal, "handedness": subject.get("handedness") or "right",
                 **{p["name"]: p["value"] for p in subject.get("params") or []}}
    return Plan(board.get("title") or title, board.get("reference") or "", nodes_of(result.get("steps") or [], metal),
                callouts_of(result.get("values") or []), comparisons_of(board.get("shots") or [], metal, structure["handedness"]), structure)
