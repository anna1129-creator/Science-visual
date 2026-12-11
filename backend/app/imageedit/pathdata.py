"""패스 레이어의 d(절대 좌표 M · L · C · Z) 읽기. 화면 pathData.ts 와 같은 규칙."""

import re

TOKEN = re.compile(r"[MLCZ]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
COUNT = {"M": 2, "L": 2, "C": 6, "Z": 0}


def parse(d: str) -> list[tuple[str, list[float]]]:
    """[(명령, 숫자들)]. 모양이 틀리면 ValueError. 첫 명령은 M 이어야 한다."""
    out: list[tuple[str, list[float]]] = []
    cmd: str | None = None
    nums: list[float] = []

    def flush():
        if cmd is None:
            return
        need = COUNT[cmd]
        if need == 0:
            if nums:
                raise ValueError("Z takes no numbers")
            out.append(("Z", []))
            return
        if not nums or len(nums) % need:
            raise ValueError(f"{cmd} needs {need} numbers")
        for i in range(0, len(nums), need):
            out.append((cmd if i == 0 or cmd != "M" else "L", nums[i:i + need]))

    for token in TOKEN.findall(d):
        if token in COUNT:
            flush()
            cmd, nums = token, []
        else:
            if cmd is None:
                raise ValueError("path must start with M")
            nums.append(float(token))
    flush()
    if not out or out[0][0] != "M":
        raise ValueError("path must start with M")
    return out
