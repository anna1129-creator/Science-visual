"""Blender 안에서 도는 렌더 스크립트(서버 모듈을 쓰지 않는다. 같은 폴더의 blender_lib.py 만 쓴다).

실행: blender -b --factory-startup --disable-autoexec --python-exit-code 1 -P blender_script.py --
      <꾸러미 폴더> <프레임 폴더> [--start i] [--end j] [--device auto|cpu|cuda|optix] [--skip-existing]

- 색: 값 → (Map Range: 프레임마다 범위) → 색표 이미지(화면과 같은 색 지도, sRGB) → 셰이더. 화면 톤 매핑 없이(Standard) 내보낸다.
- 'flat' 은 발광(Emission)으로 그려 색 지도 색이 그대로 나온다. 'lit' 은 조명을 받아 밝기가 바뀐다.
- 장치: 쓴 장치를 "SVS_DEVICE {json}" 으로, 프레임마다 "SVS_FRAME 끝낸수 전체 번호 초" 를 출력한다.
- 프레임은 tmp_ 이름으로 그린 뒤 이름을 바꿔, 도중에 꺼져도 깨진 프레임이 '다 그린 것'으로 남지 않는다.
"""

import argparse
import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

import blender_lib  # noqa: E402
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

AMBIENT_SCALE = 1 / math.pi
SHADOW_ANGLE = {"none": 0.0, "hard": 0.0, "soft": math.radians(3.0)}
FILTER_WIDTH = {"off": 0.01, "standard": 1.5, "high": 2.0}
ADAPTIVE = {"preview": 0.03, "custom": 0.01, "final": 0.005}  # 남은 잡음 기준(낮을수록 깨끗, 오래 걸림)


def srgb_to_linear(c):
    """sRGB 0~1 → 장면 선형 값."""
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def hex_rgb(value):
    """'#rrggbb' → sRGB 0~1 세 값."""
    value = value.lstrip("#")
    return [int(value[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def make_mesh(name, verts, faces):
    """numpy 배열로 메시 만들기."""
    mesh = bpy.data.meshes.new(name)
    try:
        mesh.vertices.add(len(verts))
        mesh.vertices.foreach_set("co", np.ascontiguousarray(verts, dtype=np.float32).ravel())
        mesh.loops.add(len(faces) * 3)
        mesh.loops.foreach_set("vertex_index", np.ascontiguousarray(faces, dtype=np.int32).ravel())
        mesh.polygons.add(len(faces))
        mesh.polygons.foreach_set("loop_start", np.arange(0, len(faces) * 3, 3, dtype=np.int32))
        mesh.update(calc_edges=True)
    except Exception:
        bpy.data.meshes.remove(mesh)
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(np.asarray(verts).tolist(), [], np.asarray(faces).tolist())
        mesh.update(calc_edges=True)
    try:
        mesh.shade_smooth()
    except AttributeError:
        mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), dtype=bool))
    return mesh


def lut_image(name, colors):
    """색 지도 표 이미지(1024 x 1, sRGB 바이트 — 화면 색 그대로)."""
    image = bpy.data.images.get(name)
    if image is not None:
        return image
    rgba = np.ones((len(colors), 4), dtype=np.float32)
    rgba[:, :3] = np.asarray(colors, dtype=np.float32)
    image = bpy.data.images.new(name, width=len(colors), height=1, alpha=False, float_buffer=False)
    image.colorspace_settings.name = "sRGB"
    image.pixels.foreach_set(rgba.ravel())
    image.pack()
    return image


def shader_output(nt, color_socket, spec, flat):
    """색 → 조명 셰이더 또는 발광. 불투명도는 Alpha(조명) / Transparent 섞기(발광)."""
    nodes, links = nt.nodes, nt.links
    out = nodes.new("ShaderNodeOutputMaterial")
    if flat:
        emission = nodes.new("ShaderNodeEmission")
        emission.inputs["Strength"].default_value = 1.0
        links.new(color_socket, emission.inputs["Color"])
        transparent = nodes.new("ShaderNodeBsdfTransparent")
        mix = nodes.new("ShaderNodeMixShader")
        mix.inputs[0].default_value = 1.0
        links.new(transparent.outputs[0], mix.inputs[1])
        links.new(emission.outputs[0], mix.inputs[2])
        links.new(mix.outputs[0], out.inputs["Surface"])
        return ("mix", mix.inputs[0])
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = spec.get("roughness", 0.6)
    bsdf.inputs["Metallic"].default_value = spec.get("metalness", 0.0)
    links.new(color_socket, bsdf.inputs["Base Color"])
    links.new(bsdf.outputs[0], out.inputs["Surface"])
    return ("alpha", bsdf.inputs["Alpha"])


