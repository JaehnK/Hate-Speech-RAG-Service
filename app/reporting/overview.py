"""The report's overview: a short reading of the whole report, written once by Claude.

Code counts and the model only reads. Every figure the model may use is computed here into a
fact sheet; the reply must follow a fixed JSON shape, and a check rejects any number that is not
in the fact sheet, internal codes and @handles. The fact sheet holds no account names or ids:
authors are never named, and quoted comments have their @mentions replaced by pseudonyms.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable

import anthropic
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.citations import describe_citations
from app.analysis.taxonomy import CATEGORY_CARDS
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
from app.reporting.builder import target_scope

PROMPT_VERSION = "report-overview-v4"
MODEL = "claude-opus-5-5"
QUOTES = 8
SCENES = 5

SYSTEM_PROMPT = """당신은 '소셜미디어 박사'입니다. 유튜브 댓글 문화와 온라인 혐오표현을 오래 연구했고, 사회연결망 분석에도 밝습니다.
지금은 HATESCOPE라는 서비스가 유튜브 영상 하나의 댓글을 한 줄씩 판정해 만든 보고서를 읽고, 그 보고서 맨 위에 실을 총평을 씁니다.
독자는 이 분야를 공부하는 학생과 연구자, 그리고 일반 시청자입니다. 연구자가 동료에게 설명하듯 차분하고 정확하게 씁니다.

지킬 것
- 숫자는 사실 묶음(facts)에 적힌 값만 그대로 씁니다. 새로 더하거나 나누거나 반올림하지 않습니다. 비율도 facts에 있는 것만 씁니다.
- 천 단위에는 쉼표를 붙입니다(1,300개). 날짜는 facts에 적힌 '2026년 7월 16일' 꼴로 쓰고, 같은 해가 이어지면 '7월 17일'처럼 해를 빼도 됩니다.
- 사람이 아니라 표현을 판정한 보고서입니다. 영상 제작자, 출연자, 댓글 작성자를 '혐오 집단', '악플러'처럼 규정하지 않습니다. 작성자는 이름이나 별칭으로 부르지 않고 '한 작성자'처럼 씁니다.
- 원인을 단정하지 않습니다. '영상 때문에', '선동했다'가 아니라 '같은 날 몰렸다', '함께 나타났다'처럼 관찰한 사실만 씁니다.
- 다른 영상과 비교할 기준이 없으니 '많다', '심각하다' 같은 평가 대신 비율과 개수로 말합니다.
- 댓글을 인용할 때는 멸칭을 그대로 길게 옮기지 말고, 필요하면 '~라는 표현'처럼 짧게 가리킵니다. 영어 코드명(profanity 같은)이나 '@아이디'는 쓰지 않습니다.
- AI 판정이라 틀릴 수 있다는 점, 법적 판단이 아니라는 점을 caveat에 한 문장으로 적습니다.
- 말투는 '~합니다'로 끝나는 짧은 평서문입니다. 느낌표, 이모지, 과장은 쓰지 않습니다.

쓸 것
- headline: 이 댓글창을 한 문장으로 요약합니다. 60자 안팎.
- findings: 보고서에서 읽어낼 수 있는 발견 3~4개. title은 15자 안팎의 명사구, body는 2~3문장입니다. 판정 비율, 유형, 시간 흐름, 답글 연결망, 자막 장면, 많이 인용한 기준 가운데 이 영상에서 두드러진 것을 고릅니다. 같은 내용을 반복하지 않습니다.
- facts에 network가 있으면 발견 하나는 답글 연결망을 사회연결망 분석의 눈으로 읽습니다. 대화에 참여한 작성자 비율, 서로 답글을 주고받은 쌍, 가장 큰 대화 묶음의 크기, 답글이 몰린 작성자와 그 작성자가 받은 혐오 답글, 혐오 판정 댓글이 소수 작성자에게 몰린 정도 가운데 두드러진 것을 씁니다. 작성자는 '답글을 가장 많이 받은 작성자'처럼 순위로만 부릅니다. network.note에 적힌 기록 방식의 한계를 넘어 해석하지 않습니다.
- caveat: 한 문장."""

SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"title": {"type": "string"}, "body": {"type": "string"}},
                "required": ["title", "body"],
                "additionalProperties": False,
            },
        },
        "caveat": {"type": "string"},
    },
    "required": ["headline", "findings", "caveat"],
    "additionalProperties": False,
}


class OverviewRejected(Exception):
    """The model's reply broke a rule twice; the reasons are kept with the report."""


