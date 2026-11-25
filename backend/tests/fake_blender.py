"""테스트용 가짜 Blender: blender_script.py 와 같은 인자 · 출력 규칙으로 프레임 파일만 만든다.

환경 변수
- FAKE_FAIL_AT=<번호>: 그 프레임에서 한 번 실패한다(표식 파일이 있으면 그다음부터는 성공).
- FAKE_GPUS=OPTIX,CUDA: 있는 것으로 칠 GPU 종류(없으면 CPU 만).
"""

import json
import os
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1] / "app" / "render"))
import blender_lib  # noqa: E402

if "--version" in sys.argv:
    print("Blender 4.5.16 LTS (fake)")
    sys.exit(0)

args = sys.argv[sys.argv.index("--") + 1 :]
package_dir, frames_dir = Path(args[0]), Path(args[1])
opts = {"--start": None, "--end": None, "--device": "auto"}
skip = "--skip-existing" in args
for key in opts:
    if key in args:
        opts[key] = args[args.index(key) + 1]
pkg = json.loads((package_dir / "package.json").read_text(encoding="utf-8"))
gpus = {kind: [f"Fake {kind} GPU"] for kind in os.environ.get("FAKE_GPUS", "").split(",") if kind}
try:
    kind, names = blender_lib.choose_device(opts["--device"], gpus)
except blender_lib.DeviceUnavailable as exc:
    print(f"SVS_DEVICE_UNAVAILABLE {exc}", flush=True)
    sys.exit(3)
print(blender_lib.device_line(kind, names, "CYCLES"), flush=True)
frames_dir.mkdir(parents=True, exist_ok=True)
start = None if opts["--start"] is None else int(opts["--start"])
end = None if opts["--end"] is None else int(opts["--end"])
indices = blender_lib.frame_range(len(pkg["frames"]), start, end)
fail_at = os.environ.get("FAKE_FAIL_AT")
marker = frames_dir / ".failed_once"
done = 0
for index in indices:
    if skip and blender_lib.frame_done(frames_dir, index):
        done += 1
        print(f"SVS_SKIP {index}", flush=True)
        continue
    if fail_at is not None and int(fail_at) == index and not marker.exists():
        marker.write_text("x")
        print("SVS_ERROR simulated crash", flush=True)
        sys.exit(1)
    (frames_dir / f"{blender_lib.FRAME_PATTERN.format(index=index)}.png").write_bytes(b"png")
    done += 1
    print(f"Fra:{index + 1} Mem:10.00M (Peak {100 + index:.2f}M) | Time:00:00.10", flush=True)
    print(blender_lib.frame_line(done, len(indices), index, 0.1 + index / 100), flush=True)
