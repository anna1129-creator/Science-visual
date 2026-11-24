"""OpenFOAM 계산 실행(WSL 안). 계산 엔진(OpenFOAM)과 시각화 엔진을 나눈다(문서 6장).

예제: 덮개 구동 공동(lid-driven cavity). 설치된 OpenFOAM 의 공식 예제를 복사해 값만 바꾼다.
- 한 변 L = 0.1 m 정사각형(예제 격자 그대로), 윗면이 U 로 움직인다. Re = U·L/ν.
- 시간 간격은 쿠랑 수 0.5 가 되게 정한다: Δt = 0.5·Δx/U, Δx = L/N.
- 층류로 푼다(OpenFOAM 13 예제는 난류 모델이 켜져 있어 simulationType 을 laminar 로 바꾼다). Re 가 크면(2000 초과) 결과를 믿기 어렵다고 알린다.
- 점성 계수는 단위 없이 숫자만 넣는다(m²/s, 13 의 '값 [단위]' 형식과 예전 형식 모두 읽는다).
"""

import math
import re
import shlex
import subprocess
import sys
from pathlib import PureWindowsPath

LENGTH = 0.1
COURANT = 0.5
MAX_STEPS = 1_000_000
LAMINAR_RE = 2000
TIME_LINE = re.compile(r"^Time = ([0-9.eE+-]+)")
FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def _decode(raw: bytes) -> str:
    """wsl.exe 는 UTF-16 으로 쓸 때가 있다."""
    if raw.count(b"\x00") > len(raw) // 4:
        return raw.decode("utf-16-le", errors="replace")
    return raw.decode("utf-8", errors="replace")


def _run(args: list[str], timeout: float = 60) -> tuple[int, str]:
    try:
        out = subprocess.run(args, capture_output=True, timeout=timeout, creationflags=FLAGS)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return out.returncode, _decode(out.stdout + out.stderr)


FIND_BASHRC = "ls -d /opt/openfoam*/etc/bashrc /usr/lib/openfoam/openfoam*/etc/bashrc 2>/dev/null | sort -V | tail -1"


def detect() -> dict:
    """WSL 배포판마다 OpenFOAM 을 찾고, 실제로 실행되는지(foamDictionary -help)까지 본다. 되는 첫 배포판을 쓴다.

    CPU 가 패키지의 명령어 세트(예: x86-64-v3)를 지원하지 않으면 설치돼 있어도 실행되지 않으므로 problems 에 적는다.
    """
    status = {"wsl": False, "distro": None, "openfoam": None, "bashrc": None, "available": False, "problems": []}
    code, text = _run(["wsl.exe", "-l", "-q"])
    distros = [line.strip().strip("\x00") for line in text.splitlines() if line.strip().strip("\x00")]
    if code != 0 or not distros:
        return status
    status["wsl"] = True
    status["distro"] = distros[0]
    for distro in distros:
        code, text = _run(["wsl.exe", "-d", distro, "--exec", "bash", "-c", FIND_BASHRC], timeout=120)
        bashrc = text.strip().splitlines()[-1].strip() if code == 0 and text.strip() else ""
        if not bashrc.endswith("/etc/bashrc"):
            continue
        code, text = _run(["wsl.exe", "-d", distro, "--exec", "bash", "-c", f"source {shlex.quote(bashrc)} >/dev/null 2>&1; foamDictionary -help >/dev/null"], timeout=120)
        version = bashrc.split("/")[-3]
        if code == 0:
            status.update(distro=distro, bashrc=bashrc, openfoam=version, available=True)
            return status
        reason = "cpu_isa" if "ISA level" in text else "not_runnable"
        status["problems"].append({"distro": distro, "openfoam": version, "reason": reason})
    return status


