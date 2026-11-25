from fastapi import APIRouter

from app.publication import rules
from app.publication.policies import APP_RULES, FEATURES, LEVELS, POLICY_VERSION, UNDECIDED, VENUES, VERIFICATION
from app.publication.schemas import Publication
from app.types import Strict

router = APIRouter(prefix="/publication", tags=["publication"])


@router.get("/venues")
async def venues():
    """제출처 목록과 규정(원문 인용 · 주소 · 확인 수준). 미정 · 직접 설정 포함."""
    return {
        "policy_version": POLICY_VERSION,
        "features": list(FEATURES),
        "levels": list(LEVELS),
        "verification": list(VERIFICATION),
        "app_rules": list(APP_RULES),
        "undecided": UNDECIDED,
        "venues": [{"id": key, **entry} for key, entry in VENUES.items()],
    }


class CheckIn(Strict):
    publication: Publication = Publication()
    used: list[str] = []


@router.post("/check")
async def check(body: CheckIn):
    """지금 제출처 설정에서 기능마다 상태(open · confirmed · locked)와 확인에 필요한 것, 쓴 기능의 공개 문구 초안."""
    publication = body.publication.model_dump()
    out = rules.summary(publication)
    out["disclosures"] = rules.disclosures(publication, [f for f in body.used if f in FEATURES])
    return out
