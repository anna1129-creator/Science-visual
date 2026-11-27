"""줄거리 API: 예시 · 미리 보기(장면만 계산) · 새 프로젝트로 만들기(기존 프로젝트는 건드리지 않음)."""

import asyncio

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.deps import get_session, get_settings
from app.errors import api_error
from app.projects.models import Project
from app.projects.scene import Scene
from app.storyboard import build as sb_build
from app.storyboard.examples import EXAMPLES
from app.storyboard.schema import Storyboard

router = APIRouter(tags=["storyboard"])
STYLE_MODE = {"structure": "molecular", "scientific": "dataviz", "cinematic": "animation"}


class StoryboardIn(BaseModel):
    storyboard: Storyboard
    name: str | None = Field(None, max_length=120)
    project_id: int | None = None  # 논문 읽기용으로 만든 빈 프로젝트에 넣을 때(물체가 있는 프로젝트는 거부)


async def _scene(storyboard: Storyboard) -> tuple[dict, list[dict]]:
    try:
        scene, warnings = await asyncio.to_thread(sb_build.build, storyboard)
    except sb_build.StoryboardError as exc:
        raise api_error(422, exc.code, **exc.params) from exc
    return Scene.model_validate(scene).model_dump(), warnings


@router.get("/storyboard/examples")
async def examples():
    """API 키 없이 시험할 수 있는 예시 줄거리."""
    return [{"id": key, "storyboard": Storyboard.model_validate(value).model_dump()} for key, value in EXAMPLES.items()]


@router.post("/storyboard/preview")
async def preview(body: StoryboardIn):
    """줄거리 → 장면(저장하지 않음). 길이 · 물체 수 · 알림을 보여 주는 데 쓴다."""
    scene, warnings = await _scene(body.storyboard)
    return {"duration": scene["animation"]["duration"], "objects": len(scene["objects"]), "warnings": warnings}


@router.post("/storyboard/project", status_code=201)
async def make_project(body: StoryboardIn, session: AsyncSession = Depends(get_session), settings: Settings = Depends(get_settings)):
    """줄거리로 장면을 만들어 새 프로젝트에(또는 비어 있는 프로젝트에) 저장. 물체가 있는 프로젝트는 덮어쓰지 않는다."""
    scene, warnings = await _scene(body.storyboard)
    # 영상 방향 → 편집 스튜디오(사용자 결정 2026-11-27): ① 분자 · 나노구조 3D → 분자 시각화, ② 과학 시각화 → 데이터 시각화, ③ 시네마틱 → 3D 애니메이션
    scene["mode"] = STYLE_MODE[body.storyboard.style]
    sb = body.storyboard
    description = "\n".join([sb.reference, sb.note]).strip()[:2000]
    if body.project_id is not None:
        project = await session.get(Project, body.project_id)
        if project is None:
            raise api_error(404, "project_not_found")
        if (project.scene or {}).get("objects"):
            raise api_error(409, "storyboard_project_not_empty")
        scene["publication"] = (project.scene or {}).get("publication") or scene["publication"]
        project.scene = scene
        project.scene_revision += 1
        project.description = project.description or description
    else:
        project = Project(name=(body.name or sb.title)[:120], description=description, scene=scene, scene_revision=0)
        session.add(project)
    await session.commit()
    # 줄거리도 저장해 둔다(시네마틱 AI 영상 등 나중에 줄거리로 하는 일에 씀)
    saved = settings.storage_dir / "storyboards" / f"{project.id}.json"
    saved.parent.mkdir(parents=True, exist_ok=True)
    saved.write_text(sb.model_dump_json(), encoding="utf-8")
    return {"project_id": project.id, "duration": scene["animation"]["duration"], "warnings": warnings}