@dataclass(frozen=True)
class Overview:
    headline: str
    findings: list[dict[str, str]]
    caveat: str

    def payload(self) -> dict[str, Any]:
        return {"headline": self.headline, "findings": self.findings, "caveat": self.caveat}


# ---------- fact sheet ----------


def category_name(code: str) -> str:
    card = CATEGORY_CARDS.get(code)
    return card.name if card else "기타"


def _pct(part: int, whole: int) -> float:
    return round(part / whole * 100, 1) if whole else 0.0


def _verdict(result: CommentAnalysisResult) -> str:
    if result.status != "succeeded":
        return "failed"
    return {"group": "group", "individual": "insult"}.get(target_scope(result), "none")


def build_facts(session: Session, report: ReportSnapshot, scrub: Callable[[str | None], str | None]) -> dict[str, Any]:
    rows = session.execute(
        select(CommentSnapshot, CommentAnalysisResult)
        .join(CommentAnalysisResult, CommentAnalysisResult.comment_snapshot_id == CommentSnapshot.id)
        .where(CommentAnalysisResult.analysis_run_id == report.analysis_run_id)
        .order_by(func.coalesce(CommentSnapshot.published_at, CommentSnapshot.collected_at), CommentSnapshot.id)
    ).all()
    verdicts = Counter(_verdict(result) for _c, result in rows)
    judged = sum(verdicts[key] for key in ("group", "insult", "none"))
    flagged = verdicts["group"] + verdicts["insult"]

    categories: Counter[str] = Counter()
    cited: Counter[str] = Counter()
    by_day: dict[str, Counter[str]] = {}
    for comment, result in rows:
        verdict = _verdict(result)
        when = comment.published_at or comment.collected_at
        if when is not None:
            by_day.setdefault(when.date().isoformat(), Counter())[verdict] += 1
        if verdict in {"group", "insult"}:
            categories.update(category_name(code) for code in set(result.categories or []))
            cited.update({
                c["short_title"]
                for c in describe_citations(result.definition_docs_used)
                if c.get("short_title") and c.get("source_type") not in (None, "internal_taxonomy")
            })

    days = [
        {
            "date": _korean_date(day),
            "comments": sum(counts.values()),
            "group_hate": counts["group"],
            "insult": counts["insult"],
            "flagged_pct": _pct(counts["group"] + counts["insult"], counts["group"] + counts["insult"] + counts["none"]),
        }
        for day, counts in sorted(by_day.items())
    ]
    busiest = sorted(range(len(days)), key=lambda i: (-days[i]["comments"], i))[:10]

    quotes = sorted(
        ((comment, result) for comment, result in rows if _verdict(result) in {"group", "insult"}),
        key=lambda row: (-(row[0].like_count or 0), str(row[0].id)),
    )[:QUOTES]

    video = report.payload.get("video") or {}
    return {
        "video": {
            "title": video.get("title") or report.title,
            "channel": video.get("channel_title"),
            "published_at": video.get("published_at"),
            "view_count": video.get("view_count"),
        },
        "comments": {
            "collected": len(rows),
            "judged": judged,
            "failed": verdicts["failed"],
            "group_hate": verdicts["group"],
            "insult": verdicts["insult"],
            "not_hate": verdicts["none"],
            "group_hate_pct": _pct(verdicts["group"], judged),
            "insult_pct": _pct(verdicts["insult"], judged),
            "not_hate_pct": _pct(verdicts["none"], judged),
            "flagged_pct": _pct(flagged, judged),
        },
        "types_among_flagged": [
            {"type": name, "comments": count, "pct_of_flagged": _pct(count, flagged)}
            for name, count in categories.most_common(6)
        ],
        "most_cited_standards": [{"title": title, "comments": count} for title, count in sorted(cited.items(), key=lambda i: (-i[1], i[0]))[:4]],
        "first_comment_day": days[0]["date"] if days else None,
        "last_comment_day": days[-1]["date"] if days else None,
        "days_with_comments": len(days),
        "busiest_days": [days[i] for i in sorted(busiest)],
        "replies": _replies(session, report),
        "network": _network(session, report),
        "script": _script(session, report),
        "top_liked_flagged_comments": [
            {
                "text": _clip(scrub(comment.text_original), 120),
                "likes": comment.like_count or 0,
                "verdict": "집단 혐오" if _verdict(result) == "group" else "모욕·욕설",
                "types": [category_name(code) for code in (result.categories or [])],
                "reasoning": _clip(scrub(result.reasoning), 160),
            }
            for comment, result in quotes
        ],
    }