def plan(params: dict) -> dict:
    """계산에 쓸 값(시간 간격 · 저장 간격 · Re) — 실행 전에 보여 준다."""
    u, nu, cells = params["lid_velocity"], params["viscosity"], params["cells"]
    dx = LENGTH / cells
    dt = COURANT * dx / u
    steps = math.ceil(params["end_time"] / dt - 1e-9)
    write_every = max(1, round(params["write_interval"] / dt))
    reynolds = u * LENGTH / nu
    notes = []
    if reynolds > LAMINAR_RE:
        notes.append({"code": "simulation_high_reynolds", "params": {"reynolds": round(reynolds, 1), "limit": LAMINAR_RE}})
    return {"length": LENGTH, "dx": dx, "delta_t": dt, "steps": steps, "write_every": write_every,
            "writes": steps // write_every + 1, "reynolds": reynolds, "courant": COURANT, "notes": notes}


def work_dir(sim_id: int) -> str:
    """WSL 안 작업 폴더(셸이 $HOME 을 풀도록 큰따옴표 안에 넣는다). 번호만 들어가므로 안전하다."""
    return f"$HOME/svs_runs/{int(sim_id)}"


def script(params: dict, computed: dict, bashrc: str, work: str, result_unix: str) -> str:
    """WSL 안에서 돌릴 bash. 예제 위치 · 점성 파일은 OpenFOAM 판마다 달라 둘 다 본다."""
    q = shlex.quote
    nu = f"{params['viscosity']:.10g}"
    lid = f"uniform ({params['lid_velocity']:.10g} 0 0)"
    lines = [
        "set -e -o pipefail",
        f"source {q(bashrc)}",
        f'WORK="{work}"',
        'rm -rf "$WORK" && mkdir -p "$WORK" && echo $$ > "$WORK/pid"',
        'if [ -d "$FOAM_TUTORIALS/incompressibleFluid/cavity" ]; then SRC="$FOAM_TUTORIALS/incompressibleFluid/cavity"; SOLVER=foamRun;',
        'elif [ -d "$FOAM_TUTORIALS/incompressible/icoFoam/cavity/cavity" ]; then SRC="$FOAM_TUTORIALS/incompressible/icoFoam/cavity/cavity"; SOLVER=icoFoam;',
        'else echo "SVS_ERROR cavity tutorial not found"; exit 3; fi',
        'cp -r "$SRC" "$WORK/cavity" && cd "$WORK/cavity"',
        f"sed -i 's/(20 20 1)/({params['cells']} {params['cells']} 1)/' system/blockMeshDict",
        f"foamDictionary system/controlDict -entry endTime -set {params['end_time']:.10g}",
        f"foamDictionary system/controlDict -entry deltaT -set {computed['delta_t']:.10g}",
        "foamDictionary system/controlDict -entry writeControl -set timeStep",
        f"foamDictionary system/controlDict -entry writeInterval -set {computed['write_every']}",
        f"foamDictionary 0/U -entry boundaryField/movingWall/value -set {q(lid)}",
        "if [ -f constant/momentumTransport ]; then foamDictionary constant/momentumTransport -entry simulationType -set laminar; fi",
        "for f in constant/physicalProperties constant/transportProperties; do",
        f'  if [ -f "$f" ]; then foamDictionary "$f" -entry nu -set {q(nu)}; fi',
        "done",
        'echo "SVS_STAGE mesh"',
        "blockMesh > log.blockMesh 2>&1",
        'echo "SVS_STAGE solver $SOLVER"',
        '"$SOLVER" 2>&1 | tee log.solver',
        'cd "$WORK" && python3 -c "import shutil; shutil.make_archive(\'result\', \'zip\', \'.\', \'cavity\')"',
        f'cp "$WORK/result.zip" {q(result_unix)}',
        'echo "SVS_DONE"',
    ]
    return "\n".join(lines)


def windows_to_wsl(path: str) -> str:
    """C:\\a\\b → /mnt/c/a/b."""
    p = PureWindowsPath(path)
    drive = p.drive.rstrip(":").lower()
    return f"/mnt/{drive}/" + "/".join(p.parts[1:])


def progress_of(line: str, end_time: float) -> float | None:
    """풀이기 출력 'Time = 0.005' → 0~1."""
    found = TIME_LINE.match(line.strip())
    if not found:
        return None
    try:
        value = float(found.group(1).rstrip("s"))
    except ValueError:
        return None
    return min(1.0, max(0.0, value / end_time))
