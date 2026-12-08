"""영상에 합성한 소리 넣기: 그림은 다시 압축하지 않고(-c:v copy) 소리만 AAC 로 더한다."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from app.audio import synth


def add_soundtrack(ffmpeg: str, video: Path, out: Path, seconds: float, mood: synth.Mood | None, cuts: list[float], sfx: bool,
                   seed: int = 7) -> dict:
    """소리를 만들어 video 에 넣은 out 을 쓴다. 보고서에 적을 내용을 돌려준다."""
    wav = synth.write_wav(out.with_suffix(".wav"), synth.soundtrack(seconds, mood, cuts, sfx, seed))
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(video), "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
           "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)]
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=flags)
    wav.unlink(missing_ok=True)
    if done.returncode != 0 or not out.is_file():
        raise RuntimeError("ffmpeg audio mux failed: " + (done.stderr or "")[-400:])
    return {"music": mood, "sfx": sfx, "source": "synthesized in SVS (no samples, no AI)", "seed": seed}
