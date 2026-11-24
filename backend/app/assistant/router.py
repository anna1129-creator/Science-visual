from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.assistant.rules import Context, plan
from app.assistant.schemas import AssistantIn, Plan
from app.datasets.models import Dataset
from app.deps import get_session
from app.errors import api_error
from app.projects.models import Project

router = APIRouter(tags=["assistant"])


@router.post("/projects/{project_id}/assistant", response_model=Plan)
async def assistant(project_id: int, body: AssistantIn, session: AsyncSession = Depends(get_session)):
    """명령 한 줄 → 실행 계획(규칙 기반, 바깥 전송 없음). 계획은 검사한 모양으로만 돌려준다."""
    if await session.get(Project, project_id) is None:
        raise api_error(404, "project_not_found")
    datasets = [
        d
        for d in await session.scalars(select(Dataset).where(Dataset.project_id == project_id).order_by(Dataset.id))
        if d.status == "ready" and d.meta
    ]
    selected = next((o for o in body.scene.objects if o.id == body.selected_object_id), None)
    result = plan(body.text, Context(datasets=datasets, scene=body.scene, selected=selected))
    return Plan.model_validate({"planner": "rules", "text": body.text, "actions": result.actions, "notes": result.notes})
