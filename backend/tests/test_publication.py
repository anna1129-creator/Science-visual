"""제출처 AI 규정: 기본 열림, 금지만 잠금, 쓰기 전 확인(규정 수준별 질문), 제출처 · 규정 판이 바뀌면 다시 묻기, 렌더 잡음 제거 검사."""

import dataclasses

import pytest
from pydantic import ValidationError

from app.config import find_blender
from app.projects.scene import Scene
from app.publication import rules
from app.publication.policies import FEATURES, LEVELS, POLICY_VERSION, VENUES, VERIFICATION
from app.publication.schemas import Approval, Publication
from tests.helpers import make_project

BLENDER = find_blender()


def approval(feature: str, venue: str | None, level: str, **extra) -> dict:
    return {"feature": feature, "venue": venue, "level": level, "policy": POLICY_VERSION, "approved_at": "2026-11-25T10:00:00Z", **extra}


# --- 자료 ---

def test_policy_data_is_complete_and_cited():
    for key, venue in VENUES.items():
        assert set(venue["levels"]) == set(FEATURES), key
        assert set(venue["levels"].values()) <= set(LEVELS), key
        assert venue["verification"] in VERIFICATION, key
        assert venue["url"].startswith("https://"), key
        for quote in venue["quotes"]:
            assert quote["url"].startswith("https://") and quote["text"]
            assert set(quote["features"]) <= set(FEATURES)
            assert quote["status"] in ("official", "secondary")
            assert len(quote["text"]) <= 160
        if venue["verification"] == "official":
            assert venue["quotes"] and all(q["status"] == "official" for q in venue["quotes"]), key
        if venue["verification"] == "not_accessed":
            assert set(venue["levels"].values()) == {"unknown"}, key  # 읽지 못한 곳은 모두 확인 필요


def test_known_strict_rules_are_encoded():
    assert VENUES["nature_portfolio"]["levels"]["ai_video"] == "prohibited"
    assert VENUES["elsevier"]["levels"]["ai_graphical_abstract"] == "prohibited"
    assert VENUES["acs"]["levels"]["ai_graphical_abstract"] == "prohibited"
    assert VENUES["acs"]["levels"]["ai_cover"] == "disclosure"
    assert VENUES["elsevier"]["levels"]["ai_cover"] == "permission"


def test_frontend_texts_cover_every_venue_feature_and_level():
    import re
    from pathlib import Path

    text = (Path(__file__).resolve().parents[2] / "frontend/src/i18n/locales/publication/en.ts").read_text(encoding="utf-8")
    keys = set(re.findall(r'^\s*"([^"]+)":', text, re.M))
    missing = [f"publication.venueWhere.{k}" for k in [*VENUES, "undecided"] if f"publication.venueWhere.{k}" not in keys]
    missing += [f"publication.venueNote.{k}" for k, v in VENUES.items() if v["note"] and f"publication.venueNote.{k}" not in keys]
    missing += [f"publication.feature.{f}" for f in FEATURES if f"publication.feature.{f}" not in keys]
    missing += [f"publication.featureHelp.{f}" for f in FEATURES if f"publication.featureHelp.{f}" not in keys]
    missing += [f"publication.level.{lv}" for lv in LEVELS if f"publication.level.{lv}" not in keys]
    missing += [f"publication.verification.{v}" for v in VERIFICATION if f"publication.verification.{v}" not in keys]
    assert missing == []


# --- 상태 ---

def test_default_is_open_and_undecided():
    publication = Publication().model_dump()
    states = {s["feature"]: s for s in rules.summary(publication)["features"]}
    assert all(s["state"] == "open" for s in states.values())  # 미정: 모두 열림(쓰기 전 확인)
    assert states["ai_video"]["requires"] == "checked_rules"


def test_only_prohibited_features_are_locked():
    nature = {"venue": "nature_portfolio", "approvals": []}
    states = {s["feature"]: s["state"] for s in rules.summary(nature)["features"]}
    assert states["ai_video"] == "locked" and states["ai_illustration"] == "locked"
    assert states["ai_processing"] == "open" and states["ai_text_assist"] == "open"
    ieee = {s["feature"]: s["state"] for s in rules.summary({"venue": "ieee", "approvals": []})["features"]}
    assert set(ieee.values()) == {"open"}


def test_confirmation_requirements_by_level():
    # 공개 필요: 읽고 확인이면 됨
    ok = {"venue": "ieee", "approvals": [approval("ai_video", "ieee", "disclosure")]}
    assert rules.feature_state(ok, "ai_video")["state"] == "confirmed"
    # 규정에 없음: 투고 규정 · 편집자 확인 체크가 있어야
    with pytest.raises(ValidationError):
        Approval(**approval("ai_video", "elsevier", "unknown"))
    checked = Approval(**approval("ai_video", "elsevier", "unknown", checked_rules=True))
    state = rules.feature_state({"venue": "elsevier", "approvals": [checked.model_dump()]}, "ai_video")
    assert state["state"] == "confirmed"
    # 금지: 서면 허락 + 근거 메모
    with pytest.raises(ValidationError):
        Approval(**approval("ai_video", "nature_portfolio", "prohibited", written_permission=True))
    with pytest.raises(ValidationError):
        Approval(**approval("ai_video", "nature_portfolio", "prohibited", note="editor said ok"))
    granted = Approval(**approval("ai_video", "nature_portfolio", "prohibited", written_permission=True,
                                  note="Editor e-mail 2026-11-20: background clip allowed, labelled AI-generated"))
    assert rules.feature_state({"venue": "nature_portfolio", "approvals": [granted.model_dump()]}, "ai_video")["state"] == "confirmed"