def material_for(name, spec, flat):
    """조각 재질. 돌려주는 것: (재질, 범위 노드 또는 None, 불투명도 입력)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    nodes, links = nt.nodes, nt.links
    range_node = None
    if spec["kind"] == "map":
        value = nodes.new("ShaderNodeAttribute")
        value.attribute_type = "GEOMETRY"
        value.attribute_name = "svs_value"
        range_node = nodes.new("ShaderNodeMapRange")
        range_node.data_type = "FLOAT"
        range_node.clamp = True
        range_node.inputs["To Min"].default_value = 0.0
        range_node.inputs["To Max"].default_value = 1.0
        links.new(value.outputs["Fac"], range_node.inputs["Value"])
        coord = nodes.new("ShaderNodeCombineXYZ")
        coord.inputs["Y"].default_value = 0.5
        links.new(range_node.outputs["Result"], coord.inputs["X"])
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = lut_image(f"lut_{spec['colormap']}", spec["lut"])
        tex.interpolation = "Closest"
        tex.extension = "EXTEND"
        links.new(coord.outputs[0], tex.inputs["Vector"])
        nan = nodes.new("ShaderNodeAttribute")
        nan.attribute_type = "GEOMETRY"
        nan.attribute_name = "svs_nan"
        mix = nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        links.new(nan.outputs["Fac"], mix.inputs[0])
        links.new(tex.outputs["Color"], mix.inputs[6])
        mix.inputs[7].default_value = (*srgb_to_linear(spec["nan_color"]).tolist(), 1.0)
        color = mix.outputs[2]
    elif spec["kind"] == "colors":
        attr = nodes.new("ShaderNodeAttribute")
        attr.attribute_type = "GEOMETRY"
        attr.attribute_name = "svs_color"
        color = attr.outputs["Color"]
    else:
        rgb = nodes.new("ShaderNodeRGB")
        rgb.outputs[0].default_value = (*srgb_to_linear(spec["color"]).tolist(), 1.0)
        color = rgb.outputs[0]
    if not flat and spec["kind"] == "metal":
        return mat, None, metal_output(nt, spec)
    if not flat and spec["kind"] == "glass":
        return mat, None, glass_output(nt, spec)
    kind, opacity = shader_output(nt, color, spec, flat)
    return mat, range_node, opacity


def metal_output(nt, spec):
    """측정 굴절률(n, k: 빨강 650 · 초록 550 · 파랑 450 nm)로 물리 도체. 불투명도는 투명과 섞어서."""
    nodes, links = nt.nodes, nt.links
    out = nodes.new("ShaderNodeOutputMaterial")
    metal = nodes.new("ShaderNodeBsdfMetallic")
    metal.fresnel_type = "PHYSICAL_CONDUCTOR"
    metal.inputs["IOR"].default_value = spec["n"]
    metal.inputs["Extinction"].default_value = spec["k"]
    metal.inputs["Roughness"].default_value = max(0.05, float(spec.get("roughness", 0.25)))
    transparent = nodes.new("ShaderNodeBsdfTransparent")
    mix = nodes.new("ShaderNodeMixShader")
    mix.inputs[0].default_value = 1.0
    links.new(transparent.outputs[0], mix.inputs[1])
    links.new(metal.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])
    return mix.inputs[0]


def glass_output(nt, spec):
    """유리(실리카): 투과 1, 굴절률 spec['ior']."""
    nodes, links = nt.nodes, nt.links
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (*srgb_to_linear(spec["color"]).tolist(), 1.0)
    bsdf.inputs["Transmission Weight"].default_value = 1.0
    bsdf.inputs["IOR"].default_value = float(spec["ior"])
    bsdf.inputs["Roughness"].default_value = float(spec.get("roughness", 0.03))
    links.new(bsdf.outputs[0], out.inputs["Surface"])
    return bsdf.inputs["Alpha"]


def available_gpus():
    """Cycles 가 보는 GPU: {"OPTIX": [이름…], "CUDA": [이름…], …} (CPU 는 빼고)."""
    return blender_lib.list_gpus(bpy.context.preferences.addons["cycles"].preferences)


def use_device(kind):
    """고른 종류의 GPU 만 켠다(CPU 를 같이 켜면 오히려 느려질 수 있다)."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = kind
    prefs.refresh_devices()
    for d in prefs.devices:
        d.use = d.type == kind


def eevee_engine_id():
    """Blender 판마다 다른 Eevee 이름(4.2 ~ 4.5: BLENDER_EEVEE_NEXT, 그 밖: BLENDER_EEVEE)."""
    items = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    for name in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        if name in items:
            return name
    raise RuntimeError("Eevee is not available in this Blender")


def setup_render(scene, settings, frames_dir, device_request):
    """렌더 설정: 엔진(Cycles · Eevee) · 장치 · 표본 · 해상도 · 색 관리 · 출력 형식. 쓴 장치를 SVS_DEVICE 줄로 알린다."""
    render = scene.render
    engine = settings.get("engine", "cycles")
    if engine == "eevee":
        render.engine = eevee_engine_id()
        scene.eevee.taa_render_samples = int(settings["samples"])
        print(blender_lib.device_line("GPU_OPENGL", [], render.engine), flush=True)
    else:
        render.engine = "CYCLES"
        kind, names = blender_lib.choose_device(device_request, available_gpus())
        if kind == "CPU":
            scene.cycles.device = "CPU"
        else:
            use_device(kind)
            scene.cycles.device = "GPU"
        scene.cycles.samples = int(settings["samples"])
        scene.cycles.use_denoising = bool(settings.get("denoise"))
        scene.cycles.filter_width = FILTER_WIDTH[settings["anti_aliasing"]]
        profile = settings.get("profile", "custom")
        scene.cycles.use_adaptive_sampling = True  # 잡음이 기준보다 작아진 픽셀은 일찍 멈춤(표본 수는 최대값)
        scene.cycles.adaptive_threshold = ADAPTIVE[profile]
        scene.cycles.adaptive_min_samples = 0
        scene.cycles.blur_glossy = 0.5  # 반사의 반사에서 생기는 밝은 점(파이어플라이) 줄이기, 모양 · 색은 그대로
        scene.cycles.use_light_tree = True
        render.use_persistent_data = True  # 프레임마다 장면 · BVH 를 다시 만들지 않음(애니메이션이 빨라짐)
        if scene.cycles.use_denoising:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
            scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
            scene.cycles.denoising_prefilter = "ACCURATE"
            try:
                scene.cycles.denoising_use_gpu = kind != "CPU"
            except AttributeError:
                pass
        if settings.get("look") == "cinematic":
            # 실리카 유리 안쪽 금속이 보이려면 투과 · 반사가 여러 번 튀어야 한다(기본 12 → 16, 투과 12)
            scene.cycles.max_bounces = 16
            scene.cycles.transmission_bounces = 12
            scene.cycles.glossy_bounces = 8
            scene.cycles.transparent_max_bounces = 16
            scene.cycles.caustics_reflective = False
            scene.cycles.caustics_refractive = False
        print(blender_lib.device_line(kind, names, "CYCLES"), flush=True)
    render.resolution_x = int(settings["width"])
    render.resolution_y = int(settings["height"])
    render.resolution_percentage = 100
    render.film_transparent = bool(settings.get("transparent")) and settings["output"] != "mp4"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    if settings.get("look") in ("cinematic", "studio"):
        scene.view_settings.view_transform = "AgX"
        for name in (("AgX - Medium High Contrast", "Medium High Contrast") if settings.get("look") == "cinematic" else ("AgX - Base Contrast", "None")):
            try:
                scene.view_settings.look = name
                break
            except TypeError:
                continue
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.display_settings.display_device = "sRGB"
    image = render.image_settings
    if settings["output"] == "tiff":
        image.file_format = "TIFF"
        image.color_depth = "16"
        image.tiff_codec = "DEFLATE"
    else:
        image.file_format = "PNG"
        image.color_depth = "8"
        image.compression = 15
    image.color_mode = "RGBA" if render.film_transparent else "RGB"
    render.use_file_extension = True


