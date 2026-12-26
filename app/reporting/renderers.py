from __future__ import annotations

import json
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from openpyxl import Workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.citations import describe_citation, describe_citations
from app.analysis.taxonomy import CATEGORY_CARDS
from app.reporting.builder import target_scope
from app.reporting.network_metrics import NODE_METRIC_KEYS, network_overview, node_metrics
from app.reporting.pseudonym import Pseudonymizer
from app.db.models import utcnow
from app.db.models import (
    CommentAnalysisResult,
    CommentNetwork,
    CommentNetworkEdge,
    CommentNetworkNode,
    CommentSnapshot,
    ReportSnapshot,
    ScriptAnalysisResult,
    TranscriptSegment,
)


# Same names as frontend/src/utils.ts; both come from the taxonomy cards.
DATASET_NAMES = {"k-haters": "K-HATERS", "kold": "KOLD", "beep": "BEEP", "k-mhas": "K-MHaS"}
CATEGORY_LABELS = {code: card.name for code, card in CATEGORY_CARDS.items()}

RAG_CONTEXT_LABELS = {
    "complete": "정의·유사 사례 사용",
    "definition_only": "정의 문서만 사용",
    "example_only": "유사 사례만 사용",
    "unavailable": "검색 근거 없음",
    "jev_filtered": "Jev 사전 필터로 혐오 아님 판정 (LLM 미사용)",
}


def _public_view(pseudonymizer: Pseudonymizer | None, report: ReportSnapshot, session: Session, masked: bool | None = None):
    """(payload, comment id, node key, node label, text) mappers, pseudonymized unless masked=False.

    Every reader, the owner included, sees pseudonyms: a screenshot or a downloaded file must never
    put a hate label next to a real account."""
    if masked is None:
        masked = True  # exports: callers pass masked=False only in local single-user mode
    if pseudonymizer is None or not masked:
        return report.payload, (lambda comment_id: comment_id), (lambda key: key), (lambda node: node.label), (lambda text: text)
    scrub = pseudonymizer.mentions(
        session.execute(
            select(CommentSnapshot.author_display_name, CommentSnapshot.author_channel_id, CommentSnapshot.id)
            .join(CommentAnalysisResult, CommentAnalysisResult.comment_snapshot_id == CommentSnapshot.id)
            .where(CommentAnalysisResult.analysis_run_id == report.analysis_run_id)
        ).all()
    )
    return (
        pseudonymizer.report_payload(report.payload, scrub),
        pseudonymizer.comment,
        pseudonymizer.node_key,
        lambda node: Pseudonymizer.label(pseudonymizer.node_key(node.node_key)),
        scrub,
    )


class HtmlReportRenderer:
    def __init__(self, pseudonymizer: Pseudonymizer | None = None) -> None:
        self.pseudonymizer = pseudonymizer
        template_dir = Path(__file__).with_name("templates")
        self.environment = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=select_autoescape(("html", "xml")),
        )
        self.environment.filters["category"] = category_label
        self.environment.filters["citation"] = describe_citation
        self.environment.filters["similar_case"] = similar_case_label
        self.environment.filters["rag_context"] = lambda status: RAG_CONTEXT_LABELS.get(status or "", "상태 미기록")
        self.environment.filters["playback"] = _playback_time
        self.environment.filters["number"] = lambda value: f"{value or 0:,}"
        self.environment.filters["scope_label"] = lambda result: SCOPE_LABELS[target_scope(result)]

    def render(self, session: Session, report: ReportSnapshot, masked: bool | None = None) -> str:
        masked = True if masked is None else masked
        payload, comment_ref, _node_key, author_label, scrub = _public_view(self.pseudonymizer, report, session, masked)
        summary = payload.get("comment_analysis_summary") or {}
        collection = payload.get("collection_summary") or {}
        total = summary.get("total") or 0
        categories = sorted((summary.get("category_distribution") or {}).items(), key=lambda item: item[1], reverse=True)
        hate_comments = [
            (comment, result)
            for comment, result in session.execute(
                select(CommentSnapshot, CommentAnalysisResult)
                .join(CommentAnalysisResult, CommentAnalysisResult.comment_snapshot_id == CommentSnapshot.id)
                .where(CommentAnalysisResult.analysis_run_id == report.analysis_run_id, CommentAnalysisResult.is_hate_speech.is_(True))
                .order_by(func.coalesce(CommentSnapshot.like_count, 0).desc(), CommentSnapshot.collected_at.desc(), CommentSnapshot.id)
            )
        ]
        script_segments = session.execute(
            select(TranscriptSegment, ScriptAnalysisResult)
            .join(ScriptAnalysisResult, ScriptAnalysisResult.transcript_segment_id == TranscriptSegment.id)
            .where(ScriptAnalysisResult.analysis_run_id == report.analysis_run_id)
            .order_by(TranscriptSegment.segment_index)
        ).all()
        return self.environment.get_template("report.html").render(
            report=report,
            payload=payload,
            video=payload.get("video") or {},
            collected=(collection.get("comments_collected") or 0) + (collection.get("replies_collected") or 0),
            summary=summary,
            hate_ratio=_percent(summary.get("hate_speech_count") or 0, total),
            split="group_hate_count" in summary,
            group_ratio=_percent(summary.get("group_hate_count") or 0, total),
            insult_ratio=_percent(summary.get("insult_count") or 0, total),
            categories=[(name, count, _percent(count, total)) for name, count in categories],
            types=_types(categories),
            # Judged comments only: a comment that failed to be judged is not "혐오 아님".
            none_count=max(0, (summary.get("succeeded") if summary.get("succeeded") is not None else total) - ((summary.get("group_hate_count") or 0) + (summary.get("insult_count") or 0) if "group_hate_count" in summary else (summary.get("hate_speech_count") or 0))),
            cited=_cited(hate_comments),
            overview=_overview(report),
            masked=masked and self.pseudonymizer is not None,
            generated_at=utcnow(),
            hate_comments=hate_comments,
            script_summary=payload.get("script_analysis_summary") or {},
            script_segments=script_segments,
            network=_network_overview(session, report),
            config=payload.get("analysis_config") or {},
            comment_ref=comment_ref,
            author_label=author_label,
            scrub=scrub,
        )


