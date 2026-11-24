import numpy as np
import pytest
from helpers import floats, issue_codes, make_project, ready
from rdkit import Chem
from rdkit.Chem import AllChem

from app.molecules import chirality, reader

L_ALA = "N[C@@H](C)C(=O)O"
D_ALA = "N[C@H](C)C(=O)O"
MESO_TARTARIC = "O[C@H](C(=O)O)[C@@H](O)C(=O)O"
RR_TARTARIC = "O[C@@H](C(=O)O)[C@@H](O)C(=O)O"


def mol3d(smiles: str, seed: int = 42) -> Chem.Mol:
    """수소를 붙인 3D 분자(RDKit 좌표)."""
    mol = Chem.AddHs(Chem.MolFromSmiles(smiles))
    assert AllChem.EmbedMolecule(mol, randomSeed=seed) == 0
    return mol


def mol2d(smiles: str) -> Chem.Mol:
    """2D 그림 좌표(쐐기로 입체 표시)."""
    mol = Chem.MolFromSmiles(smiles)
    AllChem.Compute2DCoords(mol)
    return mol


def molblock(mol: Chem.Mol) -> bytes:
    """MOL 파일 내용."""
    return Chem.MolToMolBlock(mol).encode()


def analyze_bytes(tmp_path, content: bytes, ext: str = "mol") -> dict:
    """파일 → 읽기 → 입체 분석."""
    path = tmp_path / f"m.{ext}"
    path.write_bytes(content)
    mol, _, _ = reader.read_molecule(path, ext)
    return chirality.analyze(mol, reader.dimension(reader.coordinates(mol)))


def labels(result: dict) -> list[str]:
    """입체 중심 표시들."""
    return [c["label"] for c in result["centers"]]


# --- 입체 분석 ---


@pytest.mark.parametrize("make", [mol3d, mol2d])
def test_l_alanine_is_s_and_chiral(tmp_path, make):
    result = analyze_bytes(tmp_path, molblock(make(L_ALA)))
    assert result["status"] == "chiral"
    assert labels(result) == ["S"]
    assert result["centers"][0]["element"] == "C"
    assert result["source"] == ("3d_coordinates" if make is mol3d else "wedge_bonds")


def test_r_s_comes_from_3d_coordinates_not_from_file_flags(tmp_path):
    """3D 파일은 좌표가 기준: 좌표만 거울처럼 뒤집으면 R 이 된다."""
    mol = mol3d(L_ALA)
    conf = mol.GetConformer()
    for i in range(mol.GetNumAtoms()):
        p = conf.GetAtomPosition(i)
        conf.SetAtomPosition(i, (-p.x, p.y, p.z))
    assert labels(analyze_bytes(tmp_path, molblock(mol))) == ["R"]


def test_d_alanine_is_r(tmp_path):
    assert labels(analyze_bytes(tmp_path, molblock(mol3d(D_ALA)))) == ["R"]


@pytest.mark.parametrize("make", [mol3d, mol2d])
def test_meso_tartaric_acid_is_not_chiral(tmp_path, make):
    result = analyze_bytes(tmp_path, molblock(make(MESO_TARTARIC)))
    assert result["status"] == "meso"
    assert sorted(labels(result)) == ["R", "S"]
    assert result["smiles"] == result["mirror_smiles"]


def test_rr_tartaric_acid_is_chiral(tmp_path):
    result = analyze_bytes(tmp_path, molblock(mol3d(RR_TARTARIC)))
    assert result["status"] == "chiral"
    assert labels(result) == ["R", "R"]


def test_achiral_and_pseudoasymmetric(tmp_path):
    assert analyze_bytes(tmp_path, molblock(mol3d("CCO")))["status"] == "achiral"
    ring = analyze_bytes(tmp_path, molblock(mol3d("C[C@H]1CC[C@@H](C)CC1")))
    assert ring["status"] == "achiral"
    assert set(labels(ring)) <= {"r", "s"}


def test_2d_without_wedges_is_undetermined_not_guessed(tmp_path):
    result = analyze_bytes(tmp_path, molblock(mol2d("NC(C)C(=O)O")))
    assert result["status"] == "undetermined"
    assert labels(result) == ["?"]
    assert result["unassigned"] == 1


def test_double_bond_e_z(tmp_path):
    assert [b["label"] for b in analyze_bytes(tmp_path, molblock(mol3d("C/C=C/C")))["double_bonds"]] == ["E"]
    assert [b["label"] for b in analyze_bytes(tmp_path, molblock(mol3d(r"C/C=C\C")))["double_bonds"]] == ["Z"]


