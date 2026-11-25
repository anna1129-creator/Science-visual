"""Blender 안에서 GPU 를 찾아 한 줄로 알린다(렌더하지 않음).

실행: blender -b --factory-startup --disable-autoexec -P gpu_probe.py
출력: SVS_GPUS {"available": {"OPTIX": [...], ...}, "auto": "OPTIX", "names": [...]}
"""

import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent))

import blender_lib  # noqa: E402
import bpy  # noqa: E402

found = blender_lib.list_gpus(bpy.context.preferences.addons["cycles"].preferences)
kind, names = blender_lib.choose_device("auto", found)
print("SVS_GPUS " + json.dumps({"available": found, "auto": kind, "names": names}), flush=True)