def _replies(session: Session, report: ReportSnapshot) -> dict[str, Any] | None:
    network = session.scalar(select(CommentNetwork).where(CommentNetwork.analysis_run_id == report.analysis_run_id))
    if network is None:
        return None
    edges = list(session.scalars(select(CommentNetworkEdge).where(CommentNetworkEdge.network_id == network.id)))
    nodes = list(session.scalars(select(CommentNetworkNode).where(CommentNetworkNode.network_id == network.id)))
    replies = [edge for edge in edges if edge.source_node_key != edge.target_node_key]
    reply_count = int(sum(float(edge.weight) for edge in replies))
    hate_replies = int(sum(float(edge.weight) for edge in replies if edge.is_hate_speech))
    received = sorted((int((node.metrics or {}).get("in_strength") or 0) for node in nodes), reverse=True)
    top = received[0] if received else 0
    top5 = sum(received[:5])
    return {
        "authors": len(nodes),
        "replies": reply_count,
        "replies_with_hate": hate_replies,
        "replies_with_hate_pct": _pct(hate_replies, reply_count),
        "most_replied_author_received": top,
        "most_replied_author_share_pct": _pct(top, reply_count),
        "top5_authors_received": top5,
        "top5_authors_share_pct": _pct(top5, reply_count),
    }


def _network(session: Session, report: ReportSnapshot) -> dict[str, Any] | None:
    """The author reply graph read as a social network: who talks with whom, where replies
    gather, and how concentrated the flagged comments are. Authors appear only as ranks."""
    network = session.scalar(select(CommentNetwork).where(CommentNetwork.analysis_run_id == report.analysis_run_id))
    if network is None:
        return None
    nodes = list(session.scalars(select(CommentNetworkNode).where(CommentNetworkNode.network_id == network.id)))
    edges = [
        edge
        for edge in session.scalars(select(CommentNetworkEdge).where(CommentNetworkEdge.network_id == network.id))
        if edge.source_node_key != edge.target_node_key
    ]
    if not nodes:
        return None
    pairs = {(edge.source_node_key, edge.target_node_key) for edge in edges}
    two_way = {frozenset(pair) for pair in pairs if (pair[1], pair[0]) in pairs}
    groups = _components(pairs)
    connected = sum(len(group) for group in groups)

    received: Counter[str] = Counter()
    received_hate: Counter[str] = Counter()
    senders: dict[str, set[str]] = {}
    for edge in edges:
        weight = int(float(edge.weight))
        received[edge.target_node_key] += weight
        if edge.is_hate_speech:
            received_hate[edge.target_node_key] += weight
        senders.setdefault(edge.target_node_key, set()).add(edge.source_node_key)
    by_key = {node.node_key: node for node in nodes}
    hubs = [key for key, count in received.most_common(3) if count > 0]

    hate_counts = sorted((node.hate_speech_count or 0 for node in nodes), reverse=True)
    hate_total = sum(hate_counts)
    hate_writers = sum(1 for count in hate_counts if count > 0)
    top10 = sum(hate_counts[:10])
    return {
        "note": (
            "작성자를 점으로, 답글을 '누가 누구에게'로 이은 연결망입니다. 자기 댓글에 단 답글은 뺐습니다. "
            "유튜브 답글은 모두 그 댓글 묶음의 첫 댓글 작성자를 향하는 것으로 기록되므로, two_way_pairs는 "
            "두 사람이 서로의 댓글 묶음에 답글을 단 경우만 셉니다. 이 값이 작거나 0이어도 대화가 일방적이었다는 뜻은 아닙니다."
        ),
        "authors": len(nodes),
        "authors_in_conversations": connected,
        "authors_in_conversations_pct": _pct(connected, len(nodes)),
        "reply_pairs": len(pairs),
        "two_way_pairs": len(two_way),
        "conversation_groups": len(groups),
        "largest_group_authors": max((len(group) for group in groups), default=0),
        "most_replied_authors": [
            {
                "rank": rank,
                "replies_received": received[key],
                "from_authors": len(senders.get(key, ())),
                "hate_replies_received": received_hate[key],
                "own_comments": by_key[key].comment_count if key in by_key else 0,
                "own_comments_flagged": by_key[key].hate_speech_count if key in by_key else 0,
            }
            for rank, key in enumerate(hubs, start=1)
        ],
        "authors_with_flagged_comments": hate_writers,
        "authors_with_flagged_comments_pct": _pct(hate_writers, len(nodes)),
        "flagged_comments_by_top10_authors": top10,
        "flagged_comments_by_top10_authors_pct": _pct(top10, hate_total),
    }


