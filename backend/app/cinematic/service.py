"""시네마틱 AI 영상: 줄거리의 장면마다 Blender 참고 그림 + 장면 연출 글 → Gemini Omni 영상 한 토막 → 이어 붙이기.

연출 방침(사용자 결정 2026-11-27): 자유 연출이지만 극적인 느낌은 **카메라**로만 만든다 — 멀리서 크기를 넘나들며 확 다가가기,
물러나며 드러내기, 방향을 틀며 돌기, 크레인. 물체 모양을 바꾸거나(녹아내림 · 갈라짐 · 가지 뻗기) 반짝이 · 빛 알갱이 같은
장식을 넣지 않는다. 참고: 크기 비교 쇼츠처럼 한 번에 이어지는 확대.

- 토막 길이는 카메라가 움직일 시간을 위해 최소 6초(최대 15초, Omni 한도).
- 토막 · 참고 그림 · 프롬프트를 보관해, 장면 하나만 다시 만들기(유료)와 다시 이어 붙이기(무료: 제목 · AI 표시 · 전환)를 할 수 있다.
- 가격 · 길이 규칙은 app/genmedia/service.py 와 같은 공식 문서 값.
"""

from __future__ import annotations

import base64
import re
import subprocess
from pathlib import Path

from app.genmedia import service as gm
from app.storyboard.schema import Shot, Storyboard

MIN_SECONDS, MAX_SECONDS = 6, 15
PROMPT_MAX = 4000
IMAGE_INPUT_TOKENS = 1300  # 참고 그림 한 장의 입력 토큰(넉넉히 잡은 값, 입력 단가는 $1.50/1M 이라 영향이 작음)
SIZE = (1920, 1080)
FPS = 24
TITLE_SECONDS = 3.0
FADE = 0.6  # 장면 사이 겹쳐 바뀌는 시간(초)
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
    "intro": "We discover {subject}.",
    "coat": "A smooth, transparent silica shell slowly forms around {subject}.",
    "etch_to_seed": "Inside the intact transparent silica shell, the metal slowly shrinks from the outside in until only a small round seed remains at the centre.",
    "grow_fill": "From the small seed, {grow} slowly grows outward and fills the inside of the transparent silica shell, taking on its chiral shape.",
    "remove_shell": "The transparent silica shell gently fades away and reveals the finished {subject}.",
    "compare_materials": "The same chiral nanostructure made of {metals} stands side by side.",
    "compare_handedness": "Left-handed and right-handed versions of {subject} stand side by side as mirror images.",
    "note": "{subject} rests in the frame.",
}
# 카메라 움직임(장면 종류마다 어울리는 순서). 이웃한 장면이 같은 움직임이 되지 않게 고른다.
MOVES = {
    "scale_zoom_in": "Camera: one continuous, dramatic zoom across scales, like a powers-of-ten shot — start very far away where the particle is only a "
                     "tiny glint in a dark field, rush toward it and decelerate smoothly into an extreme macro close-up of its surface.",
    "pull_back_reveal": "Camera: start in an extreme macro close-up of the surface, then pull back dramatically in one continuous move until the "
                        "whole particle is small in the frame.",
    "orbit_left": "Camera: a sweeping 180-degree orbit to the left around the particle while slowly pushing in; near the end the camera "
                  "changes direction and settles.",
    "orbit_right": "Camera: a sweeping 180-degree orbit to the right around the particle while slowly pushing in; near the end the camera "
                   "changes direction and settles.",
    "crane_over": "Camera: start low near the base, then a crane move rising up and over the top of the particle, tilting down and turning "
                  "to reveal a new side.",
    "push_hold_pull": "Camera: a fast push-in to a close-up, a short hold while the change happens, then a smooth pull-out.",
    "tracking_turn": "Camera: a lateral tracking shot gliding past the objects from left to right, then turning to face them head-on.",
    "arc_tilt": "Camera: a slow arcing move with a gentle tilt of the horizon that ends level and centred.",
}
PREFER = {
    "intro": ["scale_zoom_in", "orbit_left"],
    "coat": ["orbit_left", "orbit_right", "arc_tilt"],
    "etch_to_seed": ["push_hold_pull", "orbit_right"],
    "grow_fill": ["crane_over", "push_hold_pull", "orbit_left"],
    "remove_shell": ["pull_back_reveal", "orbit_right"],
    "compare_materials": ["tracking_turn", "pull_back_reveal"],
    "compare_handedness": ["orbit_right", "tracking_turn"],
    "note": ["arc_tilt", "pull_back_reveal"],
}
LOOK = ("Cinematic macro photography of a single nanostructure: clean dark background with a soft gradient, a controlled key light and a "
        "subtle rim light, shallow depth of field that follows the camera, physically plausible metal and glass, natural motion blur. "
        "No floating particles, no glitter, no sparkles, no bokeh dots, no smoke, no lens flares.")
KEEP = ("The object must stay exactly as in the reference image for the whole clip: same shape, gaps, proportions, number of parts, "
        "handedness and material. Do not morph, melt, crack, sprout or add parts, except the process described above. All the drama "
        "comes from the camera movement, focus and light, not from changing the object. No text, numbers, labels, logos, people or hands. "
        "No hard cuts inside the clip.")


def clip_seconds(duration: float) -> int:
    return max(MIN_SECONDS, min(MAX_SECONDS, round(duration)))


def pick_moves(shots: list[Shot]) -> list[str]:
    """장면마다 카메라 움직임: 그 종류에 어울리는 것 중 바로 앞 장면과 다른 것."""
    out: list[str] = []
    for shot in shots:
        options = PREFER.get(shot.kind, list(MOVES))
        choice = next((m for m in options if not out or m != out[-1]), options[0])
        out.append(choice)
    return out


