"""Cookieless visit counting and the visit → analysis funnel.

A visitor is sha256(today's salt + IP + User-Agent). The salt is random, lives in the
database for one day and is then deleted, so a stored hash cannot be traced back to an
IP once the day is over. Each visitor is stored at most once per day and kind.
"""

import hashlib
import re
import secrets
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from fastapi import Request
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import AnalysisJob, SiteEvent, User, VisitSalt


KST = ZoneInfo("Asia/Seoul")
KINDS = ("visit", "preview")
OWN_HOSTS = {"hatescope.jaehunk.com", "haterag.jaehunk.com"}
BOT_UA = re.compile(
    r"bot|crawl|spider|slurp|yeti|daum|preview|headless|lighthouse|pagespeed|python|curl|wget|httpx|"
    r"go-http|java/|okhttp|axios|node-fetch|facebookexternalhit|embedly|whatsapp|kakaotalk-scrap",
    re.IGNORECASE,
)
SOURCE_TOKEN = re.compile(r"[^a-z0-9._-]+")


def today() -> date:
    return datetime.now(KST).date()


def client_ip(request: Request) -> str | None:
    """The first X-Forwarded-For entry (the proxies append theirs after it), else the peer."""
    forwarded = request.headers.get("x-forwarded-for", "")
    first = forwarded.split(",")[0].strip()
    if first:
        return first
    return request.client.host if request.client else None


def is_bot(user_agent: str | None) -> bool:
    return not user_agent or bool(BOT_UA.search(user_agent))


def clean_path(path: str | None) -> str | None:
    if not path:
        return None
    path = path.split("?")[0].split("#")[0]
    return path[:255] if path.startswith("/") else None


def clean_source(source: str | None, own_hosts: set[str] = OWN_HOSTS) -> str | None:
    """A referrer URL becomes its host; a campaign tag (utm_source, ref) is kept as a short token."""
    if not source:
        return None
    source = source.strip()[:500]
    if "://" in source:
        host = (urlsplit(source).hostname or "").lower().removeprefix("www.").removeprefix("m.")
        return host[:255] if host and host not in own_hosts else None
    token = SOURCE_TOKEN.sub("", source.lower())[:40]
    return token or None


def daily_salt(session: Session, day: date) -> str:
    salt = session.get(VisitSalt, day)
    if salt is not None:
        return salt.salt
    try:
        with session.begin_nested():
            session.add(VisitSalt(day=day, salt=secrets.token_hex(32)))
    except IntegrityError:
        pass  # another instance made today's salt first
    session.execute(delete(VisitSalt).where(VisitSalt.day < day))
    return session.get(VisitSalt, day, populate_existing=True).salt


def record(session: Session, request: Request, kind: str, path: str | None = None, source: str | None = None) -> bool:
    """Count this visitor once today for this kind. False when skipped (a bot) or already counted."""
    user_agent = request.headers.get("user-agent")
    if kind not in KINDS or is_bot(user_agent):
        return False
    day = today()
    visitor = hashlib.sha256(f"{daily_salt(session, day)}|{client_ip(request)}|{user_agent}".encode()).hexdigest()
    if session.scalar(select(SiteEvent.id).where(SiteEvent.day == day, SiteEvent.visitor == visitor, SiteEvent.kind == kind)):
        return False
    try:
        with session.begin_nested():
            session.add(SiteEvent(day=day, visitor=visitor, kind=kind, path=clean_path(path), referrer=clean_source(source)))
    except IntegrityError:
        return False
    return True


def funnel(session: Session, days: int = 30) -> dict[str, Any]:
    """Per KST day: visitors → previewers → signups → analyses started → analyses finished."""
    end = today()
    start = end - timedelta(days=days - 1)
    rows: dict[date, dict[str, int]] = {
        start + timedelta(days=offset): {"visitors": 0, "previewers": 0, "signups": 0, "analyses": 0, "trial_analyses": 0, "finished": 0}
        for offset in range(days)
    }

    for day, kind, count in session.execute(
        select(SiteEvent.day, SiteEvent.kind, func.count()).where(SiteEvent.day >= start).group_by(SiteEvent.day, SiteEvent.kind)
    ):
        if day in rows:
            rows[day]["visitors" if kind == "visit" else "previewers"] += int(count)

    since = datetime.combine(start, datetime.min.time(), KST)
    for (created_at,) in session.execute(select(User.created_at).where(User.created_at >= since)):
        _bump(rows, created_at, "signups")
    jobs = select(AnalysisJob.created_at, AnalysisJob.status, AnalysisJob.request_options).where(
        AnalysisJob.created_at >= since, AnalysisJob.user_id.is_not(None)
    )
    for created_at, status, options in session.execute(jobs):
        _bump(rows, created_at, "analyses")
        if (options or {}).get("funding") == "trial":
            _bump(rows, created_at, "trial_analyses")
        if status in ("succeeded", "partial_success"):
            _bump(rows, created_at, "finished")

    totals = {key: sum(row[key] for row in rows.values()) for key in next(iter(rows.values()))}
    visitors = totals["visitors"]
    totals["preview_rate"] = _rate(totals["previewers"], visitors)
    totals["signup_rate"] = _rate(totals["signups"], visitors)
    totals["analysis_rate"] = _rate(totals["analyses"], visitors)
    return {
        "days": days,
        "timezone": "Asia/Seoul",
        "totals": totals,
        "daily": [{"day": day.isoformat(), **row} for day, row in sorted(rows.items(), reverse=True)],
        "landing_pages": _top(session, SiteEvent.path, start),
        "sources": _top(session, SiteEvent.referrer, start),
    }


def _bump(rows: dict[date, dict[str, int]], created_at: datetime, key: str) -> None:
    if created_at.tzinfo is None:  # SQLite hands back naive UTC
        created_at = created_at.replace(tzinfo=ZoneInfo("UTC"))
    day = created_at.astimezone(KST).date()
    if day in rows:
        rows[day][key] += 1


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole * 100, 1) if whole else None


def _top(session: Session, column, start: date, limit: int = 10) -> list[dict[str, Any]]:
    statement = (
        select(column, func.count())
        .where(SiteEvent.kind == "visit", SiteEvent.day >= start, column.is_not(None))
        .group_by(column)
        .order_by(func.count().desc())
        .limit(limit)
    )
    return [{"value": value, "visitors": int(count)} for value, count in session.execute(statement)]
