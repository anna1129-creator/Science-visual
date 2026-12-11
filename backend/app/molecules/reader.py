"""분자 파일(MOL · SDF · PDB) 읽기. 계산은 하지 않고 파일에 적힌 원자 · 결합 · 좌표만 RDKit 으로 읽는다."""

from __future__ import annotations

import logging
import re
import threading
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from app.lazy import lazy
from app.datasets.issues import DataError

Chem = lazy("rdkit.Chem")
rdBase = lazy("rdkit.rdBase")
rdMolDescriptors = lazy("rdkit.Chem.rdMolDescriptors")

MOLECULE_FORMATS = ("mol", "sdf", "pdb")
MAX_ATOMS = 100_000
MAX_RECORDS = 10_000
FLAT = 1e-4

_logger = logging.getLogger("rdkit")
_logger.propagate = False


class _Collect(logging.Handler):
    """이 스레드에서 나온 RDKit 메시지만 모으기(검증 작업이 여러 스레드에서 돌 수 있어서)."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.thread = threading.get_ident()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """메시지 하나."""
        if record.thread == self.thread:
            self.messages.append(record.getMessage().strip())


@contextmanager
def rdkit_messages():
    """RDKit 경고 · 오류 글을 받아 둔다."""
    handler = _Collect()
    _logger.addHandler(handler)
    try:
        yield handler.messages
    finally:
        _logger.removeHandler(handler)


def _text(path: Path) -> str:
    """파일 글(UTF-8, 안 되면 latin-1)."""
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def check_header(path: Path, ext: str) -> None:
    """MOL · SDF 는 'M  END' 줄, PDB 는 ATOM · HETATM 줄이 있어야 한다."""
    text = _text(path)
    if ext in ("mol", "sdf") and "M  END" not in text:
        raise DataError("molecule_bad_header", ext=ext)
    if ext == "pdb" and not re.search(r"^(ATOM  |HETATM)", text, re.M):
        raise DataError("molecule_bad_header", ext=ext)


def read_molecule(path: Path, ext: str) -> tuple[Chem.Mol, dict, list[str]]:
    """분자 하나와 파일 정보(분자 수 · 모델 수), RDKit 메시지."""
    info = {"molecules_in_file": 1, "unreadable": 0, "models": 1}
    with rdkit_messages() as messages:
        if ext == "mol":
            mol = Chem.MolFromMolFile(str(path), removeHs=False, sanitize=True)
        elif ext == "sdf":
            first = None
            count = unreadable = 0
            for item in Chem.SDMolSupplier(str(path), removeHs=False, sanitize=True):
                count += 1
                if item is None:
                    unreadable += 1
                elif first is None:
                    first = item
                if count >= MAX_RECORDS:
                    break
            mol = first
            info.update(molecules_in_file=count, unreadable=unreadable)
        elif ext == "pdb":
            mol = Chem.MolFromPDBFile(str(path), removeHs=False, sanitize=True)
            info["models"] = max(1, len(re.findall(r"^MODEL ", _text(path), re.M)))
        else:
            raise DataError("unsupported_format", ext=ext)
    if mol is None:
        raise DataError("molecule_parse_failed", message="; ".join(messages[-3:])[:300] or "RDKit could not read the file")
    return mol, info, list(messages)


def coordinates(mol: Chem.Mol) -> np.ndarray:
    """첫 형태(conformer)의 원자 좌표 (원자 수, 3). 없으면 오류."""
    if mol.GetNumConformers() == 0:
        raise DataError("molecule_no_coordinates")
    return np.asarray(mol.GetConformer(0).GetPositions(), dtype=np.float64)


def dimension(points: np.ndarray) -> str:
    """z 가 모두 0 이면 2D 그림, 아니면 3D."""
    return "2d" if points.size == 0 or np.abs(points[:, 2]).max() < FLAT else "3d"


def bonds(mol: Chem.Mol) -> tuple[np.ndarray, np.ndarray]:
    """결합(원자 번호 두 개)과 결합 차수(1 · 1.5 · 2 · 3)."""
    pairs = np.array([[b.GetBeginAtomIdx(), b.GetEndAtomIdx()] for b in mol.GetBonds()], dtype=np.uint32).reshape(-1, 2)
    orders = np.array([b.GetBondTypeAsDouble() for b in mol.GetBonds()], dtype=np.float32)
    return pairs, orders


def elements(mol: Chem.Mol) -> np.ndarray:
    """원자 번호."""
    return np.array([a.GetAtomicNum() for a in mol.GetAtoms()], dtype=np.uint16)


def formula(mol: Chem.Mol) -> str:
    """분자식(수소 포함, 파일에 있는 원자 기준)."""
    return rdMolDescriptors.CalcMolFormula(mol)
