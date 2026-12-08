from typing import Annotated, Literal

from pydantic import Field, model_validator

from app.analysis.params import AnalysisParams
from app.charts.schema import ChartSpec
from app.chiral.schemas import MAX_SOURCES, ChiralStructure, ParticleHelix, Source
from app.projects.graph import Graph
from app.publication.schemas import Publication
from app.types import Finite, Size3, Strict, Vec3

MAX_OBJECTS = 2000
ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
HEX_COLOR = r"^#[0-9a-fA-F]{6}$"
COLOR_MAPS = ("viridis", "plasma", "inferno", "cividis", "coolwarm", "grayscale")
PARTS = {"geometry": ("shape",), "dataset": ("data",), "light": ("light",), "analysis": ("analysis", "data")}
ALL_PARTS = ("shape", "data", "light", "analysis")

Color = Annotated[str, Field(pattern=HEX_COLOR)]


class Transform(Strict):
    """표시 위치 · 회전(도) · 크기. 데이터 좌표는 바꾸지 않는다."""

    position: Vec3 = [0.0, 0.0, 0.0]
    rotation: Vec3 = [0.0, 0.0, 0.0]
    scale: Vec3 = [1.0, 1.0, 1.0]

    @model_validator(mode="after")
    def _scale_not_zero(self):
        """크기 0 은 물체를 없애므로 거부."""
        if any(abs(s) < 1e-9 for s in self.scale):
            raise ValueError("scale must not be zero")
        return self


class Material(Strict):
    """겉모습. measured_metal 이 있으면 렌더는 그 금속의 측정 굴절률(n, k)로 그린다(화면 색은 base_color)."""

    base_color: Color = "#9aa4b2"
    roughness: float = Field(0.6, ge=0, le=1)
    metalness: float = Field(0.0, ge=0, le=1)
    measured_metal: Literal["Au", "Ag", "Pd", "Pt"] | None = None


class Helix(Strict):
    """나선. 축은 물체의 +Y, 높이 가운데가 원점.

    오른손 나선: 오른손 엄지를 +Y 로 두면 나머지 손가락이 감기는 방향으로 돌며 올라간다.
    점 = (r cos t, p t / 2π, -r sin t), 왼손은 z 부호가 반대.
    """

    handedness: Literal["right", "left"] = "right"
    turns: float = Field(3.0, gt=0, le=50)
    radius: float = Field(0.5, gt=0, le=1000)
    pitch: float = Field(0.4, gt=0, le=1000)
    tube_radius: float = Field(0.05, gt=0, le=1000)


class Tube(Strict):
    """화면에 직접 그린 선 → 관. points 는 물체 좌표(장면 단위), smooth 면 점 사이를 부드러운 곡선으로 잇는다."""

    points: list[Vec3] = Field(min_length=2, max_length=1000)
    radius: float = Field(0.05, gt=0, le=1e6)
    smooth: bool = True
    closed: bool = False


class Shape(Strict):
    """참고용 기본 도형. 나선은 size 대신 helix 설정, 카이랄 구조는 chiral 설정(nm)으로 크기를 정한다.

    sources: 카이랄 구조 값마다 출처(칸 이름 → Source). 출처가 말하는 값과 지금 값이 다르면 화면이 알린다.
    """

    kind: Literal["box", "sphere", "plane", "helix", "chiral", "tube"]
    size: Size3 = [1.0, 1.0, 1.0]
    helix: Helix | None = None
    chiral: ChiralStructure | None = None
    tube: Tube | None = None
    sources: dict[str, Source] = Field(default_factory=dict, max_length=MAX_SOURCES)

    @model_validator(mode="after")
    def _helix_settings(self):
        """나선 · 카이랄 구조이면 설정이 없을 때 기본값을 넣고, 출처는 있는 칸 이름에만."""
        if self.kind == "helix" and self.helix is None:
            self.helix = Helix()
        if self.kind == "chiral" and self.chiral is None:
            self.chiral = ParticleHelix()
        if self.kind == "tube" and self.tube is None:
            raise ValueError("tube shape needs points")
        if self.sources:
            if self.chiral is None:
                raise ValueError("sources need chiral settings")
            names = set(type(self.chiral).model_fields) - {"model"}
            unknown = sorted(set(self.sources) - names)
            if unknown:
                raise ValueError(f"sources for unknown fields: {', '.join(unknown)}")
        return self


