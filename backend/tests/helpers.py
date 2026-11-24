from pathlib import Path

import numpy as np
import pyvista as pv


async def make_project(client, name: str = "Flow study") -> dict:
    """프로젝트 하나 만들기."""
    res = await client.post("/projects", json={"name": name})
    assert res.status_code == 201, res.text
    return res.json()


async def upload(client, project_id: int, filename: str, content: bytes) -> dict:
    """파일 올리기(검증 작업 시작)."""
    res = await client.post(f"/projects/{project_id}/datasets", files={"file": (filename, content)})
    assert res.status_code == 202, res.text
    return res.json()


async def ready(client, app, project_id: int, filename: str, content: bytes) -> dict:
    """올리고 검증이 끝난 데이터."""
    started = await upload(client, project_id, filename, content)
    await app.state.runner.drain()
    res = await client.get(f"/datasets/{started['dataset']['id']}")
    assert res.status_code == 200
    return res.json()


def vtk_bytes(mesh: pv.DataSet, ext: str, tmp_path: Path, binary: bool = True) -> bytes:
    """pyvista 로 파일을 써서 내용 돌려받기."""
    path = tmp_path / f"mesh_{ext}_{id(mesh)}.{ext}"
    mesh.save(str(path), binary=binary)
    return path.read_bytes()


def issue_codes(dataset: dict, level: str | None = None) -> list[str]:
    """보고서의 문제 코드."""
    return [i["code"] for i in dataset["report"]["issues"] if level is None or i["level"] == level]


def floats(data: bytes) -> np.ndarray:
    """float32 응답."""
    return np.frombuffer(data, dtype="<f4")


def ints(data: bytes) -> np.ndarray:
    """uint32 응답."""
    return np.frombuffer(data, dtype="<u4")


def dataset_object(dataset_id: int, object_id: str = "obj1", name: str = "Data") -> dict:
    """데이터를 가리키는 장면 물체."""
    return {"id": object_id, "name": name, "type": "dataset", "data": {"dataset_id": dataset_id}}


async def save_scene(client, project: dict, objects: list[dict]) -> dict:
    """장면 저장."""
    current = (await client.get(f"/projects/{project['id']}")).json()
    res = await client.put(
        f"/projects/{project['id']}/scene",
        json={"scene": {"objects": objects}, "base_revision": current["scene_revision"]},
    )
    assert res.status_code == 200, res.text
    return res.json()
