"""시네마틱 AI 영상: 줄거리의 장면마다 Blender 참고 그림 + 장면 설명 → Gemini Omni 영상 한 토막 → 이어 붙이기.

- 참고 그림(장면마다 한 장)은 Blender 가 논문 값으로 그린 것이고, AI 는 그 그림을 참고해 자유롭게 연출한다(사용자 선택 2026-11-26).
- 모든 토막에 "AI 로 만든 연출 영상(측정 자료 아님)" 표시를 넣고, 자막은 장면 제목만 처음 몇 초.
- 가격 · 길이 규칙은 app/genmedia/service.py 와 같은 공식 문서 값(Omni 한 토막 3~15 초, 16:9).
"""

from __future__ import annotations

import base64
import subprocess
from pathlib import Path

from app.genmedia import service as gm
from app.storyboard.schema import Shot, Storyboard

MIN_SECONDS, MAX_SECONDS = 3, 15
IMAGE_INPUT_TOKENS = 1300  # 참고 그림 한 장의 입력 토큰(넉넉히 잡은 값, 입력 단가는 $1.50/1M 이라 영향이 작음)
SIZE = (1920, 1080)
FPS = 24
TITLE_SECONDS = 3.0
AI_LABEL = "AI-generated cinematic illustration · not measured data"

METAL = {"Au": "gold", "Ag": "silver", "Pd": "palladium", "Pt": "platinum"}
MODEL = {
    "helicoid": "a cube-like {metal} nanoparticle with twisted, chiral gaps carved into every face (a chiral helicoid)",
    "particle_helix": "a helix built from small {metal} nanoparticles",
    "rod_stack": "a twisted stack of {metal} nanorods",
    "gammadion": "a flat four-armed chiral {metal} nanostructure (gammadion)",
    "helix_array": "an array of {metal} nanohelices",
}
ACTION = {
    "intro": "Slow dolly-in that reveals {subject}, floating in space.",
    "coat": "A translucent glassy silica shell gradually forms around {subject}.",
    "etch_to_seed": "Inside the intact silica shell, the metal dissolves from the outside in until only a small round seed remains at the centre.",
    "grow_fill": "From the small seed, {grow} grows outward and gradually fills the inside of the silica shell, taking on its chiral shape.",
    "remove_shell": "The silica shell dissolves away and reveals the finished {subject}.",
    "compare_materials": "Slow pan across the same chiral nanostructure made of {metals}, side by side.",
    "compare_handedness": "Left-handed and right-handed versions of {subject} side by side, mirror images of each other.",
    "note": "Slow orbit around {subject} with a gentle sweep of light.",
}
LOOK = ("Cinematic, photoreal macro footage at the nanoscale: deep teal-blue background, warm key light and cool blue rim light, "
        "shallow depth of field, soft volumetric haze, floating bokeh particles, slow and smooth camera motion.")
KEEP = ("Use the reference image for the structure's appearance: keep its overall shape, proportions, number of parts and handedness. "
        "Do not add text, numbers, labels, logos, people, hands or lab equipment. No hard cuts inside the clip.")


def clip_seconds(duration: float) -> int:
    return max(MIN_SECONDS, min(MAX_SECONDS, round(duration)))


def shot_prompt(sb: Storyboard, shot: Shot) -> str:
    metal = METAL[sb.subject.material]
    subject = MODEL[sb.subject.model].format(metal=metal)
    action = ACTION[shot.kind].format(subject=subject, grow=METAL[shot.metal or sb.subject.material],
                                      metals=", ".join(METAL[m] for m in (shot.metals or [sb.subject.material])))
    context = f"Scene: {shot.title}." + (f" {shot.subtitle}" if shot.subtitle else "")
    return f"{action} {context}\n\n{LOOK}\n\n{KEEP}"


def plan(sb: Storyboard) -> list[dict]:
    """장면마다 토막 하나: 길이(3~15 초) · 프롬프트 · 자막 · 참고 그림을 그릴 시각(장면의 70%)."""
    out, start = [], 0.0
    for i, shot in enumerate(sb.shots):
        out.append({"index": i, "seconds": clip_seconds(shot.duration), "prompt": shot_prompt(sb, shot), "title": shot.title,
                    "subtitle": shot.subtitle, "still_time": round(start + shot.duration * 0.7, 3)})
        start += shot.duration
    return out