class ColorRange(Strict):
    """색 범위. auto 는 원본 데이터 전체의 최소 · 최대."""

    mode: Literal["auto", "custom"] = "auto"
    min: Finite | None = None
    max: Finite | None = None

    @model_validator(mode="after")
    def _custom_needs_bounds(self):
        """custom 이면 min < max."""
        if self.mode == "custom" and (self.min is None or self.max is None or self.min >= self.max):
            raise ValueError("custom range needs min < max")
        return self


class DataBinding(Strict):
    """장면 물체가 가리키는 데이터와 화면 설정(색 · 시각). 계산 설정은 Analysis 에 따로."""

    dataset_id: int = Field(ge=1)
    variable: str | None = Field(None, max_length=300)
    component: int | Literal["magnitude"] | None = Field(None)
    color_map: Literal[COLOR_MAPS] = "viridis"
    range: ColorRange = ColorRange()
    point_size: float = Field(2.0, ge=0.5, le=50)
    series_id: int | None = Field(None, ge=1)
    time_index: int = Field(0, ge=0, le=1_000_000)
    line_width: float = Field(2.0, ge=0.5, le=20)
    glyph_scale: float = Field(1.0, gt=0, le=1000)

    @model_validator(mode="after")
    def _component_range(self):
        """성분 번호는 0~8."""
        if isinstance(self.component, int) and not 0 <= self.component <= 8:
            raise ValueError("component must be 0..8")
        return self


class Light(Strict):
    """조명."""

    kind: Literal["ambient", "directional"]
    intensity: float = Field(1.0, ge=0, le=20)
    color: Color = "#ffffff"


class Analysis(Strict):
    """서버가 계산하는 결과(계산 설정). 바뀌면 다시 계산한다."""

    dataset_id: int = Field(ge=1)
    params: AnalysisParams


class SceneObject(Strict):
    """장면 물체 하나."""

    id: str = Field(pattern=ID_PATTERN)
    name: str = Field(min_length=1, max_length=120)
    type: Literal["group", "geometry", "dataset", "light", "analysis"]
    parent_id: str | None = Field(None, pattern=ID_PATTERN)
    visible: bool = True
    locked: bool = False
    transform: Transform = Transform()
    opacity: float = Field(1.0, ge=0, le=1)
    wireframe: bool = False
    material: Material = Material()
    shape: Shape | None = None
    data: DataBinding | None = None
    light: Light | None = None
    analysis: Analysis | None = None
    source_node: str | None = Field(None, pattern=ID_PATTERN)

    @model_validator(mode="after")
    def _parts_match_type(self):
        """종류에 맞는 칸만 있어야 한다."""
        expected = PARTS.get(self.type, ())
        for part in ALL_PARTS:
            present = getattr(self, part) is not None
            if present and part not in expected:
                raise ValueError(f"{self.type} object must not have {part}")
            if not present and part in expected:
                raise ValueError(f"{self.type} object needs {part}")
        if self.analysis is not None and self.data.dataset_id != self.analysis.dataset_id:
            raise ValueError("analysis and data must use the same dataset")
        if self.type == "analysis" and self.data.series_id is not None:
            raise ValueError("analysis objects cannot use a time series")
        return self


class Section(Strict):
    """단면 보기(화면에서 자르기만, 계산 없음)."""

    enabled: bool = False
    axis: Literal["x", "y", "z"] = "x"
    position: Finite = 0.0
    flip: bool = False


class View(Strict):
    """화면 설정. look 은 렌더 창이 처음 고를 연출 틀(영상 방향에서 정함, 렌더 때 바꿀 수 있음)."""

    grid: bool = True
    axes: bool = True
    up_axis: Literal["y", "z"] = "y"
    background: Color = "#0d1117"
    look: Literal["scientific", "studio", "bright", "cinematic", "doc_ink", "doc_slate", "doc_ivory", "doc_paper"] | None = None


class Camera(Strict):
    """카메라."""

    position: Vec3
    target: Vec3
    fov: float = Field(50, ge=10, le=120)


MAX_KEYS = 1000
MAX_DURATION = 3600.0
Seconds = Annotated[float, Field(ge=0, le=MAX_DURATION, allow_inf_nan=False)]


