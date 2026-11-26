"""계산 모델(과학 시뮬레이션 스튜디오). 계산 엔진이 실제 결과를 만들고, 결과마다 검증 항목을 붙인다.

모델 하나 = 설정 칸 목록(단위 · 범위 · 묶음) + 확인(시간 간격 · 안정 조건) + 실행 + 검증.
- diffusion2d: 2차원 확산 방정식 ∂c/∂t = D ∇²c, 명시적 FTCS(NumPy). 안정 조건 r = D·Δt/Δx² ≤ 1/4.
  검증: 안정 조건, 막힌 경계면 물질량 보존, 가우스 초기값이면 해석해의 최고 농도와 비교.
- sphere_growth: 확산 지배 구형 입자 성장(준정상 근사) dR/dt = D·Vm·(c∞ − cs)/R, SciPy solve_ivp(RK45).
  해석해 R(t) = √(R0² + 2·D·Vm·Δc·t). 검증: 해석해와의 차이, 준정상 근사 조건 Vm·Δc ≪ 1, 물질 수지(쌓인 양 = 들어온 흐름의 적분).
"""

from __future__ import annotations

import math
from typing import Callable

import numpy as np

Progress = Callable[[int, int], None]


class SimError(Exception):
    def __init__(self, code: str, **params):
        super().__init__(code)
        self.code, self.params = code, params


def _p(name, unit, default, lo, hi, group, kind="number", choices=None):
    return {"name": name, "unit": unit, "default": default, "min": lo, "max": hi, "group": group, "kind": kind, "choices": choices}