def test_confirmation_does_not_carry_over_to_another_venue_or_policy():
    confirmed = approval("ai_processing", None, "unknown", checked_rules=True)
    undecided = {"venue": None, "approvals": [confirmed]}
    assert rules.feature_state(undecided, "ai_processing")["state"] == "confirmed"
    moved = {"venue": "elsevier", "approvals": [confirmed]}
    assert rules.feature_state(moved, "ai_processing")["state"] == "open"  # 제출처가 바뀌면 다시 묻는다
    stale = {"venue": None, "approvals": [{**confirmed, "policy": "2025-01-01"}]}
    assert rules.feature_state(stale, "ai_processing")["state"] == "open"  # 규정 자료 판이 바뀌면 다시 묻는다
    with pytest.raises(rules.NotConfirmed):
        rules.require(moved, "ai_processing")


def test_custom_venue_levels_and_version():
    custom = {"venue": "custom", "custom": {"name": "J. Chiral Mater.", "url": "https://example.org/guide",
                                            "levels": {"ai_video": "prohibited", "ai_processing": "allowed"}}, "approvals": []}
    states = {s["feature"]: s for s in rules.summary(Publication(**custom).model_dump())["features"]}
    assert states["ai_video"]["state"] == "locked" and states["ai_processing"]["requires"] == "read"
    assert states["ai_cover"]["level"] == "unknown"
    with pytest.raises(ValidationError):
        Publication(venue="custom")
    with pytest.raises(ValidationError):
        Publication(venue="arxiv_magic")


def test_scene_keeps_publication_and_old_scenes_default():
    scene = Scene.model_validate({"objects": []})
    assert scene.publication.venue is None and scene.publication.approvals == []
    saved = Scene.model_validate({"publication": {"venue": "acs", "approvals": [approval("ai_cover", "acs", "disclosure")]}})
    assert saved.publication.approvals[0].feature == "ai_cover"


def test_disclosure_drafts():
    texts = rules.disclosures({"venue": "aps", "approvals": []}, ["ai_processing"])
    assert "Open Image Denoise" in texts[0]["text"] and "AI Use Disclosure" in texts[0]["where"]
    assert len(rules.disclosures({"venue": "aps"}, ["ai_processing", "ai_processing", "nope"])) == 1


# --- API ---

@pytest.mark.asyncio
async def test_venues_and_check_api(client):
    body = (await client.get("/publication/venues")).json()
    assert {v["id"] for v in body["venues"]} == set(VENUES)
    assert body["features"] == list(FEATURES) and body["policy_version"] == POLICY_VERSION
    res = await client.post("/publication/check", json={"publication": {"venue": "nature_portfolio"}, "used": ["ai_processing"]})
    out = res.json()
    states = {s["feature"]: s["state"] for s in out["features"]}
    assert states["ai_video"] == "locked" and out["disclosures"][0]["feature"] == "ai_processing"
    bad = await client.post("/publication/check", json={"publication": {"venue": "nope"}})
    assert bad.status_code == 422


async def _save_scene(client, project_id: int, scene: dict) -> None:
    current = (await client.get(f"/projects/{project_id}")).json()
    res = await client.put(f"/projects/{project_id}/scene", json={"scene": scene, "base_revision": current["scene_revision"]})
    assert res.status_code == 200, res.text


@pytest.mark.asyncio
async def test_render_denoise_needs_confirmation(client, app):
    """머신러닝 잡음 제거는 확인 기록이 있어야 렌더를 시작한다(확인 뒤에는 시작됨)."""
    app.state.settings = dataclasses.replace(app.state.settings, blender_path=None)
    project = await make_project(client, "Denoise policy")
    camera = {"position": [0, 0, 6], "target": [0, 0, 0], "fov": 50}
    await _save_scene(client, project["id"], {"objects": [], "camera": camera, "publication": {"venue": "acs"}})
    settings = {"target": "cloud_package", "denoise": True, "output": "png", "still": True}
    res = await client.post(f"/projects/{project['id']}/renders", json={"settings": settings})
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "publication_not_confirmed"
    assert res.json()["detail"]["params"]["feature"] == "ai_processing"
    confirmed = approval("ai_processing", "acs", "permission", checked_rules=True, note="Guide for Authors checked 2026-11-25")
    await _save_scene(client, project["id"], {"objects": [], "camera": camera, "publication": {"venue": "acs", "approvals": [confirmed]}})
    res = await client.post(f"/projects/{project['id']}/renders", json={"settings": settings})
    assert res.status_code == 202, res.text
    await app.state.runner.drain()
    render = (await client.get(f"/renders/{res.json()['render']['id']}")).json()
    assert render["report"]["publication"]["ai_features_used"] == ["ai_processing"]
    assert render["report"]["publication"]["disclosures"][0]["feature"] == "ai_processing"
    # 잡음 제거를 끄면 확인 없이 된다
    plain = await client.post(f"/projects/{project['id']}/renders", json={"settings": {**settings, "denoise": False}})
    assert plain.status_code == 202