def setup_world(scene, pkg):
    """배경색(카메라에 보이는 색)과 주변광(물체를 비추는 빛)을 나눈다."""
    world = bpy.data.worlds.new("svs_world")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    nodes, links = nt.nodes, nt.links
    out = nodes.new("ShaderNodeOutputWorld")
    path = nodes.new("ShaderNodeLightPath")
    background = nodes.new("ShaderNodeBackground")
    background.inputs["Color"].default_value = (*srgb_to_linear(pkg["background"]).tolist(), 1.0)
    background.inputs["Strength"].default_value = 1.0
    ambient = nodes.new("ShaderNodeBackground")
    amb = pkg["lights"].get("ambient")
    if amb:
        coord = nodes.new("ShaderNodeTexCoord")
        dot = nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        dot.inputs[1].default_value = pkg["up"]
        links.new(coord.outputs["Generated"], dot.inputs[0])
        to01 = nodes.new("ShaderNodeMapRange")
        to01.inputs["From Min"].default_value = -1.0
        to01.inputs["From Max"].default_value = 1.0
        links.new(dot.outputs["Value"], to01.inputs["Value"])
        sky = nodes.new("ShaderNodeMix")
        sky.data_type = "RGBA"
        links.new(to01.outputs["Result"], sky.inputs[0])
        sky.inputs[6].default_value = (*srgb_to_linear(amb["ground"]).tolist(), 1.0)
        sky.inputs[7].default_value = (*srgb_to_linear(amb["color"]).tolist(), 1.0)
        links.new(sky.outputs[2], ambient.inputs["Color"])
        ambient.inputs["Strength"].default_value = amb["intensity"] * AMBIENT_SCALE
    else:
        ambient.inputs["Strength"].default_value = 0.0
    mix = nodes.new("ShaderNodeMixShader")
    links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
    links.new(ambient.outputs[0], mix.inputs[1])
    links.new(background.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])


def setup_suns(scene, pkg, shadows):
    """방향광 → 해(Sun). 방향 = 빛이 나아가는 쪽."""
    for i, sun in enumerate(pkg["lights"]["suns"]):
        data = bpy.data.lights.new(f"sun_{i}", type="SUN")
        data.energy = float(sun["intensity"])
        data.color = srgb_to_linear(sun["color"]).tolist()
        data.angle = SHADOW_ANGLE[shadows]
        try:
            data.use_shadow = shadows != "none"
        except AttributeError:
            data.cycles.cast_shadow = shadows != "none"
        obj = bpy.data.objects.new(f"sun_{i}", data)
        scene.collection.objects.link(obj)
        obj.rotation_euler = Vector(sun["direction"]).to_track_quat("-Z", "Y").to_euler()


CINE_BG_TOP = "#123e74"
CINE_BG_BOTTOM = "#02060e"
CINE_KEY = "#ffd2a1"
CINE_RIM = "#5aa8ff"
CINE_HAZE = "#16457a"
BOKEH_COLORS = ("#4aa3ff", "#7fd3ff", "#4aa3ff", "#ffb35a", "#a07cff")
# 연출 틀. 모양 · 재질 값은 어느 틀에서도 같고, 배경 · 조명 · 장식만 다르다.
LOOKS = {
    "cinematic": {"bg_bottom": CINE_BG_BOTTOM, "bg_top": CINE_BG_TOP, "bg_strength": 5.0, "env": 0.9, "key": CINE_KEY, "rim": CINE_RIM,
                  "fill": "#7fa6ff", "rim_scale": 1.0, "floor": True, "bokeh": 45, "haze": 0.35, "bloom": True, "vignette": 0.6, "dof": True},
    "studio": {"bg_bottom": "#0a0c10", "bg_top": "#2b3038", "bg_strength": 1.0, "env": 1.3, "key": "#fff3e6", "rim": "#e4ecff",
               "fill": "#ffffff", "rim_scale": 0.3, "floor": False, "bokeh": 0, "haze": 0.0, "bloom": False, "vignette": 0.25, "dof": False},
    "bright": {"bg_bottom": "#dfe5ec", "bg_top": "#fbfcfd", "bg_strength": 1.0, "env": 1.15, "key": "#ffffff", "rim": "#ffffff",
               "fill": "#ffffff", "rim_scale": 0.15, "floor": False, "bokeh": 0, "haze": 0.0, "bloom": False, "vignette": 0.0, "dof": False,
               "cards": 0.4},  # 반사판을 약하게: 팔면체 · 구처럼 넓은 평면이 위 반사판을 그대로 비춰 하얗게 날아감(12-08)
}
# 다큐 틀(2026-12-08 사용자: 지식채널e 처럼 까만 배경에 주인공만 빛으로 드러나게, 영상마다 다르게): 넷 다 검정에 가까운 바탕이고
# 빛의 색 · 세기 · 윤곽광만 다르다. 바닥 · 빛 알갱이 · 안개 · 번짐 · 먼지 · 빛 훑기 없음(calm). 모양 · 재질 값은 같다.
_DOC = {"bg_strength": 1.0, "env": 0.9, "fill": "#ffffff", "rim_scale": 0.2, "floor": False, "bokeh": 0, "haze": 0.0, "bloom": False,
        "vignette": 0.32, "dof": True, "calm": True}