def _components(pairs: set[tuple[str, str]]) -> list[set[str]]:
    """Groups of authors linked by replies in either direction."""
    links: dict[str, set[str]] = {}
    for source, target in pairs:
        links.setdefault(source, set()).add(target)
        links.setdefault(target, set()).add(source)
    seen: set[str] = set()
    groups: list[set[str]] = []
    for start in links:
        if start in seen:
            continue
        group, stack = set(), [start]
        while stack:
            key = stack.pop()
            if key in group:
                continue
            group.add(key)
            stack.extend(links[key] - group)
        seen |= group
        groups.append(group)
    return groups


def _script(session: Session, report: ReportSnapshot) -> dict[str, Any] | None:
    rows = session.execute(
        select(TranscriptSegment, ScriptAnalysisResult)
        .join(ScriptAnalysisResult, ScriptAnalysisResult.transcript_segment_id == TranscriptSegment.id)
        .where(ScriptAnalysisResult.analysis_run_id == report.analysis_run_id)
        .order_by(TranscriptSegment.segment_index)
    ).all()
    if not rows:
        return None
    flagged = [(segment, result) for segment, result in rows if result.status == "succeeded" and result.is_hate_speech]
    return {
        "segments": len(rows),
        "flagged_segments": len(flagged),
        "flagged_scenes": [
            {
                "at": _clock(float(segment.start_seconds or 0)),
                "text": _clip(segment.text, 100),
                "reasoning": _clip(result.reasoning, 140),
            }
            for segment, result in flagged[:SCENES]
        ],
    }


def _korean_date(iso_day: str) -> str:
    year, month, day = (int(part) for part in iso_day.split("-"))
    return f"{year}년 {month}월 {day}일"


def _clip(text: str | None, limit: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}분 {rest}초"


# ---------- checks ----------

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
CODE = re.compile(r"\b[a-z]+_[a-z_]+\b|\b(?:profanity|gender|identity|insult|group|individual)\b")


def allowed_numbers(facts: Any) -> set[str]:
    found: set[str] = {str(n) for n in range(0, 11)}

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, bool):
            return
        elif isinstance(value, (int, float)):
            found.add(_norm(str(value)))
            if isinstance(value, float) and value.is_integer():
                found.add(str(int(value)))
        elif isinstance(value, str):
            found.update(_norm(token) for token in NUMBER.findall(value))
            # Dates may be written as "2025년 3월 4일": allow each part without leading zeros.
            for part in re.findall(r"\d+", value):
                found.add(str(int(part)))

    walk(facts)
    return found


def _norm(token: str) -> str:
    token = token.replace(",", "")
    if "." in token:
        token = token.rstrip("0").rstrip(".")
    return token