def clip_cost(clip: dict, resolution: str) -> dict:
    out_tokens = clip["seconds"] * gm.VIDEO_TOKENS_PER_SECOND[resolution]
    in_tokens = int(len(clip["prompt"]) * gm.PROMPT_MARGIN) + 50 + IMAGE_INPUT_TOKENS
    usd = out_tokens / 1e6 * gm.VIDEO_OUTPUT_PER_M + in_tokens / 1e6 * gm.VIDEO_INPUT_PER_M
    return {"output_tokens": out_tokens, "input_tokens": in_tokens, "usd": round(usd, 4)}


def total_cost(clips: list[dict], resolution: str) -> dict:
    parts = [clip_cost(c, resolution) for c in clips]
    return {"seconds": sum(c["seconds"] for c in clips), "clips": len(clips), "usd": round(sum(p["usd"] for p in parts), 4),
            "output_tokens": sum(p["output_tokens"] for p in parts), "input_tokens": sum(p["input_tokens"] for p in parts)}


def generate_clip(client, clip: dict, resolution: str, reference: bytes) -> tuple[bytes, dict]:
    """참고 그림 한 장 + 프롬프트 → mp4 바이트, 사용량."""
    content = [{"type": "image", "data": base64.b64encode(reference).decode("ascii"), "mime_type": "image/png"},
               {"type": "text", "text": clip["prompt"]}]
    interaction = client.interactions.create(model=gm.VIDEO_MODEL, input=content,
                                             response_format={"type": "video", "duration": f"{clip['seconds']}s", "resolution": resolution,
                                                              "aspect_ratio": "16:9"})
    return base64.b64decode(interaction.output_video.data), gm._usage(interaction)


def _overlays(folder: Path, index: int, title: str, subtitle: str) -> tuple[Path, Path]:
    """토막 위에 얹을 투명 그림 두 장: 장면 제목(처음 몇 초), AI 표시(계속)."""
    from PIL import Image, ImageDraw

    from app.render import captions

    title_png = folder / f"title_{index:02d}.png"
    Image.new("RGBA", SIZE, (0, 0, 0, 0)).save(title_png)
    captions.burn(title_png, [{"title": title, "subtitle": subtitle, "alpha": 1.0, "place": "lower_left"}])
    label_png = folder / "label.png"
    if not label_png.exists():
        layer = Image.new("RGBA", SIZE, (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        font = captions._font("regular", 22)
        box = draw.textbbox((0, 0), AI_LABEL, font=font)
        x, y = SIZE[0] - 48 - (box[2] - box[0]), 40
        draw.text((x + 1, y + 1), AI_LABEL, font=font, fill=(0, 0, 0, 140))
        draw.text((x, y), AI_LABEL, font=font, fill=(255, 255, 255, 200))
        layer.save(label_png)
    return title_png, label_png


def _run(cmd: list[str]) -> None:
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + (done.stderr or "")[-400:])


def assemble(work: Path, clips: list[Path], titles: list[tuple[str, str]], out: Path) -> None:
    """토막마다 1920×1080 · 24fps 로 맞추고 제목 · AI 표시를 얹은 뒤 이어 붙인다(소리는 뺌: 토막마다 달라 이어지지 않음)."""
    from app.render.pipeline import _ffmpeg

    ffmpeg = _ffmpeg()
    parts = []
    w, h = SIZE
    for i, (clip, (title, subtitle)) in enumerate(zip(clips, titles)):
        title_png, label_png = _overlays(work, i, title, subtitle)
        part = work / f"part_{i:02d}.mp4"
        graph = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps={FPS},setsar=1[b];"
                 f"[1:v]format=rgba,fade=t=out:st={TITLE_SECONDS}:d=0.6:alpha=1[t];[b][t]overlay=0:0:shortest=1[c];[c][2:v]overlay=0:0[v]")
        _run([ffmpeg, "-y", "-i", str(clip), "-loop", "1", "-i", str(title_png), "-i", str(label_png), "-filter_complex", graph,
              "-map", "[v]", "-an", "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p", str(part)])
        parts.append(part)
    listing = work / "parts.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(out)])