LOOKS.update({
    "doc_ink": {**_DOC, "bg_bottom": "#040405", "bg_top": "#16181b", "key": "#fff1e0", "rim": "#dfe6f0"},
    "doc_slate": {**_DOC, "bg_bottom": "#03060a", "bg_top": "#121c27", "key": "#f6f1ea", "rim": "#bcd6f2"},
    "doc_ember": {**_DOC, "bg_bottom": "#060302", "bg_top": "#1b110b", "key": "#ffd9a8", "rim": "#ffb27a", "rim_scale": 0.26},
    "doc_moon": {**_DOC, "bg_bottom": "#000000", "bg_top": "#0b0c10", "env": 0.7, "key": "#eef4ff", "rim": "#ffffff", "vignette": 0.4},
})
DUST_COLORS = ("#9fd4ff", "#ffe2b8", "#cfe3ff")


def area_light(scene, name, color, energy, size, location, target):
    data = bpy.data.lights.new(name, type="AREA")
    data.shape = "DISK"
    data.size = size
    data.energy = energy
    data.color = srgb_to_linear(hex_rgb(color)).tolist()
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    obj.visible_camera = False
    return obj


def setup_cinematic(scene, pkg, camera, look="cinematic"):
    """연출(보기용, 데이터 아님): 배경 그라데이션 + 스튜디오 반사, 주광 · 윤곽광 · 보조광, (시네마틱만) 광택 바닥 · 초점 밖 빛 알갱이 ·
    안개 · 빛 번짐. 틀은 LOOKS(cinematic · studio · bright). 과학 구조의 모양 · 재질 값은 바꾸지 않는다.

    돌려주는 것: 프레임마다 움직일 것 {"key": 주광, "center", "dust": [(물체, 처음 자리, 속도)]}.
    """
    L = LOOKS[look]
    effects = {} if L.get("calm") else (pkg.get("effects") or {})  # 다큐 틀은 먼지 · 빛 훑기를 켜지 않는다
    bounds = pkg.get("bounds") or {"center": [0.0, 0.0, 0.0], "radius": 1.0, "min": [-1.0, -1.0, -1.0]}
    c = Vector(bounds["center"])
    r = max(float(bounds["radius"]), 1e-6)
    up = Vector(pkg["up"])
    cam0 = pkg["frames"][0]["camera"]
    view = (Vector(cam0["position"]) - c)
    view = view.normalized() if view.length > 0 else Vector((0.0, 0.0, 1.0))
    # 연출 조명 · 반사판은 과학 물체만 비춘다(빛 연결). 바닥에 조명 원판이 비쳐 화면 양옆에 큰 하얀 덩어리가 생겼다.
    receivers = bpy.data.collections.new("svs_receivers")
    for item in list(scene.objects):
        if item.type == "MESH":
            receivers.objects.link(item)
    side = view.cross(up).normalized() if view.cross(up).length > 1e-9 else Vector((1.0, 0.0, 0.0))

    # 세계: 카메라에는 그라데이션, 반사 · 조명에는 Blender 내장 스튜디오 HDRI
    world = bpy.data.worlds.new("svs_cinematic")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    nodes, links = nt.nodes, nt.links
    out = nodes.new("ShaderNodeOutputWorld")
    path = nodes.new("ShaderNodeLightPath")
    coord = nodes.new("ShaderNodeTexCoord")
    dot = nodes.new("ShaderNodeVectorMath")
    dot.operation = "DOT_PRODUCT"
    dot.inputs[1].default_value = pkg["up"]
    links.new(coord.outputs["Window"], dot.inputs[0])
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coord.outputs["Window"], sep.inputs[0])
    ramp = nodes.new("ShaderNodeMix")
    ramp.data_type = "RGBA"
    links.new(sep.outputs["Y"], ramp.inputs[0])
    ramp.inputs[6].default_value = (*srgb_to_linear(hex_rgb(L["bg_bottom"])).tolist(), 1.0)
    ramp.inputs[7].default_value = (*srgb_to_linear(hex_rgb(L["bg_top"])).tolist(), 1.0)
    bg_cam = nodes.new("ShaderNodeBackground")
    bg_cam.inputs["Strength"].default_value = L["bg_strength"]
    links.new(ramp.outputs[2], bg_cam.inputs["Color"])
    env = nodes.new("ShaderNodeTexEnvironment")
    hdri = os.path.join(bpy.utils.system_resource("DATAFILES"), "studiolights", "world", "studio.exr")
    try:
        env.image = bpy.data.images.load(hdri)
    except RuntimeError:
        env.image = None
    bg_env = nodes.new("ShaderNodeBackground")
    bg_env.inputs["Strength"].default_value = L["env"]
    if env.image is not None:
        links.new(env.outputs["Color"], bg_env.inputs["Color"])
    mix = nodes.new("ShaderNodeMixShader")
    links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
    links.new(bg_env.outputs[0], mix.inputs[1])
    links.new(bg_cam.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])
    world.mist_settings.start = (Vector(cam0["position"]) - c).length * 0.7
    world.mist_settings.depth = r * 8
    world.mist_settings.falloff = "QUADRATIC"

    # 조명: 넓은 따뜻한 주광, 뒤쪽 양옆 푸른 윤곽광 2개, 약한 보조광. 세기는 거리 제곱에 맞춤.
    d = 4 * r
    k = d * d
    soft = 1.0 if look == "cinematic" else 1.8  # 스튜디오 · 밝은 틀은 큰 부드러운 빛(그림자가 약하고 색이 정확)
    key = area_light(scene, "svs_key", L["key"], 14.0 * k, 1.6 * r * soft, c + (view * 0.7 - side * 0.8 + up * 1.0).normalized() * d, c)
    for light in (
        key,
        area_light(scene, "svs_top", "#ffffff", 6.0 * k, 2.5 * r * soft, c + (up * 1.0 + view * 0.2).normalized() * d, c),
        area_light(scene, "svs_rim_l", L["rim"], 60.0 * k * L["rim_scale"], 0.9 * r * soft, c + (-view * 1.0 - side * 0.8 + up * 0.45).normalized() * d, c),
        area_light(scene, "svs_rim_r", L["rim"], 50.0 * k * L["rim_scale"], 0.9 * r * soft, c + (-view * 1.0 + side * 0.9 + up * 0.25).normalized() * d, c),
        area_light(scene, "svs_fill", L["fill"], (1.5 if look == "cinematic" else 5.0) * k, 3.0 * r, c + (view * 0.9 + side * 0.8 - up * 0.1).normalized() * d, c),
    ):
        light.light_linking.receiver_collection = receivers

    # 반사판(카메라에는 안 보임): 금속 면이 비출 넓고 부드러운 빛 — 제품 촬영과 같은 방식
    cam_dir = (Vector(cam0["position"]) - c).normalized()
    for name, offset, w, h, strength, tint in (
        ("svs_card_back", cam_dir * 2.2 * r + up * 0.6 * r, 2.6 * r, 1.4 * r, 4.0, "#dfe9ff"),
        ("svs_card_top", up * 2.4 * r + cam_dir * 0.4 * r, 3.0 * r, 2.0 * r, 3.0, "#ffffff"),
        ("svs_card_side", -side * 2.3 * r + cam_dir * 0.8 * r, 1.0 * r, 2.2 * r, 2.5, "#bcd4ff"),
    ):
        center = c + offset
        normal = (c - center).normalized()
        u = normal.cross(up).normalized() if normal.cross(up).length > 1e-6 else side
        v = u.cross(normal).normalized()
        corners = [center + u * w * sx + v * h * sy for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        card_mesh = make_mesh(name, np.asarray([list(q) for q in corners]), np.asarray([[0, 2, 1], [0, 3, 2]]))
        card_mat = bpy.data.materials.new(name + "_mat")
        card_mat.use_nodes = True
        ctree = card_mat.node_tree
        ctree.nodes.clear()
        emit = ctree.nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = (*srgb_to_linear(hex_rgb(tint)).tolist(), 1.0)
        emit.inputs["Strength"].default_value = strength * L.get("cards", 1.0)
        o = ctree.nodes.new("ShaderNodeOutputMaterial")
        ctree.links.new(emit.outputs[0], o.inputs["Surface"])
        card_mesh.materials.append(card_mat)
        card = bpy.data.objects.new(name, card_mesh)
        scene.collection.objects.link(card)
        card.visible_camera = False
        card.visible_shadow = False
        card.light_linking.receiver_collection = receivers

    # 광택 바닥(위쪽 축 기준 장면 아래) — 시네마틱만
    floor_h = Vector(bounds["min"]).dot(up) - 0.04 * r  # 물체마다 반지름으로 잡은 최저점(회전해도 안 뚫음)
    if L["floor"] and effects.get("floor", True):  # 사용자가 바닥을 끌 수 있음
        _floor(scene, c, r, up, side, floor_h)
    _bokeh(scene, pkg, cam0, up, r, L["bokeh"])
    dust = _dust(scene, c, r, int(effects.get("dust_count", 0)) if effects.get("dust") else 0)
    _finish_cinematic(scene, camera, L, r)
    return {"key": key, "center": c, "up": up, "dust": dust, "radius": r, "calm": bool(L.get("calm"))}


def _floor(scene, c, r, up, side, floor_h):
    """광택 바닥: 가운데는 광택, 멀어질수록 투명해져 배경으로 이어짐."""
    size = 10 * r
    verts = []
    a1 = side * size
    a2 = up.cross(side).normalized() * size  # 바닥은 위쪽 축에 수직(옆 방향 × 앞뒤 방향)
    base = c - up * (c.dot(up) - floor_h)
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        verts.append(base + a1 * sx + a2 * sy)
    floor_mesh = make_mesh("svs_floor", np.asarray([list(v) for v in verts]), np.asarray([[0, 1, 2], [0, 2, 3]]))
    floor_mat = bpy.data.materials.new("svs_floor_mat")
    floor_mat.use_nodes = True
    ftree = floor_mat.node_tree
    p = ftree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*srgb_to_linear(hex_rgb("#05080e")).tolist(), 1.0)
    p.inputs["Roughness"].default_value = 0.18
    p.inputs["Specular IOR Level"].default_value = 0.6
    fout = ftree.nodes["Material Output"]
    geo = ftree.nodes.new("ShaderNodeNewGeometry")
    dist = ftree.nodes.new("ShaderNodeVectorMath")
    dist.operation = "DISTANCE"
    dist.inputs[1].default_value = list(base)
    ftree.links.new(geo.outputs["Position"], dist.inputs[0])
    fade = ftree.nodes.new("ShaderNodeMapRange")
    fade.inputs["From Min"].default_value = 2.5 * r
    fade.inputs["From Max"].default_value = 9.0 * r
    fade.inputs["To Min"].default_value = 1.0
    fade.inputs["To Max"].default_value = 0.0
    ftree.links.new(dist.outputs["Value"], fade.inputs["Value"])
    clear = ftree.nodes.new("ShaderNodeBsdfTransparent")
    fmix = ftree.nodes.new("ShaderNodeMixShader")
    ftree.links.new(fade.outputs["Result"], fmix.inputs[0])
    ftree.links.new(clear.outputs[0], fmix.inputs[1])
    ftree.links.new(p.outputs[0], fmix.inputs[2])
    ftree.links.new(fmix.outputs[0], fout.inputs["Surface"])
    floor_mesh.materials.append(floor_mat)
    floor = bpy.data.objects.new("svs_floor", floor_mesh)
    scene.collection.objects.link(floor)


