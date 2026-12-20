from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal
from uuid import UUID

import anthropic
from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import trial
from app.analysis.citations import describe_citations
from app.auth.http import AuthResolver, require_csrf
from app.auth.crypto import KeyEncryptionService
from app.auth.services import decrypt_api_keys_for_job
from app.core.config import Settings
from app.core.errors import DomainError
from app.db.models import (
    AnalysisJob,
    AnalysisRun,
    CommentAnalysisResult,
    CommentNetwork,
    CommentNetworkEdge,
    CommentNetworkNode,
    CommentSnapshot,
    ReportSnapshot,
    ScriptAnalysisResult,
    TranscriptSegment,
    utcnow,
)
from app.reporting.builder import target_scope
from app.reporting.exports import ExportService
from app.reporting.overview import PROMPT_VERSION, OverviewRejected, build_facts, write_overview
from app.reporting.pseudonym import MentionRewriter, Pseudonymizer
from app.reporting.renderers import HtmlReportRenderer


OVERVIEW_RETRY_AFTER = timedelta(hours=6)


class SharingRequest(BaseModel):
    is_shared: bool


class ExportRequest(BaseModel):
    format: str
    reveal: bool = False  # owner only: real authors in the file


def build_reports_router(get_session: Callable[[], Iterator[Session]], settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/reports", tags=["reports"])
    SessionDependency = Annotated[Session, Depends(get_session)]
    pseudonymizer = Pseudonymizer.from_settings(settings)
    export_service = ExportService(pseudonymizer)
    resolver = AuthResolver(settings)

    @router.get("/public")
    def get_public_reports(session: SessionDependency, limit: int = Query(12, ge=1, le=50), cursor: int = Query(0, ge=0)) -> dict[str, Any]:
        rows = list(
            session.scalars(
                select(ReportSnapshot)
                .where(ReportSnapshot.is_public_sample.is_(True), ReportSnapshot.deleted_at.is_(None))
                .order_by(ReportSnapshot.created_at.desc(), ReportSnapshot.id)
            )
        )
        page = rows[cursor : cursor + limit]
        return _page([_report_list_payload(report) for report in page], cursor, limit, len(rows))

    @router.delete("/{report_id}")
    def delete_report(report_id: UUID, request: Request, response: Response, session: SessionDependency) -> dict[str, Any]:
        """Owner only. A soft delete: the report and its job get deleted_at and vanish from every
        read path, but the rows stay in the database."""
        if settings.auth_configured:
            require_csrf(request, settings)
            user = resolver.required(request, response, session)
        report = _report(session, report_id)
        if settings.auth_configured and report.owner_user_id != user.id:
            raise DomainError("REPORT_FORBIDDEN", "이 보고서를 삭제할 권한이 없습니다.", status_code=403)
        now = utcnow()
        report.deleted_at = now
        report.is_shared = False
        run = session.get(AnalysisRun, report.analysis_run_id)
        job = session.get(AnalysisJob, run.job_id) if run else None
        if job is not None:
            job.deleted_at = now
        session.flush()
        return {"report_id": str(report.id), "deleted": True}

    @router.put("/{report_id}/sharing")
    def set_sharing(report_id: UUID, body: SharingRequest, request: Request, response: Response, session: SessionDependency) -> dict[str, Any]:
        """Owner only: turn link sharing on or off."""
        if settings.auth_configured:
            require_csrf(request, settings)
            user = resolver.required(request, response, session)
        report = _report(session, report_id)
        if settings.auth_configured and report.owner_user_id != user.id:
            raise DomainError("REPORT_FORBIDDEN", "이 보고서의 공유 설정을 바꿀 권한이 없습니다.", status_code=403)
        report.is_shared = body.is_shared
        session.flush()
        return {"report_id": str(report.id), "is_shared": report.is_shared}

    @router.get("/{report_id}")
    def get_report(report_id: UUID, request: Request, response: Response, session: SessionDependency, reveal: bool = False) -> dict[str, Any]:
        report, masked = _report_access(session, report_id, request, response, settings, resolver, reveal)
        return {
            "report_id": str(report.id),
            "analysis_run_id": str(report.analysis_run_id),
            "status": report.status,
            "title": report.title,
            "created_at": report.created_at,
            "is_public_sample": report.is_public_sample,
            "is_shared": report.is_shared,
            "can_manage": _is_owner(session, report, request, response, settings, resolver),
            "authors_revealed": not masked,
            **_without_overview(pseudonymizer.report_payload(report.payload, _mentions(session, report, pseudonymizer)) if masked else report.payload),
            "links": {
                "comments": f"/api/reports/{report.id}/comments",
                "script_segments": f"/api/reports/{report.id}/script-segments",
                "network": f"/api/reports/{report.id}/network",
                "page": f"/reports/{report.id}",
            },
        }

    @router.get("/{report_id}/overview")
    def get_overview(report_id: UUID, request: Request, response: Response, session: SessionDependency) -> dict[str, Any]:
        """The report's overview, written by Claude on first request and kept with the report.

        It is billed to the report owner's Anthropic key (the server key for unowned reports).
        The row is locked while it is written, so a second visitor waits instead of paying twice.
        """
        report = _authorized_report(session, report_id, request, response, settings, resolver)
        stored = _current_overview(report)
        if stored is not None:
            return _overview_response(stored)
        api_key = _overview_key(session, report, settings) if _overview_wanted(session, report) else None
        if not api_key:
            return {"status": "unavailable"}
        locked = session.get(ReportSnapshot, report.id, with_for_update=True, populate_existing=True)
        stored = _current_overview(locked)
        if stored is not None:
            return _overview_response(stored)
        facts = build_facts(session, locked, _mentions(session, locked, pseudonymizer))
        try:
            overview, meta = write_overview(facts, api_key)
            entry = {"status": "ready", **overview.payload(), **meta, "created_at": utcnow().isoformat()}
        except OverviewRejected as exc:
            entry = {"status": "failed", "prompt_version": PROMPT_VERSION, "reason": str(exc)[:500], "created_at": utcnow().isoformat()}
        except anthropic.APIError:
            # A bad key or an outage is not the report's fault: keep nothing, try again next visit.
            return {"status": "unavailable"}
        locked.payload = {**locked.payload, "overview": entry}
        return _overview_response(entry)

    @router.get("/{report_id}/comments")
    def get_comments(
        report_id: UUID,
        request: Request,
        response: Response,
        session: SessionDependency,
        limit: int = Query(50, ge=1, le=200),
        cursor: int = Query(0, ge=0),
        is_hate_speech: bool | None = None,
        result_status: str | None = Query(None, alias="status"),
        category: str | None = None,
        author_channel_id: str | None = None,
        scope: Literal["group", "individual"] | None = None,
        sort: Literal["collected_at", "like_count"] = "collected_at",
        reveal: bool = False,
    ) -> dict[str, Any]:
        report, masked = _report_access(session, report_id, request, response, settings, resolver, reveal)
        statement = (
            select(CommentSnapshot, CommentAnalysisResult)
            .join(CommentAnalysisResult, CommentAnalysisResult.comment_snapshot_id == CommentSnapshot.id)
            .where(CommentAnalysisResult.analysis_run_id == report.analysis_run_id)
        )
        if sort == "like_count":
            statement = statement.order_by(
                func.coalesce(CommentSnapshot.like_count, 0).desc(),
                CommentSnapshot.collected_at.desc(),
                CommentSnapshot.id,
            )
        else:
            statement = statement.order_by(CommentSnapshot.collected_at, CommentSnapshot.id)
        rows = session.execute(statement).all()
        # Public samples hide who wrote what: authors and comment IDs go out as pseudonyms (the
        # author filter takes the pseudonym too), so a hate label never points at a real account.
        anonymous = pseudonymizer if masked else None

        def author_of(comment: CommentSnapshot) -> str | None:
            return anonymous.author(comment.author_channel_id, comment.id) if anonymous else comment.author_channel_id

        scrub = anonymous.mentions((c.author_display_name, c.author_channel_id, c.id) for c, _ in rows) if anonymous else None
        filtered = [
            (comment, result)
            for comment, result in rows
            if (is_hate_speech is None or result.is_hate_speech == is_hate_speech)
            and (result_status is None or result.status == result_status)
            and (category is None or category in (result.categories or []))
            and (author_channel_id is None or author_of(comment) == author_channel_id)
            and (scope is None or target_scope(result) == scope)
        ]
        page = filtered[cursor : cursor + limit]
        return _page([_comment_payload(*row, anonymous, scrub) for row in page], cursor, limit, len(filtered))

    @router.get("/{report_id}/comment-lines")
    def get_comment_lines(report_id: UUID, request: Request, response: Response, session: SessionDependency) -> dict[str, Any]:
        """Every comment as one light line (date, length, verdict) plus the most cited standards.

        The report draws all comments at once and ranks the cited sources, which would otherwise
        mean paging through every comment with its full evidence. Nothing here identifies anyone.
        """
        report = _authorized_report(session, report_id, request, response, settings, resolver)
        rows = session.execute(
            select(CommentSnapshot.published_at, CommentSnapshot.collected_at, CommentSnapshot.text_original, CommentAnalysisResult)
            .join(CommentAnalysisResult, CommentAnalysisResult.comment_snapshot_id == CommentSnapshot.id)
            .where(CommentAnalysisResult.analysis_run_id == report.analysis_run_id)
            .order_by(func.coalesce(CommentSnapshot.published_at, CommentSnapshot.collected_at), CommentSnapshot.id)
        ).all()
        cited: dict[str, int] = {}
        lines = []
        for published_at, collected_at, text, result in rows:
            verdict = "failed" if result.status != "succeeded" else {"group": "group", "individual": "insult"}.get(target_scope(result), "none")
            lines.append([(published_at or collected_at).isoformat() if (published_at or collected_at) else None, len(text or ""), verdict])
            if verdict in {"group", "insult"}:
                # Count each source once per comment, by its short name.
                # Standards only: taxonomy cards are recorded with a source id too, but they are the
                # classifier's own rules, not outside sources.
                for name in {
                    c["short_title"]
                    for c in describe_citations(result.definition_docs_used)
                    if c.get("short_title") and c.get("source_type") not in (None, "internal_taxonomy")
                }:
                    cited[name] = cited.get(name, 0) + 1
        top = sorted(cited.items(), key=lambda item: (-item[1], item[0]))[:6]
        return {"lines": lines, "citations": [{"title": title, "count": count} for title, count in top]}

    @router.get("/{report_id}/script-segments")
    def get_script_segments(
        report_id: UUID,
        request: Request,
        response: Response,
        session: SessionDependency,
        limit: int = Query(50, ge=1, le=200),
        cursor: int = Query(0, ge=0),
        is_hate_speech: bool | None = None,
        result_status: str | None = Query(None, alias="status"),
    ) -> dict[str, Any]:
        report = _authorized_report(session, report_id, request, response, settings, resolver)
        rows = session.execute(
            select(TranscriptSegment, ScriptAnalysisResult)
            .join(ScriptAnalysisResult, ScriptAnalysisResult.transcript_segment_id == TranscriptSegment.id)
            .where(ScriptAnalysisResult.analysis_run_id == report.analysis_run_id)
            .order_by(TranscriptSegment.segment_index)
        ).all()
        filtered = [
            (segment, result)
            for segment, result in rows
            if (is_hate_speech is None or result.is_hate_speech == is_hate_speech)
            and (result_status is None or result.status == result_status)
        ]
        page = filtered[cursor : cursor + limit]
        return _page([_script_payload(*row) for row in page], cursor, limit, len(filtered))

    @router.get("/{report_id}/network")
    def get_network(report_id: UUID, request: Request, response: Response, session: SessionDependency, reveal: bool = False) -> dict[str, Any]:
        report, masked = _report_access(session, report_id, request, response, settings, resolver, reveal)
        network = session.scalar(select(CommentNetwork).where(CommentNetwork.analysis_run_id == report.analysis_run_id))
        if network is None:
            raise DomainError("NETWORK_NOT_FOUND", "댓글 네트워크가 없습니다.", status_code=404)
        nodes = list(session.scalars(select(CommentNetworkNode).where(CommentNetworkNode.network_id == network.id)))
        edges = list(session.scalars(select(CommentNetworkEdge).where(CommentNetworkEdge.network_id == network.id)))
        key = pseudonymizer.node_key if masked else (lambda value: value)
        return {
            "network_id": str(network.id),
            "status": network.status,
            "graph_type": network.graph_type,
            "directed": network.directed,
            "summary": network.summary,
            "nodes": [
                {
                    "node_key": key(node.node_key),
                    "node_type": node.node_type,
                    "label": Pseudonymizer.label(key(node.node_key)) if masked else node.label,
                    "comment_count": node.comment_count,
                    "hate_speech_count": node.hate_speech_count,
                    "hate_speech_ratio": float(node.hate_speech_ratio),
                    "metrics": node.metrics,
                }
                for node in nodes
            ],
            "edges": [
                {
                    "source_node_key": key(edge.source_node_key),
                    "target_node_key": key(edge.target_node_key),
                    "edge_type": edge.edge_type,
                    "weight": float(edge.weight),
                    "is_hate_speech": edge.is_hate_speech,
                }
                for edge in edges
            ],
        }

    @router.post("/{report_id}/exports", status_code=status.HTTP_202_ACCEPTED)
    def create_export(report_id: UUID, body: ExportRequest, request: Request, response: Response, session: SessionDependency) -> dict[str, Any]:
        if settings.auth_configured:
            require_csrf(request, settings)
        report = _report(session, report_id)
        if settings.auth_configured and not report.is_public_sample:
            user = resolver.required(request, response, session)
            if report.owner_user_id != user.id:
                raise DomainError("REPORT_FORBIDDEN", "이 보고서의 export를 생성할 권한이 없습니다.", status_code=403)
        # Public samples are exportable anonymously; reuse the last file so anonymous traffic renders each format once.
        export = export_service.latest_succeeded(session, report, body.format) if report.is_public_sample else None
        # Downloads carry pseudonyms like every view unless the owner asks for real authors
        # (the owner check is above); the local single-user mode keeps real authors.
        masked = report.is_public_sample or (settings.auth_configured and not body.reveal)
        export = export or export_service.create(session, report, body.format, masked)
        return {
            "export_id": str(export.id),
            "report_id": str(report.id),
            "format": export.format,
            "status": export.status,
            "status_url": f"/api/exports/{export.id}",
        }

    return router


def build_report_pages_router(get_session: Callable[[], Iterator[Session]], settings: Settings) -> APIRouter:
    router = APIRouter(tags=["report-pages"])
    SessionDependency = Annotated[Session, Depends(get_session)]
    renderer = HtmlReportRenderer(Pseudonymizer.from_settings(settings))
    resolver = AuthResolver(settings)

    @router.get("/reports/{report_id}", response_class=HTMLResponse)
    def report_page(report_id: UUID, request: Request, response: Response, session: SessionDependency, reveal: bool = False) -> str:
        report, masked = _report_access(session, report_id, request, response, settings, resolver, reveal)
        return renderer.render(session, report, masked)

    return router


def _report(session: Session, report_id: UUID) -> ReportSnapshot:
    report = session.get(ReportSnapshot, report_id)
    if report is None or report.deleted_at is not None:
        raise DomainError("REPORT_NOT_FOUND", "보고서를 찾을 수 없습니다.", status_code=404)
    return report


def _authorized_report(
    session: Session,
    report_id: UUID,
    request: Request,
    response: Response,
    settings: Settings,
    resolver: AuthResolver,
) -> ReportSnapshot:
    return _report_access(session, report_id, request, response, settings, resolver)[0]


def _report_access(
    session: Session,
    report_id: UUID,
    request: Request,
    response: Response,
    settings: Settings,
    resolver: AuthResolver,
    reveal: bool = False,
) -> tuple[ReportSnapshot, bool]:
    """The report and whether its authors must be pseudonymized for this reader.

    Public samples are open to all; a shared report is open to anyone with the link; anything else
    is for the owner alone. Authors are pseudonymized by default for every reader, so a screenshot
    never puts a hate label next to a real account. Only the owner can ask for real authors
    (reveal), and never on a public sample. The local single-user mode always reads real authors.
    """
    report = _report(session, report_id)
    if report.is_public_sample:
        return report, True
    if not settings.auth_configured:
        return report, False
    if report.is_shared:
        user = resolver.optional(request, response, session) if reveal else None
        return report, not (user is not None and report.owner_user_id == user.id)
    user = resolver.required(request, response, session)
    if report.owner_user_id != user.id:
        raise DomainError("REPORT_FORBIDDEN", "이 보고서를 조회할 권한이 없습니다.", status_code=403)
    return report, not reveal


def _is_owner(session: Session, report: ReportSnapshot, request: Request, response: Response, settings: Settings, resolver: AuthResolver) -> bool:
    if not settings.auth_configured:
        return True
    user = resolver.optional(request, response, session)
    return user is not None and report.owner_user_id == user.id


def _without_overview(payload: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if key != "overview"}


def _current_overview(report: ReportSnapshot) -> dict[str, Any] | None:
    """The stored overview if it is still good to serve; a failed one is retried after a while."""
    stored = (report.payload or {}).get("overview")
    if not isinstance(stored, dict) or stored.get("prompt_version") != PROMPT_VERSION:
        return None
    if stored.get("status") == "failed":
        try:
            failed_at = datetime.fromisoformat(stored["created_at"])
        except (KeyError, TypeError, ValueError):
            return None
        return stored if utcnow() - failed_at < OVERVIEW_RETRY_AFTER else None
    return stored


def _overview_response(entry: dict[str, Any]) -> dict[str, Any]:
    if entry.get("status") != "ready":
        return {"status": "unavailable"}
    return {key: entry[key] for key in ("status", "headline", "findings", "caveat", "model", "created_at") if key in entry}


def _overview_wanted(session: Session, report: ReportSnapshot) -> bool:
    """False only when the job was started with the overview switched off (older jobs had no switch)."""
    run = session.get(AnalysisRun, report.analysis_run_id)
    job = session.get(AnalysisJob, run.job_id) if run else None
    return job is None or (job.request_options or {}).get("overview", True) is not False


def _overview_key(session: Session, report: ReportSnapshot, settings: Settings) -> str | None:
    if report.owner_user_id is None:
        return settings.llm_api_key or None
    run = session.get(AnalysisRun, report.analysis_run_id)
    if trial.is_trial(session.get(AnalysisJob, run.job_id) if run else None):
        return settings.llm_api_key or None  # free trial reports: the server writes the overview too
    if not settings.api_key_encryption_key:
        return None
    try:
        keys = decrypt_api_keys_for_job(session, report.owner_user_id, KeyEncryptionService(settings.api_key_encryption_key))
    except DomainError:
        return None
    return keys.get("anthropic") or None


def _report_list_payload(report: ReportSnapshot) -> dict[str, Any]:
    summary = report.payload.get("comment_analysis_summary", {})
    collection = report.payload.get("collection_summary", {})
    video = report.payload.get("video", {})
    total = int(summary.get("succeeded") or summary.get("total") or 0)
    # Reports built since prompt v0.7 count group hate separately from insults; the list shows
    # group hate when available so it matches the report page.
    hate_count = int(summary.get("group_hate_count", summary.get("hate_speech_count")) or 0)
    categories = summary.get("category_distribution") or {}
    return {
        "report_id": str(report.id),
        "youtube_video_id": report.payload.get("youtube_video_id"),
        "status": report.status,
        "created_at": report.created_at,
        "title": video.get("title") or report.title,
        "channel_title": video.get("channel_title"),
        "thumbnail_url": video.get("thumbnail_url"),
        "comments_collected": int(collection.get("comments_collected") or 0) + int(collection.get("replies_collected") or 0),
        "transcript_available": bool(collection.get("transcript_available")),
        "hate_speech_ratio": hate_count / total * 100 if total else 0,
        "top_categories": [name for name, _count in sorted(categories.items(), key=lambda item: item[1], reverse=True)[:3]],
    }


def _analysis_payload(result) -> dict[str, Any]:
    return {
        "status": result.status,
        "is_hate_speech": result.is_hate_speech,
        "categories": result.categories,
        "target_scope": target_scope(result),
        "target_group": result.target_group,
        "hate_type": result.hate_type,
        "reasoning": result.reasoning,
        "rag_context_status": result.rag_context_status,
        "similar_cases_used": result.similar_cases_used,
        "definition_docs_used": describe_citations(result.definition_docs_used),
    }


def _mentions(session: Session, report: ReportSnapshot, pseudonymizer: Pseudonymizer) -> MentionRewriter:
    rows = session.execute(
        select(CommentSnapshot.author_display_name, CommentSnapshot.author_channel_id, CommentSnapshot.id)
        .join(CommentAnalysisResult, CommentAnalysisResult.comment_snapshot_id == CommentSnapshot.id)
        .where(CommentAnalysisResult.analysis_run_id == report.analysis_run_id)
    ).all()
    return pseudonymizer.mentions(rows)


def _comment_payload(comment, result, anonymous: Pseudonymizer | None = None, scrub: MentionRewriter | None = None) -> dict[str, Any]:
    analysis = _analysis_payload(result)
    text = comment.text_original
    if scrub:
        text = scrub(text)
        analysis = {**analysis, "reasoning": scrub(analysis["reasoning"]), "target_group": scrub(analysis["target_group"])}
    if anonymous:
        author = anonymous.author(comment.author_channel_id, comment.id)
        identity = {
            "youtube_comment_id": anonymous.comment(comment.youtube_comment_id),
            "parent_youtube_comment_id": anonymous.comment(comment.parent_youtube_comment_id),
            "author_display_name": Pseudonymizer.label(author),
            "author_channel_id": author,
        }
    else:
        identity = {
            "youtube_comment_id": comment.youtube_comment_id,
            "parent_youtube_comment_id": comment.parent_youtube_comment_id,
            "author_display_name": comment.author_display_name,
            "author_channel_id": comment.author_channel_id,
        }
    return {
        "comment_snapshot_id": str(comment.id),
        "is_reply": comment.is_reply,
        **identity,
        "text_original": text,
        "like_count": comment.like_count,
        "published_at": comment.published_at,
        "analysis": analysis,
    }


def _script_payload(segment, result) -> dict[str, Any]:
    return {
        "segment_id": str(segment.id),
        "segment_index": segment.segment_index,
        "start_seconds": float(segment.start_seconds or 0),
        "end_seconds": float(segment.end_seconds or 0),
        "text": segment.text,
        "analysis": _analysis_payload(result),
    }


def _page(items: list, cursor: int, limit: int, total: int) -> dict[str, Any]:
    next_cursor = cursor + limit if cursor + limit < total else None
    return {"items": items, "total": total, "next_cursor": next_cursor, "has_more": next_cursor is not None}
