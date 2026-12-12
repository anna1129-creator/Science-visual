"""시네마틱 AI 영상: 줄거리의 장면마다 Blender 참고 그림 + 장면 연출 글 → Gemini Omni 영상 한 토막 → 이어 붙이기.

연출 방침(2026-11-27 → 2026-12-08 고침): 지식채널e 같은 차분하고 아름다운 다큐. AI 를 쓰는 이유(3D 렌더가 못 하는 것)를
화면에 담는다 — 크기를 넘나드는 이동, 용액 속 수많은 입자, 단계 사이의 연속 변화, 빛과 금속. 배경 · 빛은 줄거리의 배경 틀
(AI 추천, 영상마다 다르게). 특정 논문에 맞춘 묘사는 넣지 않고(과적합 방지), 논문마다 다른 것은 장면 글 · 구조 값으로만 들어간다.
금지 목록은 짧게(글자 · 사람만).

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
from app.storyboard.schema import Shot, Storyboard, palette_of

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
# 장면 종류마다 한 줄: 줄거리 형식(storyboard/schema.py)의 뜻 그대로, 중립적으로. 특정 논문 · 재료에 맞춘 묘사는 넣지 않는다
# (2026-12-08 사용자: 한 논문에 맞춰 적으면 과적합). 논문마다 다른 내용은 장면 제목 · 자막(논문에서 온 글)과 구조 값으로만 들어간다.
# note 는 3D 모형이 그릴 수 없는 단계(모형 목록에 없는 모양 · 용액 · 반응)라, 그 장면의 글을 AI 가 그림으로 옮기게 한다.
ACTION = {
    "intro": "The finished particle: {subject}.",
    "coat": "A thin, clear shell forms evenly over {subject}.",
    "etch_to_seed": "Inside the clear shell, the metal core shrinks evenly until only a small round seed remains at the centre.",
    "grow_fill": "From the small seed, {grow} grows evenly outward and fills the inside of the clear shell, taking on its shape.",
    "remove_shell": "The clear shell disappears evenly and leaves {subject} unchanged.",
    "compare_materials": "The same chiral nanostructure made of {metals} side by side.",
    "compare_handedness": "Left-handed and right-handed versions of {subject} side by side as mirror images.",
    "grow_stages": "The particle grows through these stages, one smoothly becoming the next: {stages}.",
    "size_series": "The same particle ({subject}) at different sizes side by side, true to scale: {sizes}.",
    "compare_variants": "Versions of the same particle ({subject}) side by side: {variants}.",
    "add_parts": "The structure is put together piece by piece: {parts} appear one after another.",
    "remove_parts": "{parts} disappear smoothly and leave the rest of {subject} unchanged.",
    "show_parts": "The structure smoothly changes into this state, made of: {parts}.",
    "vary": "Versions of {subject} side by side, differing in one dimension: {varied}.",
    "note": "Show this step of the work as it would look at the nanoscale, as one continuous transformation:",
}
# 왜 AI 영상인가(2026-12-08 사용자: 실제 렌더 영상을 두고 AI 를 쓰는 이유를 담을 것). 3D 렌더는 모형 목록의 모양 하나를 정확한 값으로
# 빈 공간에 보여 준다. 렌더가 못 하는 것: 크기의 실감(눈에 보이는 세계에서 나노까지 이어지는 이동), 실제 환경(용액 속 수많은 입자),
# 모형 목록에 없는 중간 모양 사이의 연속 변화(씨앗 → 결정 → 완성), 빛과 물질의 상호작용. 이 줄은 모든 논문 · 장면에 똑같이 붙는다.
AI_ROLE = ("Use what a 3D model cannot show: the journey across scales from the visible world down to the nanoscale, the particles in "
           "their real setting (many of them suspended in liquid), smooth continuous transformations between stages, and the way light "
           "interacts with the metal. Stay scientifically plausible.")
# 카메라 움직임: 지식채널e 처럼 느리고 이어지는 움직임. scale_journey 는 크기의 실감을 주는 AI 만의 장면(첫 장면 우선).
MOVES = {
    "scale_journey": "Camera: one slow, continuous journey across scales — from a small glass vial of liquid, into the liquid where "
                     "countless tiny particles drift, then gliding down to a single particle that fills the frame.",
    "slow_push_in": "Camera: a slow, steady push-in toward the particle, ending in a close-up of its surface.",
    "slow_pull_back": "Camera: starts in a close-up and slowly pulls back until the whole particle, and others around it, come into view.",
    "slow_orbit_left": "Camera: a slow, steady orbit to the left around the particle.",
    "slow_orbit_right": "Camera: a slow, steady orbit to the right around the particle.",
    "locked_off": "Camera: almost still, with a barely noticeable slow push-in.",
    "gentle_rise": "Camera: a slow, gentle rise from eye level to a higher angle while keeping the subject centred.",
    "slow_glide": "Camera: a slow sideways glide across the objects, ending centred.",
}
PREFER = {
    "intro": ["scale_journey", "slow_push_in"],
    "coat": ["locked_off", "slow_orbit_right"],
    "etch_to_seed": ["locked_off", "slow_push_in"],
    "grow_fill": ["locked_off", "gentle_rise"],
    "remove_shell": ["slow_pull_back", "slow_orbit_right"],
    "compare_materials": ["slow_glide", "slow_pull_back"],
    "compare_handedness": ["slow_orbit_right", "slow_glide"],
    "grow_stages": ["locked_off", "slow_push_in"],
    "size_series": ["slow_glide", "slow_pull_back"],
    "compare_variants": ["slow_glide", "slow_orbit_right"],
    "add_parts": ["locked_off", "slow_orbit_right"],
    "remove_parts": ["locked_off", "slow_pull_back"],
    "show_parts": ["locked_off", "slow_push_in"],
    "vary": ["slow_glide", "slow_orbit_right"],
    "note": ["slow_push_in", "slow_orbit_left", "gentle_rise", "slow_pull_back", "slow_orbit_right"],
}
# 화면 분위기: 줄거리의 배경 틀(AI 추천 · 없으면 제목으로 정함)마다 다른 배경 · 빛.
PALETTE = {
    "doc_ink": "a deep black background; the subject emerges from the darkness, lit by one large soft warm light with a faint cool edge light",
    "doc_slate": "a deep black background with a hint of blue-grey; the subject is picked out by a soft neutral light and a cool blue edge light",
    "doc_ember": "a deep black background with a faint warm brown glow; the subject is lit by a soft amber light with a warm edge light",
    "doc_moon": "a pure black background; the subject is lit from above by a single cold white light, the rest falls into shadow",
}
LOOK = ("Look: a contemplative, beautifully lit educational documentary — {palette}. High contrast, the subject is the only bright "
        "thing in the frame. Calm, flowing pacing; simple compositions with space around the subject; physically plausible materials in "
        "sharp focus.")
KEEP = "Whenever the finished particle appears, it matches the reference image (shape, gaps, handedness, material). No on-screen text or people."
SIZE_PARAMS = ("edge", "length", "particle_diameter", "diameter")
FIGURE_REF = re.compile(r"\s*\((?:Fig|Figure|Figs|Figures|Table|SI)\b[^)]*\)", re.I)  # 그림 번호는 화면에 그릴 것이 아니라 뺀다
HAIR_NM = 80_000  # 머리카락 굵기(약 80 µm) — 크기 실감용 비교


def scale_line(sb: Storyboard) -> str:
    """구조 값에서 크기 한 줄(값이 없으면 빈 글). 논문마다 값만 다르고 문장은 같다."""
    size = next((p.value for name in SIZE_PARAMS for p in sb.subject.params if p.name == name and p.value > 0), None)
    if size is None:
        return ""
    return f"Scale: the particle is about {size:g} nm across — roughly {HAIR_NM / size:,.0f} times thinner than a human hair."


def clip_seconds(duration: float) -> int:
    return max(MIN_SECONDS, min(MAX_SECONDS, round(duration)))


def pick_moves(shots: list[Shot]) -> list[str]:
    """장면마다 카메라 움직임: 그 종류에 어울리는 것 중 바로 앞 장면과 다르고 가장 덜 쓴 것. scale_journey 는 한 번만."""
    out: list[str] = []
    for shot in shots:
        options = [m for m in PREFER.get(shot.kind, list(MOVES)) if not (m == "scale_journey" and m in out)] or ["slow_push_in"]
        fresh = [m for m in options if not out or m != out[-1]] or options
        out.append(min(fresh, key=lambda m: (out.count(m), fresh.index(m))))
    return out


def composed_subject(sb: Storyboard) -> str:
    """조립 구조를 글로: 이름과 부품(물질)들."""
    made = sb.subject.composed
    shown = [p for p in made.parts if made.show is None or p.id in made.show][:8]
    parts = ", ".join(f"{p.label or p.id}{f' ({p.material})' if p.material else ''}" for p in shown)
    return f"{made.name or 'the structure'} made of {parts}"


def _part_names(sb: Storyboard, shot: Shot) -> str:
    labels = {p.id: p.label or p.id for p in sb.subject.composed.parts} if sb.subject.composed else {}
    return ", ".join(labels.get(i, i) for i in shot.parts)


def _varied(sb: Storyboard, shot: Shot) -> str:
    value = next((v for v in sb.subject.composed.values if v.name == shot.vary_name), None) if sb.subject.composed else None
    unit = {"nm": " nm", "deg": " degrees"}.get(value.unit, "") if value else ""
    return f"{(value.label or value.name) if value else shot.vary_name} of " + ", ".join(f"{v:g}{unit}" for v in shot.vary_values)


def shot_prompt(sb: Storyboard, shot: Shot, move: str) -> str:
    metal = METAL[sb.subject.material]
    subject = composed_subject(sb) if sb.subject.model == "composed" else MODEL[sb.subject.model].format(metal=metal)
    stages = " → ".join(("the finished particle" if st.shape == "final" else ("an " if st.shape[0] in "aeiou" else "a ") + st.shape.replace("_", " "))
                         + (f" about {st.size:g} nm across" if st.size else "") for st in shot.stages)
    variants = "; ".join(v.label + "".join(f", {x}" for x in (f"{v.handedness}-handed" if v.handedness else "",
                                                              METAL[v.material] if v.material else "", f"{v.size:g} nm" if v.size else "") if x)
                         for v in shot.variants)
    action = ACTION[shot.kind].format(subject=subject, grow=METAL[shot.metal or sb.subject.material],
                                      metals=", ".join(METAL[m] for m in (shot.metals or [sb.subject.material])), stages=stages,
                                      sizes=", ".join(f"{v:g} nm" for v in shot.sizes), variants=variants,
                                      parts=_part_names(sb, shot), varied=_varied(sb, shot))
    context = FIGURE_REF.sub("", f"{shot.title}." + (f" {shot.subtitle}" if shot.subtitle else "")).strip()
    scale = scale_line(sb) if shot.kind == "intro" or move == "scale_journey" else ""
    parts = [MOVES[move], f"{action} {context}", scale, AI_ROLE, LOOK.format(palette=PALETTE[palette_of(sb)]), KEEP]
    return "\n\n".join(p for p in parts if p)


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


def assemble(work: Path, clips: list[Path], titles: list[tuple[str, str]], out: Path, *, label: bool = False, show_titles: bool = True,
             transition: str = "fade", music: str | None = None, sfx: bool = False) -> None:
    """토막마다 1920×1080 · 24fps 로 맞추고 제목 · AI 표시를 얹은 뒤, 겹쳐 바뀌기(또는 바로 자르기)로 이어 붙인다.
    AI 토막의 소리는 빼고, music · sfx 가 있으면 SVS 가 합성한 소리(app/audio)를 넣는다."""
    from app.render.pipeline import _ffmpeg

    ffmpeg = _ffmpeg()
    silent = work / "silent.mp4" if (music or sfx) else out
    cuts = _join(ffmpeg, work, clips, titles, silent, label, show_titles, transition)
    if silent != out:
        from app.audio import mux

        mux.add_soundtrack(ffmpeg, silent, out, _duration(ffmpeg, silent), music, cuts, sfx)
        silent.unlink(missing_ok=True)


def _join(ffmpeg: str, work: Path, clips: list[Path], titles: list[tuple[str, str]], out: Path, label: bool, show_titles: bool,
          transition: str) -> list[float]:
    """이어 붙여 out 에 쓰고, 장면이 바뀌는 시각(초)들을 돌려준다."""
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
        chain, prev, elapsed, cuts = [], "[0:v]", durations[0], []
        for k in range(1, len(parts)):
            fade = min(FADE, durations[k - 1] / 3, durations[k] / 3)
            offset = max(0.0, elapsed - fade)
            cuts.append(round(offset + fade / 2, 3))
            label_out = f"[x{k}]"
            chain.append(f"{prev}[{k}:v]xfade=transition=fade:duration={fade:.3f}:offset={offset:.3f}{label_out}")
            prev, elapsed = label_out, offset + durations[k]
        _run([ffmpeg, "-y", *inputs, "-filter_complex", ";".join(chain), "-map", prev, "-an", "-c:v", "libx264", "-crf", "16",
              "-preset", "medium", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)])
        return cuts
    listing = work / "parts.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(out)])
    ends = [_duration(ffmpeg, p) for p in parts[:-1]]
    return [round(sum(ends[: k + 1]), 3) for k in range(len(ends))]