def test_center_index_refers_to_the_file_atom_order(tmp_path):
    """수소를 빼고 판단해도 표시 번호는 파일의 원자 번호."""
    mol = Chem.AddHs(Chem.MolFromSmiles("[H]C(F)(Cl)Br"), explicitOnly=False)
    AllChem.EmbedMolecule(mol, randomSeed=1)
    result = analyze_bytes(tmp_path, molblock(mol))
    index = result["centers"][0]["atom"]
    assert mol.GetAtomWithIdx(index).GetSymbol() == "C"


@pytest.mark.parametrize(("sequence", "expected"), [("A", ["S"]), ("AF", ["S", "S"]), ("C", ["R"])])
def test_pdb_amino_acids(tmp_path, sequence, expected):
    """L-아미노산: 대부분 S, 시스테인은 R(황 때문에 우선순위가 바뀜)."""
    pep = Chem.AddHs(Chem.MolFromSequence(sequence))
    AllChem.EmbedMolecule(pep, randomSeed=7)
    result = analyze_bytes(tmp_path, Chem.MolToPDBBlock(pep).encode(), "pdb")
    assert labels(result) == expected


@pytest.mark.parametrize(("smiles", "ext"), [(L_ALA, "mol"), (RR_TARTARIC, "mol"), ("C/C=C/C", "mol")])
def test_mirror_file_inverts_every_center(tmp_path, smiles, ext):
    path = tmp_path / "a.mol"
    path.write_bytes(molblock(mol3d(smiles)))
    mol, _, _ = reader.read_molecule(path, ext)
    before = chirality.analyze(mol, "3d")
    out_ext, content = chirality.mirrored_file(mol, ext)
    after = analyze_bytes(tmp_path, content, out_ext)
    swap = {"R": "S", "S": "R"}
    assert labels(after) == [swap[label] for label in labels(before)]
    assert [b["label"] for b in after["double_bonds"]] == [b["label"] for b in before["double_bonds"]]
    original = reader.coordinates(mol)
    assert np.allclose(reader.coordinates(Chem.MolFromMolBlock(content.decode(), removeHs=False)), original * [-1, 1, 1], atol=1e-3)


def test_mirror_of_2d_drawing(tmp_path):
    path = tmp_path / "a.mol"
    path.write_bytes(molblock(mol2d(L_ALA)))
    mol, _, _ = reader.read_molecule(path, "mol")
    _, content = chirality.mirrored_file(mol, "mol")
    assert labels(analyze_bytes(tmp_path, content)) == ["R"]


def test_bad_files(tmp_path):
    path = tmp_path / "x.mol"
    path.write_text("not a molfile")
    with pytest.raises(Exception) as err:
        reader.check_header(path, "mol")
    assert err.value.code == "molecule_bad_header"
    path.write_text("junk\n\n\n  1  0  0  0  0  0  0  0  0  0999 V2000\nM  END\n")
    with pytest.raises(Exception) as err:
        reader.read_molecule(path, "mol")
    assert err.value.code == "molecule_parse_failed"


# --- 올리기 → 검증 → 표시 → 거울상 ---


@pytest.mark.asyncio
async def test_upload_mol_validates_and_displays(client, app):
    project = await make_project(client)
    data = await ready(client, app, project["id"], "ala.mol", molblock(mol3d(L_ALA)))
    assert data["status"] == "ready", data["report"]
    meta = data["meta"]["molecule"]
    assert meta["formula"] == "C3H7NO2"
    assert meta["atoms"] == 13 and meta["heavy_atoms"] == 6 and meta["dimension"] == "3d"
    assert meta["stereo"]["status"] == "chiral"
    assert [c["label"] for c in meta["stereo"]["centers"]] == ["S"]
    assert data["meta"]["coordinates"]["length_unit"] == "Å"
    assert data["meta"]["coordinates"]["length_unit_source"] == "format"
    display = data["display"]
    assert display["kind"] == "molecule" and display["point_count"] == 13 and display["bond_count"] == 12
    positions = floats((await client.get(f"/datasets/{data['id']}/display/positions")).content).reshape(-1, 3)
    assert positions.shape == (13, 3)
    body = (await client.get(f"/datasets/{data['id']}/display/molecule")).json()
    assert body["elements"][:4] == [7, 6, 6, 6]
    assert len(body["bonds"]) == 24 and len(body["orders"]) == 12
    assert 2.0 in body["orders"]