def _unique_times(keys: list, what: str) -> None:
    """한 트랙 안에서 같은 시각의 키는 하나."""
    times = [k.time for k in keys]
    if len(times) != len(set(times)):
        raise ValueError(f"duplicate key times in {what}")


class CameraKey(Strict):
    """카메라 키프레임(보기 설정, 데이터 아님)."""

    time: Seconds
    position: Vec3
    target: Vec3
    fov: float = Field(50, ge=10, le=120)


class ObjectKey(Strict):
    """물체 표시 키프레임: 위치 · 회전 · 크기 · 불투명도 · 보임."""

    time: Seconds
    position: Vec3
    rotation: Vec3
    scale: Vec3
    opacity: float = Field(1.0, ge=0, le=1)
    visible: bool = True

    @model_validator(mode="after")
    def _scale_not_zero(self):
        """크기 0 거부."""
        if any(abs(s) < 1e-9 for s in self.scale):
            raise ValueError("scale must not be zero")
        return self


class RangeKey(Strict):
    """색 범위 키프레임(화면 범위만 바뀌고 데이터 값은 그대로)."""

    time: Seconds
    min: Finite
    max: Finite

    @model_validator(mode="after")
    def _ordered(self):
        """min < max."""
        if self.min >= self.max:
            raise ValueError("range key needs min < max")
        return self


class GrowKey(Strict):
    """자라나기 키프레임: 물체 원점 중심 구(반지름, 물체 좌표) 안쪽만 보인다.

    주형 안에서 씨앗부터 금속이 차오르는 성장처럼, 최종 모양은 그대로 두고 보이는 부분만 늘린다(모양 계산은 바꾸지 않음).
    """

    time: Seconds
    radius: float = Field(ge=0, le=1e7, allow_inf_nan=False)


class Spin(Strict):
    """일정한 속도로 돌기(키와 따로). 회전 = 키로 정한 회전 + 초당 각도 × (지난 시간, start ~ end 사이). 축은 물체 자신의 회전 칸 X · Y · Z."""

    axis: Literal[0, 1, 2] = 1
    deg_per_s: float = Field(30.0, ge=-1440, le=1440, allow_inf_nan=False)  # + = 축 끝에서 볼 때 반시계
    start: Seconds = 0.0
    end: Seconds | None = None  # 없으면 영상 끝까지

    @model_validator(mode="after")
    def _order(self):
        if self.end is not None and self.end <= self.start:
            raise ValueError("spin end must be after start")
        return self


class ObjectTrack(Strict):
    """물체 하나의 키프레임들."""

    object_id: str = Field(pattern=ID_PATTERN)
    transform: list[ObjectKey] = Field(default_factory=list, max_length=MAX_KEYS)
    color_range: list[RangeKey] = Field(default_factory=list, max_length=MAX_KEYS)
    grow: list[GrowKey] = Field(default_factory=list, max_length=MAX_KEYS)
    spin: Spin | None = None

    @model_validator(mode="after")
    def _times(self):
        """트랙마다 시각 중복 금지."""
        _unique_times(self.transform, "transform")
        _unique_times(self.color_range, "color_range")
        _unique_times(self.grow, "grow")
        return self


class DataTime(Strict):
    """시뮬레이션 시간 맞추기: 애니메이션 1초에 데이터 몇 단계. 단계 사이는 보간하지 않고 앞 단계를 유지한다."""

    enabled: bool = False
    steps_per_second: float = Field(1.0, gt=0, le=1000)
    start_step: int = Field(0, ge=0)
    loop: bool = False


class Particles(Strict):
    """유선 위 입자: 적분 시간(IntegrationTime)을 따라 움직인다."""

    object_id: str = Field(pattern=ID_PATTERN)
    per_line: int = Field(5, ge=1, le=50)
    time_scale: float = Field(1.0, gt=0, le=1e6)
    size: float = Field(1.0, gt=0, le=100)


class Caption(Strict):
    """자막 · 제목(보기 설정): start ~ end 초 동안 그림 위에 글. 렌더 뒤에 얹고, 장면 구조는 바꾸지 않는다."""

    start: Seconds
    end: Seconds
    title: str = Field(min_length=1, max_length=160)
    subtitle: str = Field("", max_length=240)
    place: Literal["lower_left", "lower_center", "upper_left"] = "lower_left"
    visible: bool = True  # 끄면 화면 · 렌더에서 빠짐(글은 그대로 남음)

    @model_validator(mode="after")
    def _ordered(self):
        """끝이 시작보다 뒤."""
        if self.end <= self.start:
            raise ValueError("caption end must be after start")
        return self