def _bokeh(scene, pkg, cam0, up, r, count):
    """초점 밖 빛 알갱이(장식): 카메라에 보이는 범위 안, 초점보다 뒤쪽 깊이에 무작위. 같은 씨앗 → 프레임마다 같은 자리."""
    if count <= 0:
        return
    rng = np.random.default_rng(7)
    cam_pos = Vector(cam0["position"])
    forward = (Vector(cam0["target"]) - cam_pos).normalized()
    right = forward.cross(up).normalized()
    true_up = right.cross(forward).normalized()
    focus = (Vector(cam0["target"]) - cam_pos).length
    tan_half = math.tan(math.radians(cam0["fov"]) / 2)
    aspect = float(pkg["settings"]["width"]) / float(pkg["settings"]["height"])
    for i in range(count):
        depth = focus + r * rng.uniform(1.5, 7.0)
        half_h = depth * tan_half * 1.15
        pos = cam_pos + forward * depth + right * (rng.uniform(-1, 1) * half_h * aspect) + true_up * (rng.uniform(-0.6, 1) * half_h)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r * rng.uniform(0.012, 0.035), location=pos, segments=12, ring_count=8)
        dot_obj = bpy.context.active_object
        dot_obj.name = f"svs_bokeh_{i}"
        mat = bpy.data.materials.new(f"svs_bokeh_mat_{i}")
        mat.use_nodes = True
        ntm = mat.node_tree
        ntm.nodes.clear()
        emit = ntm.nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = (*srgb_to_linear(hex_rgb(BOKEH_COLORS[i % len(BOKEH_COLORS)])).tolist(), 1.0)
        emit.inputs["Strength"].default_value = float(rng.uniform(6.0, 20.0))
        o = ntm.nodes.new("ShaderNodeOutputMaterial")
        ntm.links.new(emit.outputs[0], o.inputs["Surface"])
        dot_obj.data.materials.append(mat)
        dot_obj.visible_shadow = False