def problems(overview: dict[str, Any], facts: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    findings = overview.get("findings") or []
    if not 3 <= len(findings) <= 4:
        issues.append(f"findings는 3~4개여야 하는데 {len(findings)}개입니다.")
    texts = [overview.get("headline", ""), overview.get("caveat", "")]
    texts += [part for finding in findings for part in (finding.get("title", ""), finding.get("body", ""))]
    if not all(text.strip() for text in texts):
        issues.append("비어 있는 항목이 있습니다.")
    allowed = allowed_numbers(facts)
    strays = sorted({_norm(token) for text in texts for token in NUMBER.findall(text)} - allowed)
    if strays:
        issues.append(f"사실 묶음에 없는 숫자를 썼습니다: {', '.join(strays)}. facts에 적힌 값만 그대로 쓰세요.")
    codes = sorted({match.group(0) for text in texts for match in CODE.finditer(text)})
    if codes:
        issues.append(f"영어 코드명을 썼습니다: {', '.join(codes)}. 한국어 이름으로 바꾸세요.")
    if any("@" in text for text in texts):
        issues.append("'@'로 시작하는 아이디를 썼습니다. 작성자를 가리키지 마세요.")
    return issues


# ---------- generation ----------


def write_overview(facts: dict[str, Any], api_key: str, client: Any = None) -> tuple[Overview, dict[str, Any]]:
    """Ask Claude for the overview, retrying once with the reasons if a check fails."""
    client = client or anthropic.Anthropic(api_key=api_key, timeout=180.0)
    usage: dict[str, int] = {}
    issues: list[str] = []
    for _attempt in range(2):
        # A retry is a fresh one-turn request that names what to fix, so no earlier turn is replayed.
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": _request(facts, issues)}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=["server-side-fallback-2026-07-01"],
            # The installed SDK types only the list form, so the routing-by-category form goes as raw body.
            extra_body={"fallbacks": "default"},
        )
        for key in ("input_tokens", "output_tokens"):
            usage[key] = usage.get(key, 0) + int(getattr(response.usage, key, 0) or 0)
        if response.stop_reason == "refusal":
            raise OverviewRejected("refusal")
        text = next((block.text for block in response.content if block.type == "text"), "")
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            data, issues = None, ["JSON으로 읽을 수 없었습니다."]
        else:
            issues = problems(data, facts)
        if data is not None and not issues:
            meta = {"model": response.model, "prompt_version": PROMPT_VERSION, "usage": usage}
            findings = [{"title": f["title"].strip(), "body": f["body"].strip()} for f in data["findings"]]
            return Overview(data["headline"].strip(), findings, data["caveat"].strip()), meta
    raise OverviewRejected("; ".join(issues))


def _request(facts: dict[str, Any], issues: list[str]) -> str:
    retry = ("\n\n먼저 쓴 총평에 다음 문제가 있었습니다. 이번에는 피해서 써 주세요.\n- " + "\n- ".join(issues)) if issues else ""
    return (
        "아래는 이 보고서에서 코드로 계산한 사실 묶음입니다. 이것만 근거로 총평을 써 주세요.\n"
        "- comments.*_pct는 판정을 마친 댓글(judged) 대비 비율입니다.\n"
        "- types_among_flagged는 혐오로 판정한 댓글(집단 혐오+모욕·욕설) 안에서 유형별 개수이며, 한 댓글이 여러 유형에 들 수 있습니다.\n"
        "- days_with_comments는 댓글이 하나라도 달린 날의 수이지 첫날부터 마지막 날까지의 기간이 아닙니다. busiest_days는 댓글이 가장 많았던 날들을 날짜순으로 적은 것입니다.\n"
        "- replies는 답글 연결망입니다. most_replied_author_share_pct는 가장 많은 답글을 받은 한 작성자에게 달린 답글의 비율입니다.\n"
        "- script가 null이면 자막이 없던 영상입니다. replies가 null이면 답글 연결망이 없습니다.\n\n"
        f"<facts>\n{json.dumps(facts, ensure_ascii=False, indent=1)}\n</facts>"
        + retry
    )
