"""비용 통제(개인 사용): 예상 → 한도 검사 → 사용자 승인(한도 초과는 따로) → 예약 → 실행 → 실제 비용 기록 → 끝.

원칙
- 승인 없이는 유료 작업을 하지 않는다(백엔드에서 require_approved 로 검사).
- 한도는 막는 선이 아니라 확인 선: 넘으면 '이번 작업만' 따로 승인해야 하고, 기본 한도는 바뀌지 않는다.
- 승인 뒤 사양 · 단가가 바뀌면(spec_hash 다름) 다시 승인.
- 승인한 예상 비용은 끝날 때까지 '예약'으로 잡아 동시에 여러 작업이 월 한도를 함께 넘지 않게 한다.
- 누적은 장부(CostEntry)만 더한다. 실패 · 취소 작업도 이미 생긴 비용은 장부에 남는다.
- 단가를 모르면(공식 가격 미확인) 추측하지 않고 막는다.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.costs.models import CostApproval, CostEntry, CostJob, CostSetting

SERVICES = ("blender_gpu", "cloud_gpu_instance", "llm_api", "video_api", "image_api", "upscale", "storage_transfer", "other")
GPU_SERVICES = ("blender_gpu", "cloud_gpu_instance")
AI_SERVICES = ("video_api", "image_api", "upscale")
ACTIVE = ("approved", "running")

DEFAULT_SETTINGS = {
    "job_limit_usd": 10.0,          # 작업 하나 예상 비용 한도
    "monthly_limit_usd": 30.0,      # 월 지출 한도
    "llm_monthly_budget_usd": None, # AI 언어 모델 API 월 예산(없으면 검사 안 함)
    "gpu_monthly_budget_usd": None, # GPU 월 예산
    "gpu_auto_shutdown": True,      # GPU 서버 스크립트가 끝나면 끄기
    "timezone": "Asia/Seoul",
    "estimate_margin": 0.2,         # 정확히 알 수 없는 예상치에 더하는 안전 여유(20 %)
    "gpu_rates": [],                # [{"name": "RTX 4090 (RunPod)", "usd_per_hour": 0.69, "source": "..."}] — 사용자가 확인해 넣음
    "llm_prices": {},               # {"openai/gpt-x": {"input": 1.0, "output": 2.0, "source": "...", "checked": "2026-11-26"}}
}
# 사용자가 바꿀 수 없는 규칙(지시서: 유료 작업 전 승인 필수 · 한도 초과 자동 실행 금지)
FIXED_RULES = {"approval_required": True, "auto_run_over_limit": False}

# 공식 가격(1M 토큰당 USD). 출처: Anthropic 1st-party API 가격표(claude-api 문서, 2026-11-03 기준). OpenAI 는 확인한 가격이 없어 비워 둠.
BUILTIN_LLM_PRICES = {
    "anthropic/claude-opus-5-5": {"input": 4.0, "output": 20.0},
    "anthropic/claude-sonnet-5-5": {"input": 2.0, "output": 10.0},
    "anthropic/claude-haiku-5-5": {"input": 0.10, "output": 0.50},
    "anthropic/claude-fable-5-2": {"input": 8.0, "output": 40.0},
    # Gemini 표준 유료 등급(aistudio.google.com/docs/pricing, 2026-11-26 확인). 날짜에 따라 값이 바뀌는 모델(4 Carbon · Argon, 3.8 · 3.6 Flash)은 넣지 않음
    "google/gemini-4-hydrogen": {"input": 1.50, "output": 7.50},
    "google/gemini-4-neon": {"input": 3.00, "output": 15.00},
    "google/gemini-3.5-flash-lite": {"input": 0.30, "output": 2.50},
}
BUILTIN_SOURCE = "Anthropic first-party API price table (claude-api reference, cached 2026-11-03)"
GOOGLE_SOURCE = "Gemini API pricing page, Standard paid tier (aistudio.google.com/docs/pricing), checked 2026-11-26"

_lock = asyncio.Lock()  # 승인 · 예약 · 기록은 한 번에 하나씩(동시 작업이 함께 한도를 넘지 않게)


class CostError(ValueError):
    def __init__(self, code: str, http: int = 409, **params):
        super().__init__(code)
        self.code, self.http, self.params = code, http, params


# --- 설정 · 단가 ---

async def get_settings(session: AsyncSession) -> dict:
    row = await session.get(CostSetting, 1)
    return {**DEFAULT_SETTINGS, **(row.data if row else {})}


async def put_settings(session: AsyncSession, patch: dict) -> dict:
    unknown = set(patch) - set(DEFAULT_SETTINGS)
    if unknown:
        raise CostError("cost_setting_unknown", 422, names=sorted(unknown))
    row = await session.get(CostSetting, 1)
    data = {**(row.data if row else {}), **patch}
    for key in ("job_limit_usd", "monthly_limit_usd"):
        if float(data.get(key, DEFAULT_SETTINGS[key])) < 0:
            raise CostError("cost_setting_negative", 422, name=key)
    ZoneInfo(data.get("timezone", "Asia/Seoul"))  # 없는 시간대면 오류
    if row is None:
        session.add(CostSetting(id=1, data=data))
    else:
        row.data = data
    await session.commit()
    return await get_settings(session)


def llm_price(settings: dict, provider: str, model: str) -> dict:
    """{"input", "output", "source"} — 모르면 CostError(price_unknown)."""
    key = f"{provider}/{model}"
    user = (settings.get("llm_prices") or {}).get(key)
    if user and user.get("input") is not None and user.get("output") is not None:
        return {"input": float(user["input"]), "output": float(user["output"]), "source": user.get("source") or "user"}
    if key in BUILTIN_LLM_PRICES:
        return {**BUILTIN_LLM_PRICES[key], "source": GOOGLE_SOURCE if provider == "google" else BUILTIN_SOURCE}
    raise CostError("cost_price_unknown", 409, service="llm_api", name=key)


def gpu_rate(settings: dict, name: str) -> dict:
    for rate in settings.get("gpu_rates") or []:
        if rate.get("name") == name and rate.get("usd_per_hour") is not None:
            return {"usd_per_hour": float(rate["usd_per_hour"]), "source": rate.get("source") or "user"}
    raise CostError("cost_price_unknown", 409, service="gpu", name=name)


# --- 예상 ---

def price_items(settings: dict, items: list[dict]) -> tuple[list[dict], dict]:
    """항목마다 단가를 붙여 예상 비용 계산. 돌려주는 것: (단가가 붙은 항목, 서비스별 합)."""
    margin = float(settings.get("estimate_margin", 0.2))
    priced, by_service = [], {}
    for item in items:
        service = item["service"]
        if service not in SERVICES:
            raise CostError("cost_service_unknown", 422, service=service)
        out = dict(item)
        if service == "llm_api":
            price = llm_price(settings, item["provider"], item["model"])
            base = item["input_tokens"] / 1e6 * price["input"] + item["output_tokens"] / 1e6 * price["output"]
            exact = bool(item.get("output_is_upper_bound"))  # 출력 상한으로 잡았으면 이미 최댓값 → 여유 안 붙임
            out.update(unit_input=price["input"], unit_output=price["output"], price_source=price["source"],
                       margin=0.0 if exact else margin, usd=round(base * (1 if exact else 1 + margin), 4))
        elif service in GPU_SERVICES:
            # 서버가 공급자 API 에서 받은 공식 단가(catalog_*)가 있으면 그것을, 없으면 사용자가 비용 화면에 넣은 단가
            rate = ({"usd_per_hour": float(item["catalog_usd_per_hour"]), "source": item.get("catalog_source", "provider catalog")}
                    if item.get("catalog_usd_per_hour") is not None else gpu_rate(settings, item["gpu_type"]))
            hours = float(item["hours"]) + float(item.get("startup_minutes", 5)) / 60
            out.update(usd_per_hour=rate["usd_per_hour"], price_source=rate["source"], margin=margin,
                       usd=round(rate["usd_per_hour"] * hours * (1 + margin), 4))
        else:
            if item.get("amount_usd") is None:
                raise CostError("cost_price_unknown", 409, service=service, name=item.get("name", service))
            out.update(usd=round(float(item["amount_usd"]), 4), price_source=item.get("source", "user"), margin=0.0)
        priced.append(out)
        by_service[service] = round(by_service.get(service, 0.0) + out["usd"], 4)
    return priced, by_service


def spec_hash(spec: dict) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# --- 합계 ---

def month_start(settings: dict, now: datetime | None = None) -> datetime:
    tz = ZoneInfo(settings.get("timezone", "Asia/Seoul"))
    local = (now or datetime.now(timezone.utc)).astimezone(tz)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


async def spent(session: AsyncSession, since: datetime | None = None, services: tuple[str, ...] | None = None, job_id: int | None = None) -> float:
    q = select(func.coalesce(func.sum(CostEntry.amount_usd), 0.0))
    if since is not None:
        q = q.where(CostEntry.created_at >= since)
    if services:
        q = q.where(CostEntry.service.in_(services))
    if job_id is not None:
        q = q.where(CostEntry.job_id == job_id)
    return float((await session.scalar(q)) or 0.0)


async def reserved(session: AsyncSession, exclude: int | None = None, services: tuple[str, ...] | None = None) -> float:
    """승인됐지만 아직 끝나지 않은 작업의 남은 예상 비용(예약)."""
    total = 0.0
    for job in await session.scalars(select(CostJob).where(CostJob.job_status.in_(ACTIVE))):
        if job.id == exclude:
            continue
        planned = sum(v for k, v in (job.estimated or {}).items() if services is None or k in services) if services else (job.approved_total_cost or 0.0)
        used = await spent(session, services=services, job_id=job.id)
        total += max(planned - used, 0.0)
    return total


def _reason(code: str, limit: float, over: float) -> dict:
    """한도 초과 사유 하나(화면은 cost.reason.<code> 로 보여 줌)."""
    return dict(code=code, limit=limit, over=round(over, 4))


async def checks(session: AsyncSession, settings: dict, estimated: dict, total: float, exclude: int | None = None) -> dict:
    """한도 검사. 넘는 항목마다 사유 · 초과 금액. over_budget_amount = 가장 큰 초과."""
    since = month_start(settings)
    month = await spent(session, since)
    all_time = await spent(session)
    held = await reserved(session, exclude)
    reasons = []
    if total > settings["job_limit_usd"]:
        reasons.append(_reason("job_limit", settings["job_limit_usd"], total - settings["job_limit_usd"]))
    after = month + held + total
    if after > settings["monthly_limit_usd"]:
        reasons.append(_reason("monthly_limit", settings["monthly_limit_usd"], min(after - settings["monthly_limit_usd"], total)))
    for code, key, services in (("llm_budget", "llm_monthly_budget_usd", ("llm_api",)), ("gpu_budget", "gpu_monthly_budget_usd", GPU_SERVICES)):
        budget = settings.get(key)
        part = sum(estimated.get(s, 0.0) for s in services)
        if budget is not None and part > 0:
            used = await spent(session, since, services)
            hold = await reserved(session, exclude, services)
            if used + hold + part > float(budget):
                reasons.append(_reason(code, float(budget), min(used + hold + part - float(budget), part)))
    return {
        "spent_total": round(all_time, 4), "spent_month": round(month, 4), "reserved": round(held, 4),
        "job_limit": settings["job_limit_usd"], "monthly_limit": settings["monthly_limit_usd"],
        "month_after": round(after, 4), "total_after": round(all_time + held + total, 4),
        "month_remaining": round(settings["monthly_limit_usd"] - month - held, 4),
        "reasons": reasons, "over_budget_amount": max((r["over"] for r in reasons), default=0.0),
    }


# --- 작업 ---

async def estimate(session: AsyncSession, *, project_id: int | None, kind: str, title: str, items: list[dict], idempotency_key: str,
                   extra: dict | None = None, minutes: float | None = None) -> tuple[CostJob, dict]:
    """예상 비용으로 작업을 만든다(같은 키 · 같은 사양이면 기존 작업을 돌려줌, 사양이 바뀌면 예전 것은 superseded)."""
    settings = await get_settings(session)
    priced, by_service = price_items(settings, items)
    total = round(sum(by_service.values()), 4)
    spec = {"kind": kind, "items": priced, "extra": extra or {}}
    digest = spec_hash(spec)
    existing = await session.scalar(select(CostJob).where(CostJob.idempotency_key == idempotency_key))
    if existing is not None:
        if existing.spec_hash == digest and existing.job_status in ("estimated", *ACTIVE):
            return existing, await checks(session, settings, existing.estimated, existing.estimated_total_cost, existing.id)
        if existing.job_status in ACTIVE:
            raise CostError("cost_job_in_progress", 409, job_id=existing.id)
        existing.idempotency_key = f"{existing.idempotency_key}#old{existing.id}"
        if existing.approval_status == "pending":
            existing.approval_status = "superseded"
            existing.job_status = "cancelled"
        await session.flush()
    llm = next((i for i in priced if i["service"] == "llm_api"), {})
    gpu = next((i for i in priced if i["service"] in GPU_SERVICES), {})
    job = CostJob(project_id=project_id, kind=kind, title=title[:200], idempotency_key=idempotency_key, spec=spec, spec_hash=digest,
                  estimated=by_service, estimated_total_cost=total, gpu_type=gpu.get("gpu_type"), llm_model=llm.get("model"),
                  api_provider=llm.get("provider"), estimated_input_tokens=int(llm.get("input_tokens", 0)),
                  estimated_output_tokens=int(llm.get("output_tokens", 0)), estimated_minutes=minutes)
    session.add(job)
    await session.flush()
    state = await checks(session, settings, by_service, total, job.id)
    job.over_budget_amount = state["over_budget_amount"]
    job.over_budget_reasons = state["reasons"]
    await session.commit()
    return job, state


async def approve(session: AsyncSession, job_id: int, digest: str, over_budget_ack: bool) -> tuple[CostJob, dict]:
    """사용자 승인. 한도를 넘으면 over_budget_ack(이번 작업만 초과 승인)가 있어야 한다. 기본 한도는 바뀌지 않는다."""
    async with _lock:
        job = await _job(session, job_id)
        if job.job_status != "estimated" or job.approval_status != "pending":
            raise CostError("cost_already_decided", 409, status=job.job_status)
        if digest != job.spec_hash:
            raise CostError("cost_spec_changed", 409)
        settings = await get_settings(session)
        priced, by_service = price_items(settings, [{k: v for k, v in i.items() if k not in _PRICED} for i in job.spec["items"]])
        if spec_hash({**job.spec, "items": priced}) != job.spec_hash:
            raise CostError("cost_spec_changed", 409)  # 단가가 바뀌면 예전 승인 대상과 다름
        state = await checks(session, settings, job.estimated, job.estimated_total_cost, job.id)  # 지금 예약까지 다시 셈
        over = bool(state["reasons"])
        if over and not over_budget_ack:
            raise CostError("cost_over_budget_needs_ack", 409, **{k: state[k] for k in ("over_budget_amount", "spent_month", "spent_total", "reserved")},
                            reasons=[r["code"] for r in state["reasons"]])
        now = datetime.now(timezone.utc)
        job.job_status, job.approval_status = "approved", "approved"
        job.approval_type = "over_budget" if over else "normal"
        job.approved_by_user, job.approved_at = True, now
        job.approved_total_cost = job.estimated_total_cost
        job.over_budget_amount, job.over_budget_reasons = state["over_budget_amount"], state["reasons"]
        session.add(CostApproval(job_id=job.id, decision="approved", approval_type=job.approval_type, spec_hash=job.spec_hash,
                                 estimated_total_cost=job.estimated_total_cost, over_budget_amount=job.over_budget_amount,
                                 reasons=state["reasons"], spent_month_at_decision=state["spent_month"], spent_total_at_decision=state["spent_total"]))
        await session.commit()
        return job, state


_PRICED = ("unit_input", "unit_output", "price_source", "margin", "usd", "usd_per_hour")


async def reject(session: AsyncSession, job_id: int) -> CostJob:
    job = await _job(session, job_id)
    if job.job_status != "estimated":
        raise CostError("cost_already_decided", 409, status=job.job_status)
    job.job_status, job.approval_status = "rejected", "rejected"
    session.add(CostApproval(job_id=job.id, decision="rejected", spec_hash=job.spec_hash, estimated_total_cost=job.estimated_total_cost,
                             over_budget_amount=job.over_budget_amount, reasons=job.over_budget_reasons))
    await session.commit()
    return job


async def require_approved(session: AsyncSession, job_id: int | None, *, project_id: int | None, kind: str, extra: dict | None = None) -> CostJob:
    """유료 작업 직전 백엔드 검사: 승인된 같은 종류 · 같은 프로젝트 작업이고, 사양(extra)이 승인 때와 같아야 한다. 한 번만 시작(멱등)."""
    if job_id is None:
        raise CostError("cost_not_approved", 402)
    async with _lock:
        job = await _job(session, job_id)
        if job.kind != kind or (project_id is not None and job.project_id != project_id):
            raise CostError("cost_not_approved", 402)
        if job.job_status == "running" or job.job_status in ("completed", "failed", "cancelled"):
            raise CostError("cost_job_already_used", 409, status=job.job_status)  # 같은 승인으로 두 번 돌려 중복 과금되지 않게
        if job.job_status != "approved":
            raise CostError("cost_not_approved", 402)
        if extra is not None and extra != job.spec.get("extra"):
            raise CostError("cost_spec_changed", 409)
        job.job_status = "running"
        await session.commit()
        return job


async def can_spend(session: AsyncSession, job: CostJob, next_usd: float) -> None:
    """여러 번 부르는 작업: 다음 호출이 승인 금액을 넘을 것 같으면 추가 승인이 필요하다."""
    used = await spent(session, job_id=job.id)
    if used + next_usd > (job.approved_total_cost or 0.0) + 1e-9:
        raise CostError("cost_needs_more_approval", 402, used=round(used, 4), approved=job.approved_total_cost, next=round(next_usd, 4))


async def record(session: AsyncSession, job: CostJob | None, *, service: str, amount_usd: float, provider: str | None = None, model: str | None = None,
                 input_tokens: int = 0, output_tokens: int = 0, gpu_seconds: float = 0.0, confirmed: bool = False, attempt: int = 1,
                 note: str = "", project_id: int | None = None) -> CostEntry:
    """실제로 생긴 비용 한 줄(실패 · 취소여도 이미 쓴 것은 남긴다)."""
    if service not in SERVICES:
        raise CostError("cost_service_unknown", 422, service=service)
    entry = CostEntry(job_id=job.id if job else None, project_id=job.project_id if job else project_id, service=service, provider=provider, model=model,
                      amount_usd=round(float(amount_usd), 6), confirmed=confirmed, input_tokens=input_tokens, output_tokens=output_tokens,
                      gpu_seconds=gpu_seconds, attempt=attempt, note=note[:300])
    session.add(entry)
    await session.commit()
    return entry


async def finish(session: AsyncSession, job: CostJob, status: str) -> CostJob:
    """끝(completed · failed · cancelled). 예약은 풀리고, 장부의 실제 비용은 그대로 남는다."""
    if status not in ("completed", "failed", "cancelled"):
        raise CostError("cost_bad_status", 422, status=status)
    job.job_status = status
    job.completed_at = datetime.now(timezone.utc)
    if job.approval_status == "pending":
        job.approval_status = "superseded"
    await session.commit()
    return job


async def _job(session: AsyncSession, job_id: int) -> CostJob:
    job = await session.get(CostJob, job_id)
    if job is None:
        raise CostError("cost_job_not_found", 404)
    return job


async def actual_by_service(session: AsyncSession, job_id: int) -> dict:
    rows = await session.execute(select(CostEntry.service, func.sum(CostEntry.amount_usd)).where(CostEntry.job_id == job_id).group_by(CostEntry.service))
    return {s: round(float(v), 4) for s, v in rows.all()}


async def job_out(session: AsyncSession, job: CostJob, state: dict | None = None) -> dict:
    actual = await actual_by_service(session, job.id)
    tokens = await session.execute(select(func.coalesce(func.sum(CostEntry.input_tokens), 0), func.coalesce(func.sum(CostEntry.output_tokens), 0),
                                          func.coalesce(func.sum(CostEntry.gpu_seconds), 0.0)).where(CostEntry.job_id == job.id))
    tin, tout, gsec = tokens.one()
    actual_total = round(sum(actual.values()), 4)
    return {
        "id": job.id, "project_id": job.project_id, "kind": job.kind, "title": job.title, "job_status": job.job_status,
        "approval_status": job.approval_status, "approval_type": job.approval_type, "approved_by_user": job.approved_by_user,
        "approved_at": job.approved_at, "created_at": job.created_at, "completed_at": job.completed_at,
        "spec_hash": job.spec_hash, "items": job.spec["items"], "estimated": job.estimated, "estimated_total_cost": job.estimated_total_cost,
        "approved_total_cost": job.approved_total_cost, "actual": actual, "actual_total_cost": actual_total,
        "difference": round(actual_total - job.estimated_total_cost, 4) if job.job_status in ("completed", "failed", "cancelled") else None,
        "over_budget_amount": job.over_budget_amount, "over_budget_reasons": job.over_budget_reasons,
        "gpu_type": job.gpu_type, "gpu_runtime_seconds": float(gsec), "llm_model": job.llm_model, "api_provider": job.api_provider,
        "estimated_input_tokens": job.estimated_input_tokens, "estimated_output_tokens": job.estimated_output_tokens,
        "actual_input_tokens": int(tin), "actual_output_tokens": int(tout), "estimated_minutes": job.estimated_minutes,
        "gpu_stopped_at": job.gpu_stopped_at, "gpu_stop_note": job.gpu_stop_note,
        "checks": state,
    }


async def summary(session: AsyncSession) -> dict:
    settings = await get_settings(session)
    since = month_start(settings)
    by_service_all = {s: round(await spent(session, services=(s,)), 4) for s in SERVICES}
    by_service_month = {s: round(await spent(session, since, (s,)), 4) for s in SERVICES}
    total = round(sum(by_service_all.values()), 4)
    month = round(sum(by_service_month.values()), 4)
    held = await reserved(session)
    gpu_seconds = float(await session.scalar(select(func.coalesce(func.sum(CostEntry.gpu_seconds), 0.0))) or 0.0)
    unconfirmed = float(await session.scalar(select(func.coalesce(func.sum(CostEntry.amount_usd), 0.0)).where(CostEntry.confirmed.is_(False))) or 0.0)
    jobs = list(await session.scalars(select(CostJob).order_by(CostJob.id.desc()).limit(20)))
    return {
        "currency": "USD", "timezone": settings["timezone"], "month_start": since,
        "total": total, "month": month, "reserved": round(held, 4),
        "monthly_limit": settings["monthly_limit_usd"], "job_limit": settings["job_limit_usd"],
        "month_remaining": round(settings["monthly_limit_usd"] - month - held, 4),
        "gpu_hours": round(gpu_seconds / 3600, 4),
        "llm_total": by_service_all["llm_api"], "gpu_total": round(sum(by_service_all[s] for s in GPU_SERVICES), 4),
        "ai_api_total": round(sum(by_service_all[s] for s in AI_SERVICES), 4),
        "by_service": by_service_all, "by_service_month": by_service_month, "unconfirmed": round(unconfirmed, 4),
        "recent": [await job_out(session, j) for j in jobs],
    }


async def snapshot(session: AsyncSession) -> dict:
    """승인 창마다 함께 보여 줄 '지금까지 쓴 돈'."""
    settings = await get_settings(session)
    since = month_start(settings)
    month = await spent(session, since)
    return {"total": round(await spent(session), 4), "month": round(month, 4), "reserved": round(await reserved(session), 4),
            "monthly_limit": settings["monthly_limit_usd"], "job_limit": settings["job_limit_usd"]}