MAX_CAPTIONS = 200


class Effects(Strict):
    """영상 효과(보기용, 렌더 뒤 · 연출에만 쓰고 모양 값은 바꾸지 않는다).

    scale_bar: 초점 거리에서 잰 축척 막대(오른쪽 아래). fade_cuts: cuts 시각마다 검게 바뀌었다 돌아옴(장면 전환).
    dust: 떠다니는 빛 알갱이(시네마틱). light_sweep: 주광이 영상 동안 sweep_degrees 만큼 천천히 돎.
    """

    scale_bar: bool = False
    fade_cuts: bool = False
    fade_seconds: float = Field(0.5, gt=0, le=3)
    dust: bool = False
    dust_count: int = Field(120, ge=0, le=600)
    light_sweep: bool = False
    sweep_degrees: float = Field(40.0, ge=0, le=180)
    floor: bool = True  # 시네마틱 연출의 광택 바닥(끄면 물체만 떠 있음)


CameraMove = Literal["manual", "static", "scale_zoom_in", "pull_back_reveal", "orbit_left", "orbit_right", "crane_over", "push_hold_pull",
                     "tracking_turn", "arc_tilt"]


class ShotPlan(Strict):
    """영상 장면 하나(장면 목록). 적용하면 화면이 카메라 키 · 자막 · 장면 전환을 만든다 — 모양 값은 바꾸지 않는다."""

    id: str = Field(pattern=ID_PATTERN)
    title: str = Field("", max_length=120)
    subtitle: str = Field("", max_length=240)
    duration: float = Field(5.0, gt=0.2, le=120)
    move: CameraMove = "orbit_left"
    target: str | None = Field(None, pattern=ID_PATTERN)  # 카메라가 볼 물체(없으면 장면 전체)
    caption: bool = True
    zoom: float = Field(1.0, ge=0.25, le=4.0, allow_inf_nan=False)  # 카메라 거리 ÷ zoom(2 = 두 배 가까이)
    # move = manual: 사용자가 화면을 움직여 저장한 시작 · 끝 화면(그 사이를 부드럽게 잇는다)
    start_view: Camera | None = None
    end_view: Camera | None = None


class Animation(Strict):
    """타임라인. 보간은 보기 설정(카메라 · 물체 · 색 범위)에만 쓰고 데이터 시각에는 쓰지 않는다."""

    duration: float = Field(10.0, gt=0, le=MAX_DURATION)
    fps: int = Field(30, ge=1, le=120)
    interpolation: Literal["linear", "smooth", "spline"] = "smooth"
    camera: list[CameraKey] = Field(default_factory=list, max_length=MAX_KEYS)
    tracks: list[ObjectTrack] = Field(default_factory=list, max_length=MAX_OBJECTS)
    data_time: DataTime = DataTime()
    particles: list[Particles] = Field(default_factory=list, max_length=50)
    captions: list[Caption] = Field(default_factory=list, max_length=MAX_CAPTIONS)
    captions_on: bool = True  # 자막 전체 켜기 · 끄기
    effects: Effects = Effects()
    cuts: list[Seconds] = Field(default_factory=list, max_length=200)
    shots: list[ShotPlan] = Field(default_factory=list, max_length=50)  # 장면 목록(영상 편집)

    @model_validator(mode="after")
    def _within(self):
        """키는 0 ~ 길이 안, 시각 중복 금지, 물체마다 트랙 하나."""
        _unique_times(self.camera, "camera")
        keys = [*self.camera, *(k for t in self.tracks for k in (*t.transform, *t.color_range, *t.grow))]
        if any(k.time > self.duration for k in keys):
            raise ValueError("key time beyond duration")
        if any(c.start >= self.duration for c in self.captions):
            raise ValueError("caption starts after the end")
        ids = [t.object_id for t in self.tracks]
        if len(ids) != len(set(ids)):
            raise ValueError("one track per object")
        particle_ids = [p.object_id for p in self.particles]
        if len(particle_ids) != len(set(particle_ids)):
            raise ValueError("one particle setting per object")
        return self


Mode = Literal["animation", "molecular", "dataviz", "simulation"]
MODES = ("animation", "molecular", "dataviz", "simulation")


