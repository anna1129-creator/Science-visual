"""RunPod REST API(https://api.runpod.io/v2, 2026-11-26 openapi.json 확인)와 pod 안 SVS 서버(포트 8000) 대화.

- 인증: Authorization: Bearer <RUNPOD_API_KEY> (키는 서버 .env 에만, 화면 · pod 로 보내지 않음)
- POST /v2/pods (만들기) · GET /v2/pods/{id} (상태 · runtime.uptime · cost 시간당) · DELETE /v2/pods/{id} (지우기, 되돌릴 수 없음)
- GET /v2/catalog/gpus → gpus[].price.secure · .community = GPU 한 장 시간당 목록 가격(USD)
- pod 안 서버 주소: https://{pod_id}-8000.proxy.runpod.net (RunPod HTTP 프록시)
"""

from __future__ import annotations

import os

import httpx

API = "https://api.runpod.io/v2"
POD_IMAGE = "runpod/pytorch:1.0.2-cu1281-torch280-ubuntu2404"  # openapi.json 의 예시 이미지(파이썬 · CUDA 있음)
PRICE_SOURCE = "RunPod catalog API GET /v2/catalog/gpus (list price per GPU-hour)"


class RunPodError(RuntimeError):
    pass


def key() -> str | None:
    return os.getenv("RUNPOD_API_KEY") or None


def pod_image() -> str:
    """SVS_POD_IMAGE 가 있으면 그 이미지(cloud/Dockerfile.pod 로 만든 Blender 포함 이미지), 없으면 기본 이미지."""
    return os.getenv("SVS_POD_IMAGE") or POD_IMAGE


class RunPodApi:
    """실제 RunPod. 시험에서는 같은 메서드를 가진 가짜를 app.state.runpod_api 에 넣는다."""

    def __init__(self, api_key: str, timeout: float = 60.0):
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._timeout = timeout

    async def _call(self, method: str, path: str, **kw):
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            res = await client.request(method, API + path, headers=self._headers, **kw)
        if res.status_code == 404 and method == "GET":
            return None
        if res.status_code >= 400:
            raise RunPodError(f"{method} {path} -> {res.status_code}: {res.text[:300]}")
        return res.json() if res.content else {}

    async def gpus(self) -> list[dict]:
        data = await self._call("GET", "/catalog/gpus")
        return data.get("gpus", []) if data else []

    async def create_pod(self, body: dict) -> dict:
        return await self._call("POST", "/pods", json=body)

    async def get_pod(self, pod_id: str) -> dict | None:
        return await self._call("GET", f"/pods/{pod_id}")

    async def delete_pod(self, pod_id: str) -> None:
        await self._call("DELETE", f"/pods/{pod_id}")


class PodServer:
    """pod 안 svs_pod_server.py 와 대화(프록시 주소, 한 번 쓸 토큰)."""

    def __init__(self, pod_id: str, token: str, timeout: float = 120.0):
        self.base = f"https://{pod_id}-8000.proxy.runpod.net"
        self._headers = {"X-SVS-Token": token}
        self._timeout = timeout

    async def status(self) -> dict | None:
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                res = await client.get(self.base + "/status", headers=self._headers)
            return res.json() if res.status_code == 200 else None
        except httpx.HTTPError:
            return None

    async def upload(self, data: bytes) -> None:
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            res = await client.post(self.base + "/package", headers=self._headers, content=data)
        if res.status_code != 202:
            raise RunPodError(f"upload -> {res.status_code}: {res.text[:200]}")

    async def frames(self) -> bytes:
        async with httpx.AsyncClient(timeout=600) as client:
            res = await client.get(self.base + "/frames.zip", headers=self._headers)
        if res.status_code != 200:
            raise RunPodError(f"frames -> {res.status_code}")
        return res.content