def shot_prompt(sb: Storyboard, shot: Shot, move: str) -> str:
    metal = METAL[sb.subject.material]
    subject = MODEL[sb.subject.model].format(metal=metal)
    action = ACTION[shot.kind].format(subject=subject, grow=METAL[shot.metal or sb.subject.material],
                                      metals=", ".join(METAL[m] for m in (shot.metals or [sb.subject.material])))
    context = f"Scene: {shot.title}." + (f" {shot.subtitle}" if shot.subtitle else "")
    return f"{MOVES[move]}\n\n{action} {context}\n\n{LOOK}\n\n{KEEP}"


def plan(sb: Storyboard, prompts: list[str] | None = None) -> list[dict]:
    """장면마다 토막 하나: 길이(6~15 초) · 카메라 움직임 · 프롬프트(사용자가 고친 글이 있으면 그것) · 자막 · 참고 그림 시각(장면의 70%)."""
    moves = pick_moves(sb.shots)
    out, start = [], 0.0
    for i, shot in enumerate(sb.shots):
        auto = shot_prompt(sb, shot, moves[i])
        custom = (prompts[i] if prompts and i < len(prompts) else "") or ""
        out.append({"index": i, "seconds": clip_seconds(shot.duration), "move": moves[i], "prompt": custom.strip()[:PROMPT_MAX] or auto,
                    "edited": bool(custom.strip()), "title": shot.title, "subtitle": shot.subtitle, "still_time": round(start + shot.duration * 0.7, 3)})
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


def _overlays(folder: Path, index: int, title: str, subtitle: str, titles: bool, label: bool) -> tuple[Path, Path]:
    """토막 위에 얹을 투명 그림 두 장: 장면 제목(처음 몇 초), AI 표시(계속). 끄면 빈 투명 그림."""
    from PIL import Image, ImageDraw

    from app.render import captions

    title_png = folder / f"title_{index:02d}.png"
    Image.new("RGBA", SIZE, (0, 0, 0, 0)).save(title_png)
    if titles and title.strip():
        captions.burn(title_png, [{"title": title, "subtitle": subtitle, "alpha": 1.0, "place": "lower_left"}])
    label_png = folder / ("label_on.png" if label else "label_off.png")
    if not label_png.exists():
        layer = Image.new("RGBA", SIZE, (0, 0, 0, 0))
        if label:
            draw = ImageDraw.Draw(layer)
            font = captions._font("regular", 22)
            box = draw.textbbox((0, 0), AI_LABEL, font=font)
            x, y = SIZE[0] - 48 - (box[2] - box[0]), 40
            draw.text((x + 1, y + 1), AI_LABEL, font=font, fill=(0, 0, 0, 140))
            draw.text((x, y), AI_LABEL, font=font, fill=(255, 255, 255, 200))
        layer.save(label_png)
    return title_png, label_png


def _run(cmd: list[str]) -> str:
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + (done.stderr or "")[-400:])
    return done.stderr or ""


def _duration(ffmpeg: str, path: Path) -> float:
    """영상 길이(초) — ffmpeg 정보 줄에서 읽는다."""
    info = subprocess.run([ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", info)
    if not m:
        raise RuntimeError(f"no duration for {path.name}")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])


def assemble(work: Path, clips: list[Path], titles: list[tuple[str, str]], out: Path, *, label: bool = True, show_titles: bool = True,
             transition: str = "fade") -> None:
    """토막마다 1920×1080 · 24fps 로 맞추고 제목 · AI 표시를 얹은 뒤, 겹쳐 바뀌기(또는 바로 자르기)로 이어 붙인다(소리는 뺌)."""
    from app.render.pipeline import _ffmpeg

    ffmpeg = _ffmpeg()
    parts = []
    w, h = SIZE
    for i, (clip, (title, subtitle)) in enumerate(zip(clips, titles)):
        title_png, label_png = _overlays(work, i, title, subtitle, show_titles, label)
        part = work / f"part_{i:02d}.mp4"
        graph = (f"[0:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps={FPS},setsar=1,format=yuv420p[b];"
                 f"[1:v]format=rgba,fade=t=out:st={TITLE_SECONDS}:d=0.6:alpha=1[t];[b][t]overlay=0:0:shortest=1[c];[c][2:v]overlay=0:0,format=yuv420p[v]")
        _run([ffmpeg, "-y", "-i", str(clip), "-loop", "1", "-i", str(title_png), "-i", str(label_png), "-filter_complex", graph,
              "-map", "[v]", "-an", "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p", str(part)])
        parts.append(part)
    if transition == "fade" and len(parts) > 1:
        durations = [_duration(ffmpeg, p) for p in parts]
        inputs: list[str] = []
        for p in parts:
            inputs += ["-i", str(p)]
        chain, prev, elapsed = [], "[0:v]", durations[0]
        for k in range(1, len(parts)):
            fade = min(FADE, durations[k - 1] / 3, durations[k] / 3)
            offset = max(0.0, elapsed - fade)
            label_out = f"[x{k}]"
            chain.append(f"{prev}[{k}:v]xfade=transition=fade:duration={fade:.3f}:offset={offset:.3f}{label_out}")
            prev, elapsed = label_out, offset + durations[k]
        _run([ffmpeg, "-y", *inputs, "-filter_complex", ";".join(chain), "-map", prev, "-an", "-c:v", "libx264", "-crf", "16",
              "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)])
        return
    listing = work / "parts.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(out)])