@pytest.mark.asyncio
async def test_upload_sdf_first_molecule_and_2d_warning(client, app):
    project = await make_project(client)
    content = (Chem.MolToMolBlock(mol2d(L_ALA)) + "$$$$\n" + Chem.MolToMolBlock(mol2d("CCO")) + "$$$$\n").encode()
    data = await ready(client, app, project["id"], "two.sdf", content)
    assert data["status"] == "ready"
    assert "molecule_first_only" in issue_codes(data, "info")
    assert "molecule_2d" in issue_codes(data, "warning")
    assert data["meta"]["molecule"]["molecules_in_file"] == 2
    assert data["display"]["planar"] is True


@pytest.mark.asyncio
async def test_upload_pdb_warns_about_bond_orders(client, app):
    project = await make_project(client)
    pep = Chem.AddHs(Chem.MolFromSequence("AF"))
    AllChem.EmbedMolecule(pep, randomSeed=7)
    data = await ready(client, app, project["id"], "pep.pdb", Chem.MolToPDBBlock(pep).encode())
    assert data["status"] == "ready"
    assert "molecule_pdb_bond_orders" in issue_codes(data, "warning")
    assert [c["label"] for c in data["meta"]["molecule"]["stereo"]["centers"]] == ["S", "S"]


@pytest.mark.asyncio
async def test_broken_molecule_fails_with_code(client, app):
    project = await make_project(client)
    data = await ready(client, app, project["id"], "bad.mol", b"hello")
    assert data["status"] == "failed"
    assert "molecule_bad_header" in issue_codes(data, "error")


@pytest.mark.asyncio
async def test_mirror_endpoint_creates_enantiomer_dataset(client, app):
    project = await make_project(client)
    source = await ready(client, app, project["id"], "ala.mol", molblock(mol3d(L_ALA)))
    res = await client.post(f"/datasets/{source['id']}/mirror")
    assert res.status_code == 202, res.text
    await app.state.runner.drain()
    mirror = (await client.get(f"/datasets/{res.json()['dataset']['id']}")).json()
    assert mirror["filename"] == "ala_mirror.mol"
    assert mirror["status"] == "ready"
    assert [c["label"] for c in mirror["meta"]["molecule"]["stereo"]["centers"]] == ["R"]
    assert mirror["sha256"] != source["sha256"]
    events = (await client.get(f"/datasets/{mirror['id']}/events")).json()
    derived = next(e for e in events if e["kind"] == "mirror_derived")
    assert derived["detail"]["source_sha256"] == source["sha256"]
    assert (await client.get(f"/datasets/{source['id']}")).json()["meta"]["molecule"]["stereo"]["centers"][0]["label"] == "S"


@pytest.mark.asyncio
async def test_mirror_needs_a_molecule(client, app):
    project = await make_project(client)
    csv = await ready(client, app, project["id"], "p.csv", b"x,y,z\n0,0,0\n1,1,1\n")
    res = await client.post(f"/datasets/{csv['id']}/mirror")
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "mirror_needs_molecule"


@pytest.mark.asyncio
async def test_alanine_sample(client, app):
    project = await make_project(client)
    res = await client.post(f"/projects/{project['id']}/samples", json={"name": "l_alanine"})
    assert res.status_code == 202
    await app.state.runner.drain()
    data = (await client.get(f"/datasets/{res.json()['dataset']['id']}")).json()
    assert data["is_sample"] is True
    assert [c["label"] for c in data["meta"]["molecule"]["stereo"]["centers"]] == ["S"]


@pytest.mark.asyncio
async def test_molecule_cannot_be_analyzed_like_vtk(client, app):
    project = await make_project(client)
    data = await ready(client, app, project["id"], "ala.mol", molblock(mol3d(L_ALA)))
    res = await client.post(f"/datasets/{data['id']}/analyses", json={"params": {"kind": "surface"}})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "analysis_needs_vtk"


def test_cip_iteration_limit_falls_back_to_legacy(monkeypatch):
    """대칭이 심해 새 CIP 규칙이 한도를 넘으면 멈추지 않고 예전 방식으로 기록한다."""

    def too_long(*_args, **_kwargs):
        raise RuntimeError("Max Iterations Exceeded in CIP label calculation")

    monkeypatch.setattr(chirality.rdCIPLabeler, "AssignCIPLabels", too_long)
    result = chirality.analyze(mol3d(L_ALA), "3d")
    assert result["method"] == chirality.METHOD_LEGACY_TIMEOUT
    assert labels(result) == ["S"]
