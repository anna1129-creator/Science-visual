import json
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, model_validator

from app.types import Strict, _finite

ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
HANDLE_PATTERN = r"^[A-Za-z0-9_-]{1,40}$"
NODE_TYPES = (
    "dataset",
    "parameter",
    "threshold",
    "calculator",
    "resample",
    "cell_to_point",
    "surface",
    "volume",
    "streamlines",
    "glyphs",
    "contour",
    "slice",
    "scene_output",
    "group",
)
MAX_PARAMS_JSON = 10_000

Vec2 = Annotated[list[float], Field(min_length=2, max_length=2), AfterValidator(_finite)]


def _small(params: dict) -> dict:
    """노드 설정은 작게(계산 전에 다시 검사한다)."""
    if len(json.dumps(params)) > MAX_PARAMS_JSON:
        raise ValueError("node params too large")
    return params


class GraphNode(Strict):
    """노드 하나. params 는 계산할 때 계산 설정으로 다시 엄격히 검사한다."""

    id: str = Field(pattern=ID_PATTERN)
    type: Literal[NODE_TYPES]
    name: str = Field(min_length=1, max_length=120)
    position: Vec2
    parent_id: str | None = Field(None, pattern=ID_PATTERN)
    params: Annotated[dict, AfterValidator(_small)] = Field(default_factory=dict)


class GraphEdge(Strict):
    """연결 하나(출력 → 입력)."""

    id: str = Field(pattern=ID_PATTERN)
    source: str = Field(pattern=ID_PATTERN)
    source_handle: str = Field(pattern=HANDLE_PATTERN)
    target: str = Field(pattern=ID_PATTERN)
    target_handle: str = Field(pattern=HANDLE_PATTERN)


class Graph(Strict):
    """노드 그래프(처리 파이프라인). 순환은 허용하지 않는다."""

    nodes: list[GraphNode] = Field(default_factory=list, max_length=300)
    edges: list[GraphEdge] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def _check(self):
        """아이디 · 연결 대상 · 입력 하나 · 그룹 · 순환 검사."""
        nodes = {n.id: n for n in self.nodes}
        if len(nodes) != len(self.nodes):
            raise ValueError("duplicate node id")
        if len({e.id for e in self.edges}) != len(self.edges):
            raise ValueError("duplicate edge id")
        for node in self.nodes:
            if node.parent_id is not None and (node.parent_id not in nodes or nodes[node.parent_id].type != "group"):
                raise ValueError(f"group {node.parent_id} not found")
        inputs = set()
        outgoing: dict[str, list[str]] = {n: [] for n in nodes}
        for edge in self.edges:
            if edge.source not in nodes or edge.target not in nodes:
                raise ValueError(f"edge {edge.id} points to a missing node")
            if edge.source == edge.target:
                raise ValueError(f"edge {edge.id} connects a node to itself")
            slot = (edge.target, edge.target_handle)
            if slot in inputs and nodes[edge.target].type != "scene_output":
                raise ValueError(f"input {edge.target_handle} of {edge.target} has two connections")
            inputs.add(slot)
            outgoing[edge.source].append(edge.target)
        state: dict[str, int] = {}

        def visit(node_id: str) -> None:
            state[node_id] = 1
            for nxt in outgoing[node_id]:
                if state.get(nxt) == 1:
                    raise ValueError("graph has a cycle")
                if nxt not in state:
                    visit(nxt)
            state[node_id] = 2

        for node_id in nodes:
            if node_id not in state:
                visit(node_id)
        return self
