"""제출처 잠금(12/11 사용자 결정): 제출처를 고르면 AI 가 그림 · 영상 · 사양을 만들거나 고치지 못한다.

AI 가 만든 픽셀에는 SynthID 워터마크가 들어가고, AI 연출 영상에는 보이는 AI 표시를 붙일 수 있다.
제출처가 있는 프로젝트(AI 를 쓰면 안 되는 곳)에서는 그런 결과가 절대 생기지 않도록 서버가 먼저 막는다.
"""

from app.errors import api_error
from app.projects.scene import Scene


def venue(project) -> str | None:
    return Scene.model_validate(project.scene).publication.venue


def require_unlocked(project) -> None:
    """제출처가 있으면 409 ai_locked_by_venue."""
    if venue(project):
        raise api_error(409, "ai_locked_by_venue")
