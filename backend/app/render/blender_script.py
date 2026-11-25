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


def srgb_to_linear(c):
    """sRGB 0~1 → 장면 선형 값."""
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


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
    kind, opacity = shader_output(nt, color, spec, flat)
    return mat, range_node, opacity


def available_gpus():
    """Cycles 가 보는 GPU: {"OPTIX": [이름…], "CUDA": [이름…]} (CPU 는 빼고)."""
    prefs = bpy.context.preferences.addons["cycles"].preferences
    found = {}
    for kind in blender_lib.GPU_ORDER:
        try:
            prefs.compute_device_type = kind
            prefs.refresh_devices()
        except (TypeError, RuntimeError):
            continue
        found[kind] = [d.name for d in prefs.devices if d.type == kind]
    prefs.compute_device_type = "NONE"
    return found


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
        print(blender_lib.device_line(kind, names, "CYCLES"), flush=True)
    render.resolution_x = int(settings["width"])
    render.resolution_y = int(settings["height"])
    render.resolution_percentage = 100
    render.film_transparent = bool(settings.get("transparent")) and settings["output"] != "mp4"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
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