SCOPE_LABELS = {"group": "집단 혐오", "individual": "모욕·욕설", "none": "정상"}
TYPE_TONES = ("t1", "t2", "t3", "t4", "t5")


def _types(categories: list[tuple[str, int]]) -> list[dict]:
    """The top five types with the web report's tones; the rest folded into one row.

    A comment can carry several types, so shares are of all type labels, as on the web report."""
    hate_total = sum(count for _, count in categories)
    rows = [{"code": name, "count": count, "pct": _percent(count, hate_total), "tone": tone} for (name, count), tone in zip(categories, TYPE_TONES)]
    rest = categories[len(TYPE_TONES):]
    if rest:
        count = sum(count for _, count in rest)
        rows.append({"code": None, "label": f"기타 {len(rest)}개 유형", "count": count, "pct": _percent(count, hate_total), "tone": "rest"})
    return rows


def _cited(hate_comments) -> list[tuple[str, int]]:
    """Outside sources the hate judgements cited most, counted once per comment (as on the web)."""
    cited: dict[str, int] = {}
    for _comment, result in hate_comments:
        for name in {
            c["short_title"]
            for c in describe_citations(result.definition_docs_used)
            if c.get("short_title") and c.get("source_type") not in (None, "internal_taxonomy")
        }:
            cited[name] = cited.get(name, 0) + 1
    return sorted(cited.items(), key=lambda item: (-item[1], item[0]))[:6]


def _overview(report: ReportSnapshot) -> dict | None:
    """The stored AI overview, if one was written; it is stored with pseudonyms already."""
    stored = (report.payload or {}).get("overview")
    return stored if isinstance(stored, dict) and stored.get("status") == "ready" and stored.get("headline") else None


def similar_case_label(case: dict) -> str:
    """"k-haters:train:22552" -> "K-HATERS 22552번": the dataset and its row, not our document ID."""
    dataset, _, row = str(case.get("doc_id") or "").partition(":")
    name = str(case.get("source_dataset") or dataset)
    if not name:
        return "출처 미기록"
    name = DATASET_NAMES.get(name.lower(), name.upper())
    return f"{name} {row.rsplit(':', 1)[-1]}번" if row else name


def category_label(category: str) -> str:
    return CATEGORY_LABELS.get(category, f"알 수 없는 분류 ({category})")


def _percent(part: int, total: int) -> float:
    return part / total * 100 if total else 0.0


def _playback_time(value) -> str:
    seconds = max(0, int(float(value or 0)))
    hours, minutes, remainder = seconds // 3600, seconds % 3600 // 60, seconds % 60
    return f"{hours}:{minutes:02d}:{remainder:02d}" if hours else f"{minutes}:{remainder:02d}"