def _dust(scene, c, r, count):
    """떠다니는 먼지 입자(장식, 시네마틱 효과): 물체 둘레 껍질 공간에 작은 빛 알갱이. 프레임마다 천천히 흐른다(update_effects)."""
    out = []
    if count <= 0:
        return out
    rng = np.random.default_rng(11)
    for i in range(count):
        direction = Vector(rng.normal(size=3)).normalized()
        pos = c + direction * r * rng.uniform(1.15, 3.2)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r * rng.uniform(0.004, 0.011), location=pos, segments=8, ring_count=6)
        obj = bpy.context.active_object
        obj.name = f"svs_dust_{i}"
        mat = bpy.data.materials.new(f"svs_dust_mat_{i}")
        mat.use_nodes = True
        ntm = mat.node_tree
        ntm.nodes.clear()
        emit = ntm.nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = (*srgb_to_linear(hex_rgb(DUST_COLORS[i % len(DUST_COLORS)])).tolist(), 1.0)
        emit.inputs["Strength"].default_value = float(rng.uniform(3.0, 9.0))
        o = ntm.nodes.new("ShaderNodeOutputMaterial")
        ntm.links.new(emit.outputs[0], o.inputs["Surface"])
        obj.data.materials.append(mat)
        obj.visible_shadow = False
        velocity = Vector(rng.normal(size=3)) * r * 0.025
        out.append((obj, pos.copy(), velocity, float(rng.uniform(0, 6.28))))
    return out


def update_effects(rig, frame, pkg):
    """프레임마다: 먼지 흐름, 주광이 천천히 돌기(light_sweep). rig 은 setup_cinematic 이 돌려준 것."""
    if not rig:
        return
    t = float(frame.get("time", 0.0))
    for obj, start, velocity, phase in rig["dust"]:
        wobble = Vector((math.sin(t * 0.7 + phase), math.cos(t * 0.5 + phase), math.sin(t * 0.3 + phase * 2))) * rig["radius"] * 0.02
        obj.location = start + velocity * t + wobble
    effects = {} if rig.get("calm") else (pkg.get("effects") or {})
    if effects.get("light_sweep") and rig.get("key") is not None:
        if "key_start" not in rig:
            rig["key_start"] = rig["key"].location.copy()
        duration = max(float(pkg.get("duration") or 1.0), 1e-6)
        angle = math.radians(float(effects.get("sweep_degrees", 40.0))) * (t / duration - 0.5)
        rot = Matrix.Rotation(angle, 3, rig["up"])
        rig["key"].location = rig["center"] + rot @ (rig["key_start"] - rig["center"])
        rig["key"].rotation_euler = (rig["center"] - rig["key"].location).to_track_quat("-Z", "Y").to_euler()


