"""기능 상태: 기본은 열림, 제출처가 금지한 기능만 잠금. 쓰기 전에는 늘 확인(허용 기록)을 받는다.

상태
- open: 쓸 수 있지만 아직 확인을 받지 않음 → 쓰려는 순간 확인 창(규정 수준에 맞는 질문)
- confirmed: 이 제출처 · 이 규정 판에서 확인을 받음(기록 있음)
- locked: 제출처가 금지함 → 편집자 서면 허락(예외)을 체크하고 근거를 적어야 풀림

확인에 필요한 것(규정 수준별)
- allowed · disclosure: 읽고 확인(공개 문구 안내)
- permission · unknown: '투고 규정 · 편집자에게 확인했다' 체크 필수
- prohibited: '편집자 서면 허락을 받았다' 체크 + 근거 메모 필수
허용 기록은 (기능, 제출처, 규정 수준, 규정 판)이 지금과 모두 같을 때만 효력이 있다(제출처 · 자료가 바뀌면 다시 묻는다).
"""

from app.publication.policies import FEATURES, venue_entry

NEEDS_CHECK = {"permission", "unknown"}


def requirement(level: str) -> str:
    """확인 창이 요구하는 것: read · checked_rules · written_permission."""
    if level == "prohibited":
        return "written_permission"
    if level in NEEDS_CHECK:
        return "checked_rules"
    return "read"


def approval_problem(approval: dict, level: str) -> str | None:
    """허용 기록이 규정 수준의 요구를 채우는지. 문제가 있으면 코드."""
    need = requirement(level)
    if need == "written_permission":
        if not approval.get("written_permission"):
            return "publication_needs_written_permission"
        if not (approval.get("note") or "").strip():
            return "publication_needs_note"
    if need == "checked_rules" and not approval.get("checked_rules"):
        return "publication_needs_rule_check"
    return None


def feature_state(publication: dict, feature: str) -> dict:
    """기능 하나의 지금 상태."""
    if feature not in FEATURES:
        raise ValueError(f"unknown feature {feature}")
    key, entry, version = venue_entry(publication)
    level = entry["levels"][feature]
    valid = None
    for approval in publication.get("approvals") or []:
        if (approval.get("feature") == feature and approval.get("venue") == key and approval.get("level") == level
                and approval.get("policy") == version and approval_problem(approval, level) is None):
            valid = approval
    state = "confirmed" if valid else ("locked" if level == "prohibited" else "open")
    return {"feature": feature, "level": level, "state": state, "requires": requirement(level), "approval": valid,
            "venue": key, "policy": version}


def summary(publication: dict) -> dict:
    """제출처 · 기능 상태 전체."""
    key, entry, version = venue_entry(publication)
    return {
        "venue": key,
        "policy": version,
        "entry": entry,
        "features": [feature_state(publication, f) for f in FEATURES],
    }


class NotConfirmed(Exception):
    """확인을 받지 않은 AI 기능을 쓰려 함."""

    def __init__(self, state: dict):
        super().__init__(state["feature"])
        self.state = state


def require(publication: dict, feature: str) -> dict:
    """쓰기 전 검사: 확인 기록이 없으면 NotConfirmed."""
    state = feature_state(publication, feature)
    if state["state"] != "confirmed":
        raise NotConfirmed(state)
    return state


DISCLOSURE_TEMPLATES = {
    "ai_processing": "Rendered images were denoised with Intel Open Image Denoise (a machine-learning denoiser) in Blender Cycles; "
                     "no features were added or removed.",
    "ai_illustration": "Explanatory illustration(s) [figure numbers] were created with the help of [AI tool, version]; "
                       "they do not represent experimental data.",
    "ai_video": "Background/transition footage in the video was generated with [AI tool, version]; "
                "all scientific structures were rendered from data in Blender.",
    "ai_cover": "Cover artwork was created with the help of [AI tool, version].",
    "ai_graphical_abstract": "The graphical abstract was created with the help of [AI tool, version].",
    "ai_text_assist": "[AI tool, version] was used to locate values in the cited papers; every value was checked against the original text.",
}


def disclosures(publication: dict, used: list[str]) -> list[dict]:
    """쓴 AI 기능마다 공개 문구 초안(영어, 논문에 넣을 글)과 넣을 곳."""
    _, entry, _ = venue_entry(publication)
    unique = list(dict.fromkeys(f for f in used if f in DISCLOSURE_TEMPLATES))
    return [{"feature": f, "text": DISCLOSURE_TEMPLATES[f], "where": entry.get("disclosure")} for f in unique]
