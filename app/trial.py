"""The free trial: a few analyses per account on the server's Anthropic key.

Each trial job holds a TrialGrant. It is reserved when the job is created, counts against the
account and the month at once, and is settled when the job finishes: consumed if comments were
analysed, refunded if the job failed or the video had no comments to read. The monthly cap is a
sum of estimates (comments x tier price + the overview), so it errs on the side of stopping early.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.analysis_tiers import TIERS, default_tier
from app.core.config import Settings
from app.core.errors import DomainError
from app.db.models import AnalysisJob, JobStep, TrialGrant, utcnow

OPEN = ("reserved", "consumed")
ACTIVE_JOB_STATUSES = ("pending", "running")


def enabled(settings: Settings) -> bool:
    return bool(settings.auth_configured and settings.llm_api_key and settings.trial_analyses_per_user > 0)


def trial_tier(settings: Settings) -> str:
    """The cheapest tier on offer: Jev first when it is configured."""
    return default_tier(settings)


def estimate_usd(comments: int, settings: Settings) -> float:
    tier = TIERS[trial_tier(settings)]
    planned = min(max(comments, 0), settings.trial_max_comments)
    return round(planned / 1000 * tier.usd_per_1000_comments + settings.trial_overview_usd, 4)


def month_start(now: datetime | None = None) -> datetime:
    now = now or utcnow()
    return datetime(now.year, now.month, 1, tzinfo=timezone.utc)


def month_spend(session: Session, now: datetime | None = None) -> float:
    total = session.scalar(
        select(func.coalesce(func.sum(TrialGrant.estimated_usd), 0)).where(
            TrialGrant.status.in_(OPEN), TrialGrant.created_at >= month_start(now)
        )
    )
    return float(total or 0)


def status(session: Session, user_id: UUID, settings: Settings) -> dict[str, Any]:
    if not enabled(settings):
        return {"enabled": False, "per_user": 0, "used": 0, "remaining": 0, "max_comments": 0, "budget_open": False, "active_job_id": None}
    used = session.scalar(select(func.count()).select_from(TrialGrant).where(TrialGrant.user_id == user_id, TrialGrant.status.in_(OPEN))) or 0
    active = session.scalar(
        select(AnalysisJob.id)
        .join(TrialGrant, TrialGrant.job_id == AnalysisJob.id)
        .where(TrialGrant.user_id == user_id, TrialGrant.status == "reserved", AnalysisJob.status.in_(ACTIVE_JOB_STATUSES))
        .limit(1)
    )
    budget_open = month_spend(session) + estimate_usd(settings.trial_max_comments, settings) <= settings.trial_monthly_budget_usd
    return {
        "enabled": True,
        "per_user": settings.trial_analyses_per_user,
        "used": int(used),
        "remaining": max(0, settings.trial_analyses_per_user - int(used)),
        "max_comments": settings.trial_max_comments,
        "budget_open": budget_open,
        "active_job_id": str(active) if active else None,
    }


def check_available(session: Session, user_id: UUID, settings: Settings) -> None:
    """Raise the reason a trial analysis cannot start now, or return."""
    if not enabled(settings):
        raise DomainError("API_KEY_NOT_CONFIGURED", "Anthropic API 키를 등록해주세요.", status_code=422)
    current = status(session, user_id, settings)
    if current["remaining"] <= 0:
        raise DomainError("TRIAL_EXHAUSTED", "무료 분석을 모두 사용했습니다. Anthropic API 키를 등록하면 계속 분석할 수 있습니다.", status_code=422)
    if current["active_job_id"]:
        raise DomainError("TRIAL_BUSY", "진행 중인 무료 분석이 끝난 뒤에 새로 시작할 수 있습니다.", status_code=409)
    if not current["budget_open"]:
        raise DomainError("TRIAL_BUDGET_EXHAUSTED", "이번 달 무료 분석이 마감됐습니다. Anthropic API 키를 등록하면 바로 분석할 수 있습니다.", status_code=422)


def reserve(session: Session, user_id: UUID, job: AnalysisJob, settings: Settings) -> TrialGrant:
    grant = TrialGrant(user_id=user_id, job_id=job.id, status="reserved", estimated_usd=estimate_usd(settings.trial_max_comments, settings))
    session.add(grant)
    session.flush()
    return grant


def is_trial(job: AnalysisJob | None) -> bool:
    return bool(job and (job.request_options or {}).get("funding") == "trial")


def settle(session: Session, job: AnalysisJob) -> None:
    """Called when a job finishes. The estimate stays at the cap, so the monthly sum errs high."""
    grant = session.scalar(select(TrialGrant).where(TrialGrant.job_id == job.id, TrialGrant.status == "reserved"))
    if grant is None:
        return
    collected = session.scalar(select(JobStep.metrics).where(JobStep.job_id == job.id, JobStep.step_key == "collect_comments"))
    comments = int((collected or {}).get("comments_collected") or 0)
    if job.status == "failed" or comments == 0:
        grant.status = "refunded"
    else:
        grant.status = "consumed"
    grant.settled_at = utcnow()


def stats(session: Session, settings: Settings) -> dict[str, Any]:
    by_status = dict(session.execute(select(TrialGrant.status, func.count()).group_by(TrialGrant.status)).all())
    return {
        "per_user": settings.trial_analyses_per_user,
        "max_comments": settings.trial_max_comments,
        "monthly_budget_usd": settings.trial_monthly_budget_usd,
        "month_spend_usd": round(month_spend(session), 2),
        "grants": {key: int(by_status.get(key, 0)) for key in ("reserved", "consumed", "refunded")},
    }
