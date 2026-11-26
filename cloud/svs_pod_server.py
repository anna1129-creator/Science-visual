"""RunPod GPU 서버에서 도는 작은 HTTP 서버(표준 라이브러리만). SVS 가 꾸러미를 보내면 Blender 를 받아 그리고, 프레임 zip 을 돌려준다.

- 모든 요청은 헤더 X-SVS-Token 이 환경변수 SVS_TOKEN 과 같아야 한다(SVS 가 pod 를 만들 때 한 번 쓸 토큰을 넣음).
- POST /package (zip 본문) → 백그라운드에서 Blender 4.5.16 받기(SHA-256 확인) → svs_worker 로 그리기 → frames.zip
- GET /status → {"state": waiting | installing | rendering | done | failed, "done": n, "total": m, "error": ...}
- GET /frames.zip → 결과
- 아무 요청이 SVS_IDLE_MINUTES(기본 30) 분 동안 없으면 스스로 끝난다(비용 보호, SVS 도 따로 pod 를 지운다).
"""

import hashlib
import json
import os
import subprocess
import sys
import tarfile
import threading
import time
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN = os.environ.get("SVS_TOKEN", "")
WORK = Path(os.environ.get("SVS_WORK", "/workspace/svs"))
IDLE = float(os.environ.get("SVS_IDLE_MINUTES", "30")) * 60
VERSION = "4.5.16"
NAME = f"blender-{VERSION}-linux-x64"
BASE = "https://download.blender.org/release/Blender4.5/"
MAX_ZIP = 4 * 1024 ** 3
STATE = {"state": "waiting", "done": 0, "total": 0, "error": None}
LAST = [time.time()]


def install_blender() -> Path:
    exe = WORK / NAME / "blender"
    if exe.is_file():
        return exe
    STATE["state"] = "installing"
    archive = WORK / f"{NAME}.tar.xz"
    sums = urllib.request.urlopen(BASE + f"blender-{VERSION}.sha256", timeout=120).read().decode()
    expected = next(line.split()[0] for line in sums.splitlines() if line.strip().endswith(f"{NAME}.tar.xz"))
    urllib.request.urlretrieve(BASE + f"{NAME}.tar.xz", archive)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest != expected:
        raise RuntimeError("blender checksum mismatch")
    with tarfile.open(archive) as tf:
        tf.extractall(WORK)
    return exe


def render(package: Path) -> None:
    try:
        blender = install_blender()
        with zipfile.ZipFile(package) as zf:
            names = [n for n in zf.namelist() if n.startswith("svs_cloud/") and n.endswith(".py")]
            for name in names:
                zf.extract(name, WORK)
            pkg = json.loads(zf.read("svs_cloud/package/package.json"))
        STATE.update(state="rendering", total=len(pkg["frames"]))
        frames = WORK / "frames"
        proc = subprocess.Popen([sys.executable, str(WORK / "svs_cloud" / "svs_worker.py"), str(package), "--blender", str(blender),
                                 "--device", "auto", "--out", str(frames), "--retries", "1"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout:
            if line.startswith("frame "):
                STATE["done"] = sum(1 for p in frames.glob("frame_*.png"))
        code = proc.wait()
        with zipfile.ZipFile(WORK / "frames.zip", "w") as out:
            for f in sorted(frames.iterdir()):
                out.write(f, f"frames/{f.name}")
        STATE.update(state="done" if code == 0 else "failed", done=sum(1 for p in frames.glob("frame_*.png")), error=None if code == 0 else f"worker exit {code}")
    except Exception as exc:  # noqa: BLE001
        STATE.update(state="failed", error=str(exc)[:300])


class Handler(BaseHTTPRequestHandler):
    def _ok(self) -> bool:
        LAST[0] = time.time()
        if not TOKEN or self.headers.get("X-SVS-Token") != TOKEN:
            self.send_response(403)
            self.end_headers()
            return False
        return True

    def _json(self, body: dict, code: int = 200) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802
        if not self._ok():
            return
        if self.path == "/status":
            self._json(STATE)
        elif self.path == "/frames.zip" and (WORK / "frames.zip").is_file():
            data = (WORK / "frames.zip").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):  # noqa: N802
        if not self._ok():
            return
        if self.path != "/package" or STATE["state"] != "waiting":
            self._json({"error": "busy or wrong path"}, 409)
            return
        size = int(self.headers.get("Content-Length", "0"))
        if size <= 0 or size > MAX_ZIP:
            self._json({"error": "bad size"}, 413)
            return
        WORK.mkdir(parents=True, exist_ok=True)
        package = WORK / "cloud_package.zip"
        with package.open("wb") as out:
            remaining = size
            while remaining:
                chunk = self.rfile.read(min(remaining, 1 << 20))
                if not chunk:
                    break
                out.write(chunk)
                remaining -= len(chunk)
        STATE["state"] = "installing"
        threading.Thread(target=render, args=(package,), daemon=True).start()
        self._json({"accepted": True}, 202)

    def log_message(self, *_):
        pass


def watchdog(server: ThreadingHTTPServer) -> None:
    while True:
        time.sleep(30)
        busy = STATE["state"] in ("installing", "rendering")
        if not busy and time.time() - LAST[0] > IDLE:
            server.shutdown()
            return


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", 8000), Handler)
    threading.Thread(target=watchdog, args=(srv,), daemon=True).start()
    srv.serve_forever()