class Scene(Strict):
    """프로젝트 장면 전체. mode: 제작 모드(3D 애니메이션 · 데이터 시각화 · 과학 시뮬레이션) — 프로젝트 하나에 하나."""

    version: Literal[1] = 1
    mode: Mode | None = None
    objects: list[SceneObject] = Field(default_factory=list, max_length=MAX_OBJECTS)
    view: View = View()
    section: Section = Section()
    camera: Camera | None = None
    graph: Graph = Graph()
    animation: Animation = Animation()
    publication: Publication = Publication()
    charts: list[ChartSpec] = Field(default_factory=list, max_length=50)  # 데이터 시각화 스튜디오의 그래프(보기 설정)

    @model_validator(mode="after")
    def _check_tree(self):
        """아이디 중복 · 없는 부모 · 순환 막기."""
        by_id: dict[str, SceneObject] = {}
        for obj in self.objects:
            if obj.id in by_id:
                raise ValueError(f"duplicate object id {obj.id}")
            by_id[obj.id] = obj
        for obj in self.objects:
            if obj.parent_id is None:
                continue
            parent = by_id.get(obj.parent_id)
            if parent is None:
                raise ValueError(f"parent {obj.parent_id} not found")
            if parent.type != "group":
                raise ValueError(f"parent {obj.parent_id} is not a group")
        for obj in self.objects:
            seen = {obj.id}
            current = obj
            while current.parent_id is not None:
                if current.parent_id in seen:
                    raise ValueError(f"cycle at {obj.id}")
                seen.add(current.parent_id)
                current = by_id[current.parent_id]
        for track in self.animation.tracks:
            if track.object_id not in by_id:
                raise ValueError(f"animation track for missing object {track.object_id}")
            if track.color_range and by_id[track.object_id].data is None:
                raise ValueError(f"color range keys need a data object ({track.object_id})")
        for particles in self.animation.particles:
            target = by_id.get(particles.object_id)
            if target is None or target.analysis is None or target.analysis.params.kind != "streamlines":
                raise ValueError(f"particles need a streamlines object ({particles.object_id})")
        return self

    def dataset_ids(self) -> set[int]:
        """장면이 쓰는 데이터 번호."""
        return {o.data.dataset_id for o in self.objects if o.data is not None}

    def series_bindings(self) -> list[DataBinding]:
        """시계열을 쓰는 물체의 데이터 설정."""
        return [o.data for o in self.objects if o.data is not None and o.data.series_id is not None]


def empty_scene(mode: str | None = None) -> dict:
    """빈 장면(JSON)."""
    return Scene(mode=mode).model_dump()


def infer_mode(scene: dict | None, has_simulation: bool = False) -> str | None:
    """모드가 적히지 않은 예전 프로젝트: 내용으로 짐작(계산 기록 → 시뮬레이션, 카이럴 · 자막 · 카메라 키 → 3D 애니메이션, 데이터 → 데이터 시각화)."""
    scene = scene or {}
    if scene.get("mode") in MODES:
        return scene["mode"]
    if has_simulation:
        return "simulation"
    objects = scene.get("objects") or []
    anim = scene.get("animation") or {}
    if any((o.get("shape") or {}).get("kind") in ("chiral", "helix") for o in objects) or anim.get("captions") or anim.get("camera"):
        return "animation"
    if any(o.get("type") in ("dataset", "analysis") for o in objects):
        return "dataviz"
    return None


def remap_datasets(scene: dict, mapping: dict[int, int], series: dict[int, int] | None = None) -> dict:
    """복제 · 가져오기 때 데이터 · 시계열 번호 바꾸기."""
    parsed = Scene.model_validate(scene)
    series = series or {}
    for obj in parsed.objects:
        if obj.data is None:
            continue
        if obj.data.dataset_id not in mapping:
            raise ValueError(f"dataset {obj.data.dataset_id} not in mapping")
        obj.data.dataset_id = mapping[obj.data.dataset_id]
        if obj.analysis is not None:
            obj.analysis.dataset_id = obj.data.dataset_id
        if obj.data.series_id is not None:
            if obj.data.series_id not in series:
                raise ValueError(f"series {obj.data.series_id} not in mapping")
            obj.data.series_id = series[obj.data.series_id]
    return parsed.model_dump()