class Diffusion2D:
    id = "diffusion2d"
    engine = "NumPy · FTCS (explicit finite difference)"
    params = [
        _p("D", "m^2/s", 1e-9, 1e-15, 1e-3, "physics"),
        _p("size", "m", 1e-6, 1e-9, 1.0, "physics"),
        _p("initial", "", "gaussian", None, None, "initial", "choice", ["gaussian", "half"]),
        _p("c0", "mol/m^3", 1.0, 0.0, 1e6, "initial"),
        _p("width", "m", 5e-8, 1e-12, 1.0, "initial"),
        _p("boundary", "", "noflux", None, None, "boundary", "choice", ["noflux", "fixed"]),
        _p("total_time", "s", 1e-5, 1e-12, 1e6, "numerics"),
        _p("grid", "", 101, 21, 301, "numerics"),
        _p("stability", "", 0.2, 0.01, 0.25, "numerics"),
        _p("frames", "", 60, 2, 200, "numerics"),
    ]
    MAX_STEPS = 200_000

    @classmethod
    def plan(cls, p: dict) -> dict:
        n = int(p["grid"])
        dx = p["size"] / (n - 1)
        dt_max = p["stability"] * dx * dx / p["D"]
        steps = max(1, math.ceil(p["total_time"] / dt_max))
        if steps > cls.MAX_STEPS:
            raise SimError("sim_too_many_steps", steps=steps, limit=cls.MAX_STEPS)
        dt = p["total_time"] / steps
        r = p["D"] * dt / dx / dx
        warnings = []
        spread = math.sqrt(p["width"] ** 2 + 2 * p["D"] * p["total_time"])
        if p["initial"] == "gaussian" and 3 * spread > p["size"] / 2:
            warnings.append({"code": "sim_reaches_boundary", "params": {}})
        return {"dx": dx, "dt": dt, "steps": steps, "r": r, "diffusion_time": p["size"] ** 2 / p["D"], "warnings": warnings}

    @classmethod
    def run(cls, p: dict, progress: Progress) -> dict:
        plan = cls.plan(p)
        n, dx, dt, steps, r = int(p["grid"]), plan["dx"], plan["dt"], plan["steps"], plan["r"]
        x = np.linspace(-p["size"] / 2, p["size"] / 2, n)
        xx, yy = np.meshgrid(x, x, indexing="ij")
        if p["initial"] == "gaussian":
            c = p["c0"] * np.exp(-(xx ** 2 + yy ** 2) / (2 * p["width"] ** 2))
        else:
            c = np.where(xx < 0, p["c0"], 0.0)
        c = c.astype(np.float64)
        if p["boundary"] == "fixed":
            c[0, :] = c[-1, :] = c[:, 0] = c[:, -1] = 0.0
        mass0 = float(c.sum() * dx * dx)
        n_frames = int(p["frames"])
        save_at = set(np.linspace(0, steps, n_frames).round().astype(int).tolist())
        frames, times, mass, peak = [], [], [], []
        for k in range(steps + 1):
            if k in save_at:
                frames.append(c.astype(np.float32).copy())
                times.append(k * dt)
                mass.append(float(c.sum() * dx * dx))
                peak.append(float(c.max()))
            if k == steps:
                break
            if p["boundary"] == "noflux":
                padded = np.pad(c, 1, mode="edge")  # 경계 밖 = 경계 값 → 흐름 0
            else:
                padded = np.pad(c, 1, mode="constant")
            lap = padded[2:, 1:-1] + padded[:-2, 1:-1] + padded[1:-1, 2:] + padded[1:-1, :-2] - 4 * c
            c = c + r * lap
            if p["boundary"] == "fixed":
                c[0, :] = c[-1, :] = c[:, 0] = c[:, -1] = 0.0
            if k % max(1, steps // 50) == 0:
                progress(k, steps)
        progress(steps, steps)
        checks = [{"check": "stability", "value": r, "limit": 0.25, "passed": r <= 0.25 + 1e-12}]
        if p["boundary"] == "noflux":
            err = abs(mass[-1] - mass0) / mass0 if mass0 else 0.0
            checks.append({"check": "mass_conservation", "value": err, "limit": 1e-6, "passed": err <= 1e-6})
        analytic = None
        if p["initial"] == "gaussian":
            s2 = p["width"] ** 2
            analytic = [p["c0"] * s2 / (s2 + 2 * p["D"] * t) for t in times]
            err = abs(peak[-1] - analytic[-1]) / analytic[-1]
            checks.append({"check": "analytic_peak", "value": err, "limit": 0.02, "passed": err <= 0.02})
        return {"arrays": {"frames": np.stack(frames), "x": x, "times": np.asarray(times)},
                "series": {"time [s]": times, "total amount [mol/m]": mass, "peak c [mol/m^3]": peak,
                           **({"analytic peak [mol/m^3]": analytic} if analytic else {})},
                "plan": {k: v for k, v in plan.items() if k != "warnings"}, "warnings": plan["warnings"], "checks": checks,
                "summary": {"final_peak": peak[-1], "final_amount": mass[-1], "steps": steps}}


class SphereGrowth:
    id = "sphere_growth"
    engine = "SciPy · solve_ivp (RK45)"
    params = [
        _p("D", "m^2/s", 1e-9, 1e-15, 1e-3, "physics"),
        _p("molar_volume", "m^3/mol", 1.02e-5, 1e-7, 1e-3, "physics"),
        _p("c_bulk", "mol/m^3", 1.0, 0.0, 1e5, "boundary"),
        _p("c_surface", "mol/m^3", 0.0, 0.0, 1e5, "boundary"),
        _p("r0", "m", 1e-9, 1e-11, 1e-3, "initial"),
        _p("total_time", "s", 0.05, 1e-9, 1e7, "numerics"),
        _p("points", "", 200, 10, 2000, "numerics"),
    ]

    @classmethod
    def plan(cls, p: dict) -> dict:
        dc = p["c_bulk"] - p["c_surface"]
        s = p["molar_volume"] * dc
        warnings = []
        if dc <= 0:
            warnings.append({"code": "sim_no_driving_force", "params": {}})
        if s > 0.1:
            warnings.append({"code": "sim_not_quasi_steady", "params": {"s": round(s, 4)}})
        return {"delta_c": dc, "quasi_steady": s, "warnings": warnings}

    @classmethod
    def run(cls, p: dict, progress: Progress) -> dict:
        from scipy.integrate import solve_ivp, trapezoid

        plan = cls.plan(p)
        D, vm, dc, r0, total = p["D"], p["molar_volume"], plan["delta_c"], p["r0"], p["total_time"]
        t = np.linspace(0.0, total, int(p["points"]))
        sol = solve_ivp(lambda _t, y: [D * vm * dc / y[0]], (0.0, total), [r0], t_eval=t, method="RK45", rtol=1e-9, atol=r0 * 1e-12)
        if not sol.success:
            raise SimError("sim_solver_failed", message=str(sol.message)[:200])
        progress(1, 1)
        radius = sol.y[0]
        analytic = np.sqrt(np.maximum(r0 ** 2 + 2 * D * vm * dc * t, 0.0))
        err = float(np.max(np.abs(radius - analytic) / analytic))
        deposited = 4 / 3 * math.pi * (radius[-1] ** 3 - r0 ** 3) / vm
        inflow = float(trapezoid(4 * math.pi * radius * D * dc, t))
        balance = abs(deposited - inflow) / abs(inflow) if inflow else 0.0
        checks = [{"check": "analytic_radius", "value": err, "limit": 1e-4, "passed": err <= 1e-4},
                  {"check": "quasi_steady", "value": plan["quasi_steady"], "limit": 0.1, "passed": plan["quasi_steady"] <= 0.1},
                  {"check": "mass_balance", "value": balance, "limit": 1e-3, "passed": balance <= 1e-3}]
        rr = np.linspace(radius[-1], 10 * radius[-1], 100)
        profile = p["c_bulk"] - dc * radius[-1] / rr
        return {"arrays": {"t": t, "radius": radius, "analytic": analytic, "r": rr, "profile": profile},
                "series": {"time [s]": t.tolist(), "radius [m]": radius.tolist(), "analytic radius [m]": analytic.tolist()},
                "profile": {"r [m]": rr.tolist(), "c [mol/m^3]": profile.tolist()},
                "plan": {k: v for k, v in plan.items() if k != "warnings"}, "warnings": plan["warnings"], "checks": checks,
                "summary": {"final_radius": float(radius[-1]), "final_diameter_nm": float(2 * radius[-1] * 1e9)}}


MODELS = {m.id: m for m in (Diffusion2D, SphereGrowth)}


def clean(model_id: str, raw: dict) -> dict:
    """설정 값 확인: 모르는 칸 · 범위 밖 · 선택지 밖은 거부(조용히 고치지 않음). 빠진 칸은 기본값."""
    model = MODELS.get(model_id)
    if model is None:
        raise SimError("sim_unknown_model", model=model_id)
    known = {q["name"]: q for q in model.params}
    unknown = sorted(set(raw) - set(known))
    if unknown:
        raise SimError("sim_unknown_param", names=", ".join(unknown[:5]))
    out = {}
    for name, q in known.items():
        value = raw.get(name, q["default"])
        if q["kind"] == "choice":
            if value not in q["choices"]:
                raise SimError("sim_bad_param", name=name)
        else:
            try:
                value = float(value)
            except (TypeError, ValueError) as exc:
                raise SimError("sim_bad_param", name=name) from exc
            if not math.isfinite(value) or value < q["min"] or value > q["max"]:
                raise SimError("sim_out_of_range", name=name, min=q["min"], max=q["max"])
        out[name] = value
    return out