def _finish_cinematic(scene, camera, L, r):
    """파이어플라이 줄이기 · 피사계 심도 · 합성(안개 · 빛 번짐 · 주변 어둡게)."""
    scene.cycles.sample_clamp_indirect = 8.0  # 틈 안 반사로 생기는 밝은 점(파이어플라이) 줄이기
    # 피사계 심도: 카메라 목표에 초점(프레임마다 update_focus)
    cam = camera.data
    cam.dof.use_dof = L["dof"]

    # 합성: 안개(미스트) · 빛 번짐 · 주변 어둡게
    scene.view_layers[0].use_pass_mist = True
    scene.use_nodes = True
    ct = scene.node_tree
    ct.nodes.clear()
    rl = ct.nodes.new("CompositorNodeRLayers")
    comp = ct.nodes.new("CompositorNodeComposite")
    haze = ct.nodes.new("CompositorNodeMixRGB")
    haze.blend_type = "MIX"
    haze_amount = ct.nodes.new("CompositorNodeMath")
    haze_amount.operation = "MULTIPLY"
    haze_amount.inputs[1].default_value = L["haze"]
    ct.links.new(rl.outputs["Mist"], haze_amount.inputs[0])
    ct.links.new(haze_amount.outputs[0], haze.inputs[0])
    ct.links.new(rl.outputs["Image"], haze.inputs[1])
    haze.inputs[2].default_value = (*srgb_to_linear(hex_rgb(CINE_HAZE)).tolist(), 1.0)
    glare = ct.nodes.new("CompositorNodeGlare")
    glare.glare_type = "BLOOM"
    try:
        glare.threshold = 1.2
        glare.mix = -0.8
    except AttributeError:
        pass
    if L["bloom"]:
        ct.links.new(haze.outputs[0], glare.inputs["Image"])
    else:
        glare.mute = True
        ct.links.new(haze.outputs[0], glare.inputs["Image"])
    mask = ct.nodes.new("CompositorNodeEllipseMask")
    mask.width, mask.height = 0.95, 0.95
    blur = ct.nodes.new("CompositorNodeBlur")
    blur.size_x = blur.size_y = 200
    blur.use_relative = False
    ct.links.new(mask.outputs[0], blur.inputs[0])
    vign = ct.nodes.new("CompositorNodeMixRGB")
    vign.blend_type = "MULTIPLY"
    vign.inputs[0].default_value = L["vignette"]
    ct.links.new(glare.outputs[0], vign.inputs[1])
    ct.links.new(blur.outputs[0], vign.inputs[2])
    ct.links.new(vign.outputs[0], comp.inputs["Image"])


def setup_growth(scene, pkg, empties, pieces):
    """자라나기 키가 있는 물체: 원점 중심 구(반지름 1, 프레임마다 크기 = 반지름)와 교집합(Boolean INTERSECT)만 그린다.

    최종 모양 메시는 그대로 두고 보이는 부분만 정한다 → 주형 안에서 씨앗부터 차오르는 성장. 구는 렌더에 안 보인다.
    """
    wanted = {oid for frame in pkg["frames"] for oid, state in frame["objects"].items() if state.get("grow") is not None}
    growers = {}
    for object_id in sorted(wanted):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, segments=96, ring_count=48)
        sphere = bpy.context.active_object
        sphere.name = f"svs_grow_{object_id}"
        sphere.parent = empties[object_id]
        sphere.location = (0.0, 0.0, 0.0)
        sphere.hide_render = True
        sphere.display_type = "WIRE"
        mods = []
        for piece, obj, _range, _opacity in pieces:
            if piece["object"] != object_id:
                continue
            mod = obj.modifiers.new("svs_grow", "BOOLEAN")
            mod.operation = "INTERSECT"
            mod.solver = "EXACT"
            mod.object = sphere
            mods.append((obj, mod))
        growers[object_id] = (sphere, mods)
    return growers


def update_focus(camera, cam_frame):
    """프레임마다 초점 = 카메라 → 목표 거리, 조리개 = f / (그 거리에서 화면 높이의 2.5 %)."""
    data = camera.data
    if not data.dof.use_dof:
        return
    distance = (Vector(cam_frame["position"]) - Vector(cam_frame["target"])).length or 1.0
    data.dof.focus_distance = distance
    height = 2 * distance * math.tan(math.radians(cam_frame["fov"]) / 2)
    aperture = 0.025 * height
    focal = data.lens / 1000.0
    data.dof.aperture_fstop = max(focal / aperture, 1e-4)


def look_at(position, target, up):
    """카메라 행렬: −Z 가 목표를 보고 +Y 가 위."""
    p, t = Vector(position), Vector(target)
    forward = (t - p).normalized()
    up_v = Vector(up)
    right = forward.cross(up_v)
    if right.length < 1e-9:
        right = forward.cross(Vector((1.0, 0.0, 0.0)) if abs(forward.x) < 0.9 else Vector((0.0, 1.0, 0.0)))
    right.normalize()
    true_up = right.cross(forward)
    rot = Matrix((right, true_up, -forward)).transposed()
    return Matrix.Translation(p) @ rot.to_4x4()


def parse_args():
    parser = argparse.ArgumentParser(prog="blender_script.py")
    parser.add_argument("package_dir", type=Path)
    parser.add_argument("frames_dir", type=Path)
    parser.add_argument("--start", type=int, default=None)
    parser.add_argument("--end", type=int, default=None)
    parser.add_argument("--device", default=None, choices=["auto", "cpu", "cuda", "optix"])
    parser.add_argument("--skip-existing", action="store_true")
    return parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])