def _network_overview(session: Session, report: ReportSnapshot) -> dict | None:
    network = session.scalar(select(CommentNetwork).where(CommentNetwork.analysis_run_id == report.analysis_run_id))
    if network is None:
        return None
    nodes = list(session.scalars(select(CommentNetworkNode).where(CommentNetworkNode.network_id == network.id)))
    edges = list(session.scalars(select(CommentNetworkEdge).where(CommentNetworkEdge.network_id == network.id)))
    # Recomputed from edges so reports built before the degree/strength split stay correct.
    keys = [node.node_key for node in nodes]
    node_values = node_metrics(keys, [(edge.source_node_key, edge.target_node_key) for edge in edges])
    top_authors = sorted(
        (node for node in nodes if node.hate_speech_count),
        key=lambda node: (node.hate_speech_count, node.comment_count, node_values[node.node_key]["degree"]),
        reverse=True,
    )[:10]
    return {
        **network_overview(keys, [(edge.source_node_key, edge.target_node_key, bool(edge.is_hate_speech)) for edge in edges]),
        "hate_nodes": sum(1 for node in nodes if node.hate_speech_count > 0),
        "top_authors": [{"node": node, "metrics": node_values[node.node_key]} for node in top_authors],
    }


class ExcelExporter:
    def __init__(self, pseudonymizer: Pseudonymizer | None = None) -> None:
        self.pseudonymizer = pseudonymizer

    def render(self, session: Session, report: ReportSnapshot, masked: bool | None = None) -> bytes:
        from io import BytesIO

        payload, comment_ref, node_key, author_label, scrub = _public_view(self.pseudonymizer, report, session, masked)

        workbook = Workbook()
        summary = workbook.active
        summary.title = "summary"
        summary.append(["field", "value"])
        for key, value in _flatten(payload):
            summary.append([key, value])

        comments = workbook.create_sheet("comment_analysis")
        comments.append(["youtube_comment_id", "is_reply", "text", "status", "is_hate_speech", "target_scope", "categories", "분석 사유"])
        for comment, result in session.execute(
            select(CommentSnapshot, CommentAnalysisResult)
            .join(CommentAnalysisResult, CommentAnalysisResult.comment_snapshot_id == CommentSnapshot.id)
            .where(CommentAnalysisResult.analysis_run_id == report.analysis_run_id)
        ):
            comments.append([comment_ref(comment.youtube_comment_id), comment.is_reply, scrub(comment.text_original), result.status, result.is_hate_speech, target_scope(result), _json(result.categories), scrub(result.reasoning)])

        scripts = workbook.create_sheet("script_analysis")
        scripts.append(["segment_index", "start_seconds", "end_seconds", "text", "status", "is_hate_speech", "categories", "분석 사유"])
        for segment, result in session.execute(
            select(TranscriptSegment, ScriptAnalysisResult)
            .join(ScriptAnalysisResult, ScriptAnalysisResult.transcript_segment_id == TranscriptSegment.id)
            .where(ScriptAnalysisResult.analysis_run_id == report.analysis_run_id)
        ):
            scripts.append([segment.segment_index, float(segment.start_seconds or 0), float(segment.end_seconds or 0), segment.text, result.status, result.is_hate_speech, _json(result.categories), result.reasoning])

        nodes = workbook.create_sheet("network_nodes")
        nodes.append(["node_key", "label", "comment_count", "hate_speech_count", "hate_speech_ratio", *NODE_METRIC_KEYS])
        network = session.scalar(select(CommentNetwork).where(CommentNetwork.analysis_run_id == report.analysis_run_id))
        if network:
            node_rows = list(session.scalars(select(CommentNetworkNode).where(CommentNetworkNode.network_id == network.id)))
            edge_rows = list(session.scalars(select(CommentNetworkEdge).where(CommentNetworkEdge.network_id == network.id)))
            values = node_metrics([node.node_key for node in node_rows], [(edge.source_node_key, edge.target_node_key) for edge in edge_rows])
            for node in node_rows:
                nodes.append([node_key(node.node_key), author_label(node), node.comment_count, node.hate_speech_count, float(node.hate_speech_ratio), *(values[node.node_key][key] for key in NODE_METRIC_KEYS)])

        edges = workbook.create_sheet("network_edges")
        edges.append(["source_node_key", "target_node_key", "edge_type", "weight", "is_hate_speech"])
        if network:
            for edge in session.scalars(select(CommentNetworkEdge).where(CommentNetworkEdge.network_id == network.id)):
                edges.append([node_key(edge.source_node_key), node_key(edge.target_node_key), edge.edge_type, float(edge.weight), edge.is_hate_speech])

        output = BytesIO()
        workbook.save(output)
        return output.getvalue()


def _flatten(value, prefix=""):
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _flatten(item, f"{prefix}.{key}" if prefix else key)
    else:
        yield prefix, _json(value) if isinstance(value, (list, dict)) else value


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)
