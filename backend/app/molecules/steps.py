"""분자 파일 검증 6단계(데이터 올리기와 같은 틀). 결과는 meta["molecule"] 과 표시 파일."""

from app.datasets import display
from app.datasets.issues import DataError
from app.datasets.stats import bounds_of, is_degenerate
from app.molecules import chirality, reader

MOLECULE_METHOD = "atom coordinates from the file (first conformer); stored as float32 relative to origin; bonds and bond orders as read by RDKit"


def step_file(state: dict) -> None:
    """1 파일: 비었는지 · 머리 모양."""
    if state["path"].stat().st_size == 0:
        raise DataError("file_empty")
    reader.check_header(state["path"], state["ext"])


def step_structure(state: dict) -> None:
    """2 구조: 원자 · 결합 · 좌표 · 입체 화학."""
    issues = state["issues"]
    ext = state["ext"]
    mol, info, messages = reader.read_molecule(state["path"], ext)
    for message in messages[:5]:
        issues.warning("molecule_reader_warning", message=message[:300])
    atoms = mol.GetNumAtoms()
    if atoms == 0:
        raise DataError("molecule_no_atoms")
    if atoms > reader.MAX_ATOMS:
        raise DataError("molecule_too_large", atoms=atoms, limit=reader.MAX_ATOMS)
    if info["molecules_in_file"] > 1:
        issues.info("molecule_first_only", count=info["molecules_in_file"])
    if info["unreadable"]:
        issues.warning("molecule_unreadable_records", count=info["unreadable"])
    if info["models"] > 1:
        issues.info("molecule_first_model", count=info["models"])
    if ext == "pdb":
        issues.warning("molecule_pdb_bond_orders")
    points = reader.coordinates(mol)
    dim = reader.dimension(points)
    bounds = bounds_of(points)
    if is_degenerate(bounds):
        issues.warning("bounds_degenerate")
    if dim == "2d":
        issues.warning("molecule_2d")
    stereo = chirality.analyze(mol, dim)
    if stereo["unassigned"]:
        issues.warning("molecule_stereo_unassigned", count=stereo["unassigned"])
    state["molecule"] = mol
    state["points"] = points
    state["meta"] = {
        "kind": "molecule",
        "vtk_type": None,
        "n_points": atoms,
        "n_cells": int(mol.GetNumBonds()),
        "bounds": bounds,
        "cell_types": [],
        "coordinates": {"system": "cartesian", "columns": None, "source": "file", "planar": dim == "2d"},
        "molecule": {
            "format": ext,
            "title": mol.GetProp("_Name").strip()[:120] if mol.HasProp("_Name") else "",
            "formula": reader.formula(mol),
            "atoms": atoms,
            "heavy_atoms": int(mol.GetNumHeavyAtoms()),
            "bonds": int(mol.GetNumBonds()),
            "dimension": dim,
            "molecules_in_file": info["molecules_in_file"],
            "models": info["models"],
            "stereo": stereo,
        },
    }


def step_variables(state: dict) -> None:
    """3 변수: 분자에는 색으로 칠할 숫자 값이 없다(원소별 색은 화면이 정한다)."""
    state["meta"]["variables"] = []


def step_units(state: dict) -> None:
    """4 단위: MOL · SDF · PDB 좌표는 형식 규약상 옹스트롬(Å)."""
    coords = state["meta"]["coordinates"]
    coords["length_unit"] = "Å"
    coords["length_unit_source"] = "format"
    coords["units_differ"] = None


def step_time(state: dict) -> None:
    """5 시간축: 구조 하나."""
    state["meta"]["time"] = None


def step_preview(state: dict) -> None:
    """6 미리보기: 원자 좌표 · 원소 · 결합 · 결합 차수."""
    mol = state["molecule"]
    points = state["points"]
    origin = display.origin_of(points)
    pairs, orders = reader.bonds(mol)
    display.save(
        state["display_path"],
        {
            "positions": display.positions(points, origin),
            "elements": reader.elements(mol),
            "bonds": pairs,
            "orders": orders,
        },
    )
    state["display"] = display.manifest(
        "molecule",
        state["sha256"],
        point_count=int(points.shape[0]),
        points_total=int(points.shape[0]),
        bond_count=int(pairs.shape[0]),
        bounds=bounds_of(points),
        origin=origin,
        planar=state["meta"]["molecule"]["dimension"] == "2d",
        method=MOLECULE_METHOD,
    )
    del state["molecule"], state["points"]
