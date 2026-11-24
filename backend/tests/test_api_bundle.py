import io
import json
import zipfile

import pytest
import pytest_asyncio
from helpers import dataset_object, make_project, ready, save_scene

CSV = b"x,y,z,p\n0,0,0,1\n1,0,0,2\n"


@pytest_asyncio.fixture
async def exported(client, app):
    """데이터 · 장면 · 버전이 있는 프로젝트를 내보낸 zip."""
    project = await make_project(client, "Export me")
    data = await ready(client, app, project["id"], "flow.csv", CSV)
    await save_scene(client, project, [dataset_object(data["id"], name="Flow")])
    await client.post(f"/projects/{project['id']}/versions", json={"label": "base"})
    res = await client.get(f"/projects/{project['id']}/export")
    assert res.status_code == 200
    return {"project": project, "data": data, "zip": res.content, "headers": res.headers}


def rebuild(original: bytes, change) -> bytes:
    """zip 안 파일 하나를 바꾼 새 zip."""
    source = zipfile.ZipFile(io.BytesIO(original))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            name, content = change(info.filename, source.read(info))
            if name is not None:
                target.writestr(name, content)
    return out.getvalue()


async def import_zip(client, content: bytes):
    """zip 가져오기."""
    return await client.post("/projects/import", files={"file": ("p.svs.zip", content)})


@pytest.mark.asyncio
async def test_export_contents(exported):
    zf = zipfile.ZipFile(io.BytesIO(exported["zip"]))
    sha = exported["data"]["sha256"]
    assert sorted(zf.namelist()) == ["manifest.json", f"originals/{sha}", "project.json"]
    assert zf.read(f"originals/{sha}") == CSV
    manifest = json.loads(zf.read("manifest.json"))
    assert manifest["format"] == "svs-project"
    assert manifest["format_version"] == 1
    payload = json.loads(zf.read("project.json"))
    assert payload["name"] == "Export me"
    assert payload["datasets"][0]["events"][0]["kind"] == "uploaded"
    assert payload["versions"][0]["label"] == "base"
    assert "Export_me.svs.zip" in exported["headers"]["content-disposition"]


@pytest.mark.asyncio
async def test_import_roundtrip(client, app, exported):
    res = await import_zip(client, exported["zip"])
    assert res.status_code == 201, res.text
    project = res.json()
    assert project["name"] == "Export me"
    assert project["id"] != exported["project"]["id"]
    await app.state.runner.drain()
    datasets = (await client.get(f"/projects/{project['id']}/datasets")).json()
    assert len(datasets) == 1
    assert datasets[0]["status"] == "ready"
    assert datasets[0]["sha256"] == exported["data"]["sha256"]
    assert project["scene"]["objects"][0]["data"]["dataset_id"] == datasets[0]["id"]
    versions = (await client.get(f"/projects/{project['id']}/versions")).json()
    assert [(v["kind"], v["label"]) for v in versions] == [("import", ""), ("manual", "base")]
    kinds = [e["kind"] for e in (await client.get(f"/datasets/{datasets[0]['id']}/events")).json()]
    assert kinds[:3] == ["uploaded", "validated", "display_derived"]
    assert "imported" in kinds
    assert kinds[-2:] == ["validated", "display_derived"]


@pytest.mark.asyncio
async def test_import_rejects_tampered_original(client, app, exported):
    sha = exported["data"]["sha256"]
    tampered = rebuild(exported["zip"], lambda n, c: (n, b"x,y\n9,9\n" if n == f"originals/{sha}" else c))
    projects_before = len((await client.get("/projects")).json())
    res = await import_zip(client, tampered)
    assert res.status_code == 422
    assert res.json()["detail"] == {"code": "bundle_hash_mismatch", "params": {"filename": "flow.csv"}}
    assert len((await client.get("/projects")).json()) == projects_before


@pytest.mark.asyncio
async def test_import_failure_leaves_no_new_original(client, app, exported):
    sha = exported["data"]["sha256"]
    await client.delete(f"/projects/{exported['project']['id']}")
    assert not app.state.storage.has_original(sha)

    def drop_scene_target(name, content):
        if name == "project.json":
            payload = json.loads(content)
            payload["scene"]["objects"][0]["data"]["dataset_id"] = 999
            return name, json.dumps(payload)
        return name, content

    res = await import_zip(client, rebuild(exported["zip"], drop_scene_target))
    assert res.status_code == 422
    assert res.json()["detail"]["params"]["reason"] == "scene_datasets"
    assert not app.state.storage.has_original(sha)


@pytest.mark.asyncio
async def test_import_missing_original(client, exported):
    sha = exported["data"]["sha256"]
    res = await import_zip(client, rebuild(exported["zip"], lambda n, c: (None if n == f"originals/{sha}" else n, c)))
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "bundle_missing_file"


@pytest.mark.asyncio
async def test_import_not_zip(client):
    res = await import_zip(client, b"not a zip")
    assert res.status_code == 422
    assert res.json()["detail"] == {"code": "bundle_invalid", "params": {"reason": "not_zip"}}


@pytest.mark.asyncio
async def test_import_wrong_format(client, exported):
    res = await import_zip(
        client, rebuild(exported["zip"], lambda n, c: (n, json.dumps({"format": "other"}) if n == "manifest.json" else c))
    )
    assert res.json()["detail"]["params"]["reason"] == "format"


@pytest.mark.asyncio
async def test_import_future_version(client, exported):
    manifest = json.dumps({"format": "svs-project", "format_version": 99})
    res = await import_zip(client, rebuild(exported["zip"], lambda n, c: (n, manifest if n == "manifest.json" else c)))
    assert res.json()["detail"]["code"] == "bundle_version_unsupported"


@pytest.mark.asyncio
async def test_import_bad_project_json(client, exported):
    res = await import_zip(client, rebuild(exported["zip"], lambda n, c: (n, b"{oops" if n == "project.json" else c)))
    assert res.json()["detail"]["params"] == {"bad_json": "project.json"}


@pytest.mark.asyncio
async def test_import_rejects_path_like_sha(client, exported):
    def evil(name, content):
        if name == "project.json":
            payload = json.loads(content)
            payload["datasets"][0]["sha256"] = "../../../../evil"
            return name, json.dumps(payload)
        return name, content

    res = await import_zip(client, rebuild(exported["zip"], evil))
    assert res.status_code == 422
    assert res.json()["detail"]["params"]["reason"] == "project"


@pytest.mark.asyncio
async def test_import_rejects_unsupported_format_entry(client, exported):
    def stl(name, content):
        if name == "project.json":
            payload = json.loads(content)
            payload["datasets"][0]["format"] = "stl"
            return name, json.dumps(payload)
        return name, content

    res = await import_zip(client, rebuild(exported["zip"], stl))
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_export_empty_project(client):
    project = await make_project(client, "Empty / project?")
    res = await client.get(f"/projects/{project['id']}/export")
    zf = zipfile.ZipFile(io.BytesIO(res.content))
    assert sorted(zf.namelist()) == ["manifest.json", "project.json"]
    assert "Empty_project.svs.zip" in res.headers["content-disposition"]
    imported = await import_zip(client, res.content)
    assert imported.status_code == 201
    assert imported.json()["dataset_count"] == 0


@pytest.mark.asyncio
async def test_export_leaves_no_temp_files(client, app, exported):
    leftovers = [p for p in (app.state.storage.root / "tmp").iterdir()]
    assert leftovers == []
