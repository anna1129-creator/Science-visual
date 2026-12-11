"""처음 쓸 때 불러오기: 서버를 켤 때 VTK · pyvista · pandas · scipy · RDKit · matplotlib · LangChain 을 모두 읽으면 수십 초가 걸린다.

    pv = lazy("pyvista")   # 여기서는 아무것도 읽지 않음
    pv.read(path)          # 처음 쓰는 순간 import

이름 붙임(타입 힌트)에 쓰는 모듈은 파일 맨 위에 `from __future__ import annotations` 가 있어야 한다(힌트를 실행하지 않게).
"""

from __future__ import annotations

import importlib
import threading
from types import ModuleType
from typing import Callable

_lock = threading.RLock()


def _quiet_vtk() -> None:
    """VTK 가 stderr 로 쏟는 경고를 끈다(파일 오류는 우리 검사가 보고서로 알림)."""
    import vtk

    vtk.vtkLogger.SetStderrVerbosity(vtk.vtkLogger.VERBOSITY_OFF)


def _rdkit_logger() -> None:
    """RDKit 경고를 파이썬 로그로(화면에 바로 찍히지 않게)."""
    from rdkit import rdBase

    rdBase.LogToPythonLogger()


# 처음 불러올 때 한 번 할 일
_HOOKS: dict[str, Callable[[], None]] = {"vtk": _quiet_vtk, "pyvista": _quiet_vtk, "rdkit": _rdkit_logger}
_done: set[str] = set()


class LazyModule:
    """속성을 처음 읽을 때 진짜 모듈을 불러온다. 실패하면 그때 ImportError."""

    def __init__(self, name: str):
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_module", None)

    def _load(self) -> ModuleType:
        module = object.__getattribute__(self, "_module")
        if module is None:
            name = object.__getattribute__(self, "_name")
            with _lock:
                module = importlib.import_module(name)
                root = name.split(".")[0]
                hook = _HOOKS.get(name) or _HOOKS.get(root)
                if hook and root not in _done:
                    _done.add(root)
                    hook()
            object.__setattr__(self, "_module", module)
        return module

    def __getattr__(self, attr: str):
        return getattr(self._load(), attr)

    def __repr__(self) -> str:
        return f"<lazy module {object.__getattribute__(self, '_name')}>"


def lazy(name: str) -> LazyModule:
    return LazyModule(name)
