"""논문 보관함: 한 번 AI 로 읽은 결과를 프로젝트 · 모드와 상관없이 다시 쓴다(같은 논문을 다른 메뉴에서도).

- 논문은 PDF 내용의 SHA-256 으로 구분한다. PDF 파일 자체는 저장하지 않는다(화면 안내와 같음).
- 읽기마다 무엇을 뽑았는지(kind) 남긴다: structure(3D 구조 값 · 줄거리). 데이터 · 시뮬레이션 모드의 AI 도 같은 곳에 다른 kind 로 쌓는다.
- 저장: storage/papers/{sha256}/meta.json, reads/{read_id}.json
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path

READ_ID = re.compile(r"^[0-9]{14}_[0-9a-f]{6}$")
SHA = re.compile(r"^[0-9a-f]{64}$")
SUMMARY_KEYS = ("id", "kind", "created_at", "project_id", "model", "provider", "cost_usd", "focus", "prompt_version", "values_count", "verified_count", "structure_notes")


def folder(storage_dir: Path, sha256: str) -> Path:
    if not SHA.match(sha256):
        raise ValueError("bad sha256")
    return storage_dir / "papers" / sha256


def save_read(storage_dir: Path, *, sha256: str, file: str, pages: int, kind: str, project_id: int, provider: str, focus: str,
              result: dict) -> dict:
    """읽은 결과 저장(값 · 단계 · 줄거리 · 인용 확인 · 사용량). 돌려주는 값은 요약."""
    base = folder(storage_dir, sha256)
    (base / "reads").mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    meta_path = base / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {"sha256": sha256, "first_seen": now.isoformat(timespec="seconds")}
    meta.update(file=file, pages=pages, title=(result.get("storyboard") or {}).get("title") or meta.get("title") or file)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    values = result.get("values") or []
    read = {
        "id": now.strftime("%Y%m%d%H%M%S") + "_" + secrets.token_hex(3),
        "kind": kind,
        "created_at": now.isoformat(timespec="seconds"),
        "project_id": project_id,
        "model": result.get("model"),
        "provider": provider,
        "cost_usd": (result.get("usage") or {}).get("cost_usd"),
        "focus": focus,
        "prompt_version": result.get("prompt_version"),
        "values_count": len(values),
        "verified_count": sum(1 for v in values if v.get("verified")),
        "structure_notes": result.get("structure_notes") or [],
        "result": {k: result.get(k) for k in ("values", "structure", "structure_notes", "steps", "storyboard", "storyboard_error", "storyboard_quotes", "usage", "model", "prompt_version")},
        "raw": result.get("raw"),
    }
    (base / "reads" / f"{read['id']}.json").write_text(json.dumps(read, ensure_ascii=False), encoding="utf-8")
    return {k: read[k] for k in SUMMARY_KEYS}


def listing(storage_dir: Path) -> list[dict]:
    """보관함의 논문들(최근 읽은 순), 논문마다 읽기 요약."""
    root = storage_dir / "papers"
    if not root.is_dir():
        return []
    papers = []
    for meta_path in root.glob("*/meta.json"):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        reads = []
        for path in (meta_path.parent / "reads").glob("*.json"):
            try:
                read = json.loads(path.read_text(encoding="utf-8"))
            except ValueError:
                continue
            reads.append({k: read.get(k) for k in SUMMARY_KEYS})
        reads.sort(key=lambda r: r["id"], reverse=True)
        papers.append({**meta, "reads": reads})
    papers.sort(key=lambda p: p["reads"][0]["id"] if p["reads"] else "", reverse=True)
    return papers


def get_read(storage_dir: Path, sha256: str, read_id: str) -> dict | None:
    if not READ_ID.match(read_id):
        return None
    path = folder(storage_dir, sha256) / "reads" / f"{read_id}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def latest_read(storage_dir: Path, sha256: str, kind: str) -> dict | None:
    """이 논문을 같은 종류로 읽은 가장 최근 결과의 요약(없으면 None) — 다시 돈 내기 전에 알려 주려고."""
    try:
        base = folder(storage_dir, sha256)
    except ValueError:
        return None
    for path in sorted((base / "reads").glob("*.json"), reverse=True) if (base / "reads").is_dir() else []:
        read = json.loads(path.read_text(encoding="utf-8"))
        if read.get("kind") == kind and read.get("result", {}).get("values") is not None:
            return {k: read.get(k) for k in SUMMARY_KEYS}
    return None