def main():
    args = parse_args()
    package_dir, frames_dir = args.package_dir, args.frames_dir
    frames_dir.mkdir(parents=True, exist_ok=True)
    pkg = json.loads((package_dir / "package.json").read_text(encoding="utf-8"))
    settings = pkg["settings"]
    flat = settings["shading"] == "flat"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    try:
        setup_render(scene, settings, frames_dir, args.device or settings.get("device", "auto"))
    except blender_lib.DeviceUnavailable as exc:
        print(f"SVS_DEVICE_UNAVAILABLE {exc}", flush=True)
        sys.exit(3)
    look = settings.get("look", "scientific")
    cinematic = look in LOOKS and not flat
    if not cinematic:
        setup_world(scene, pkg)
        if not flat:
            setup_suns(scene, pkg, settings["shadows"])

    empties = {}
    for item in pkg["objects"]:
        empty = bpy.data.objects.new(f"obj_{item['id']}", None)
        empty.rotation_mode = "ZYX"
        scene.collection.objects.link(empty)
        empties[item["id"]] = empty
    for item in pkg["objects"]:
        if item["parent"]:
            empties[item["id"]].parent = empties[item["parent"]]

    pieces = []
    for piece in pkg["pieces"]:
        with np.load(package_dir / piece["file"]) as data:
            mesh = make_mesh(piece["file"], data["positions"], data["faces"])
            if "values" in data:
                for name, array in (("svs_value", data["values"]), ("svs_nan", data["nan"])):
                    attr = mesh.attributes.new(name, "FLOAT", piece["domain"])
                    attr.data.foreach_set("value", np.ascontiguousarray(array, dtype=np.float32))
            if "colors" in data:
                rgba = np.ones((len(data["colors"]), 4), dtype=np.float32)
                rgba[:, :3] = srgb_to_linear(data["colors"])
                attr = mesh.color_attributes.new("svs_color", "FLOAT_COLOR", "POINT")
                attr.data.foreach_set("color", rgba.ravel())
        mat, range_node, opacity = material_for(f"mat_{piece['file']}", piece["material"], flat)
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(piece["file"], mesh)
        scene.collection.objects.link(obj)
        obj.parent = empties[piece["object"]]
        obj.location = piece["origin"]
        pieces.append((piece, obj, range_node, opacity))

    growers = setup_growth(scene, pkg, empties, pieces)

    swarms = []
    for item in pkg.get("particles", []):
        with np.load(package_dir / item["file"]) as data:
            frames = np.asarray(data["frames"], dtype=np.float32)
            template = np.asarray(data["template"], dtype=np.float32)
            faces = np.asarray(data["faces"], dtype=np.int32)
        count = frames.shape[1]
        all_faces = (faces[None, :, :] + (np.arange(count) * len(template))[:, None, None]).reshape(-1, 3)
        verts = (frames[0][:, None, :] + template[None, :, :]).reshape(-1, 3)
        mesh = make_mesh(item["file"], verts, all_faces)
        mat, _, opacity = material_for(f"mat_{item['file']}", {"kind": "solid", "color": item["color"], "roughness": 0.4}, flat)
        mesh.materials.append(mat)
        obj = bpy.data.objects.new(item["file"], mesh)
        scene.collection.objects.link(obj)
        obj.parent = empties[item["object"]]
        obj.location = item["origin"]
        swarms.append((item, obj, frames, template))

    cam_data = bpy.data.cameras.new("svs_camera")
    cam_data.sensor_fit = "VERTICAL"
    ortho = settings.get("projection") == "orthographic"
    if ortho:
        cam_data.type = "ORTHO"
    camera = bpy.data.objects.new("svs_camera", cam_data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    rig = setup_cinematic(scene, pkg, camera, look) if cinematic else None

    indices = blender_lib.frame_range(len(pkg["frames"]), args.start, args.end)
    done = 0
    for index in indices:
        frame = pkg["frames"][index]
        if args.skip_existing and blender_lib.frame_done(frames_dir, index):
            done += 1
            print(f"SVS_SKIP {index}", flush=True)
            continue
        cam = frame["camera"]
        camera.matrix_world = look_at(cam["position"], cam["target"], pkg["up"])
        cam_data.angle_y = math.radians(cam["fov"])
        update_focus(camera, cam)
        update_effects(rig, frame, pkg)
        distance = (Vector(cam["position"]) - Vector(cam["target"])).length or 1.0
        if ortho:
            cam_data.ortho_scale = 2 * distance * math.tan(math.radians(cam["fov"]) / 2)
        cam_data.clip_start = max(distance / 1000, 1e-6)
        cam_data.clip_end = distance * 1000
        states = frame["objects"]
        for object_id, empty in empties.items():
            state = states[object_id]
            empty.location = state["position"]
            empty.rotation_euler = [math.radians(a) for a in state["rotation"]]
            empty.scale = state["scale"]
        for piece, obj, range_node, opacity in pieces:
            state = states[piece["object"]]
            shown = state["visible"] and (piece["step"] is None or piece["step"] == state.get("step", 0))
            obj.hide_render = not shown
            opacity.default_value = float(state["opacity"]) * float(piece.get("opacity_scale", 1.0))
            if range_node is not None:
                lo, hi = state.get("range") or (0.0, 1.0)
                if hi <= lo:
                    lo, hi = lo - 1.0, lo + 1.0
                range_node.inputs["From Min"].default_value = lo
                range_node.inputs["From Max"].default_value = hi
        for object_id, (sphere, mods) in growers.items():
            radius = states[object_id].get("grow")
            for piece_obj, mod in mods:
                mod.show_render = radius is not None
                if radius is not None and radius <= 1e-6:
                    piece_obj.hide_render = True
            if radius is not None and radius > 1e-6:
                sphere.scale = (radius, radius, radius)
        for item, obj, frames, template in swarms:
            verts = (frames[index][:, None, :] + template[None, :, :]).reshape(-1)
            obj.data.vertices.foreach_set("co", np.ascontiguousarray(verts, dtype=np.float32))
            obj.data.update()
            obj.hide_render = not states[item["object"]]["visible"]
        stem = blender_lib.FRAME_PATTERN.format(index=index)
        scene.render.filepath = str(frames_dir / f"tmp_{stem}")
        start = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        seconds = time.perf_counter() - start
        for written in frames_dir.glob(f"tmp_{stem}.*"):
            os.replace(written, frames_dir / f"{stem}{written.suffix}")
        done += 1
        print(blender_lib.frame_line(done, len(indices), index, seconds), flush=True)


try:
    main()
except Exception:
    print("SVS_ERROR " + traceback.format_exc().replace("\n", " | ")[-1500:], flush=True)
    sys.exit(1)
