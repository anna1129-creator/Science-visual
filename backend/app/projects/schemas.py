from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.projects.scene import Scene

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class ProjectIn(BaseModel):
    """새 프로젝트."""

    name: Name
    description: Description = ""
    mode: Literal["animation", "molecular", "dataviz", "simulation"] | None = None  # 만들 때 고르는 제작 모드


class ProjectPatch(BaseModel):
    """이름 · 설명 바꾸기."""

    name: Name | None = None
    description: Description | None = None


class DuplicateIn(BaseModel):
    """복제할 때 새 이름."""

    name: Name


class ProjectSummary(BaseModel):
    """목록용 프로젝트."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    scene_revision: int
    created_at: datetime
    updated_at: datetime
    dataset_count: int = 0
    object_count: int = 0
    mode: str | None = None


class ProjectOut(ProjectSummary):
    """장면까지 담은 프로젝트."""

    scene: dict


class SceneIn(BaseModel):
    """장면 저장. base_revision 이 다르면 거부."""

    scene: Scene
    base_revision: int = Field(ge=0)


class SceneSaved(BaseModel):
    """저장 결과."""

    scene_revision: int
    updated_at: datetime


class VersionIn(BaseModel):
    """버전 저장."""

    label: Label = ""


class VersionSummary(BaseModel):
    """버전 목록 줄."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    number: int
    label: str
    kind: str
    scene_revision: int
    created_at: datetime
    object_count: int = 0


class VersionOut(VersionSummary):
    """장면까지 담은 버전."""

    scene: dict
