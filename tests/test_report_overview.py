import json
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

import app.api.reports as reports_api
from app.db.models import AnalysisJob, AnalysisRun, CommentSnapshot, ReportSnapshot
from app.reporting.overview import PROMPT_VERSION, Overview, OverviewRejected, allowed_numbers, problems, write_overview
from tests.test_reporting_operations import _app, _seed_report

FACTS = {
    "video": {"title": "2024 총선 토론", "published_at": "2024-03-05T10:00:00+00:00", "view_count": 12000},
    "comments": {"judged": 1301, "group_hate": 366, "group_hate_pct": 28.1, "not_hate_pct": 40.0},
    "busiest_days": [{"date": "2024-03-06", "comments": 57}],
}


def _overview(**overrides):
    value = {
        "headline": "판정한 댓글 1,301개 중 366개가 집단 혐오입니다.",
        "findings": [
            {"title": "집단 혐오 비율", "body": "집단 혐오는 28.1%입니다."},
            {"title": "몰린 날", "body": "3월 6일에 57개가 달렸습니다."},
            {"title": "혐오 아님", "body": "혐오 아님은 40%입니다."},
        ],
        "caveat": "AI 판정이라 틀릴 수 있고 법적 판단이 아닙니다.",
    }
    return {**value, **overrides}


def test_numbers_must_come_from_the_facts() -> None:
    allowed = allowed_numbers(FACTS)
    assert {"1301", "366", "28.1", "40", "2024", "3", "6", "57", "12000"} <= allowed

    assert problems(_overview(), FACTS) == []
    stray = problems(_overview(headline="댓글의 31.5%가 혐오입니다."), FACTS)
    assert len(stray) == 1 and "31.5" in stray[0]


def test_codes_handles_and_finding_count_are_rejected() -> None:
    issues = problems(_overview(caveat="profanity 유형과 @someone 언급이 많습니다.", findings=_overview()["findings"][:2]), FACTS)
    assert any("3~4개" in issue for issue in issues)
    assert any("profanity" in issue for issue in issues)
    assert any("@" in issue for issue in issues)


class _FakeMessages:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        text = json.dumps(self.replies.pop(0), ensure_ascii=False)
        return SimpleNamespace(
            stop_reason="end_turn",
            model="claude-opus-5-5",
            content=[SimpleNamespace(type="text", text=text)],
            usage=SimpleNamespace(input_tokens=100, output_tokens=50),
        )


def _client(replies):
    messages = _FakeMessages(replies)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def test_write_overview_retries_once_with_the_reasons() -> None:
    client, messages = _client([_overview(headline="혐오가 99개입니다."), _overview()])

    overview, meta = write_overview(FACTS, "key", client=client)

    assert overview.headline.startswith("판정한 댓글")
    assert meta["prompt_version"] == PROMPT_VERSION and meta["usage"] == {"input_tokens": 200, "output_tokens": 100}
    assert len(messages.calls) == 2
    first, second = messages.calls
    assert first["model"] == "claude-opus-5-5"
    assert first["output_config"]["format"]["type"] == "json_schema"
    assert first["extra_body"] == {"fallbacks": "default"}
    assert "소셜미디어 박사" in first["system"]
    assert "99" in second["messages"][0]["content"].split("</facts>")[1]


def test_write_overview_gives_up_after_two_bad_replies() -> None:
    client, _messages = _client([_overview(headline="77개"), _overview(headline="78개")])
    with pytest.raises(OverviewRejected):
        write_overview(FACTS, "key", client=client)


@pytest.mark.asyncio
async def test_overview_is_written_once_and_kept_with_the_report(tmp_path, monkeypatch) -> None:
    app = _app(tmp_path, llm_api_key="server-key")
    with app.state.session_factory.begin() as session:
        report_id = _seed_report(session).id
        reply = session.scalar(select(CommentSnapshot).where(CommentSnapshot.youtube_comment_id == "reply"))
        reply.text_original = "@Parent 이 댓글은 hate reply"

    calls = []

    def fake_write(facts, api_key):
        calls.append((facts, api_key))
        return Overview("한 줄", [{"title": "t", "body": "b"}] * 3, "주의"), {"model": "m", "prompt_version": PROMPT_VERSION, "usage": {}}

    monkeypatch.setattr(reports_api, "write_overview", fake_write)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        first = (await client.get(f"/api/reports/{report_id}/overview")).json()
        second = (await client.get(f"/api/reports/{report_id}/overview")).json()
        report = (await client.get(f"/api/reports/{report_id}")).json()

    assert first["status"] == "ready" and first["headline"] == "한 줄" and "usage" not in first
    assert second == first
    assert len(calls) == 1
    facts, api_key = calls[0]
    assert api_key == "server-key"
    assert facts["comments"]["group_hate"] == 1 and facts["comments"]["not_hate"] == 1
    network = facts["network"]  # one reply from author-reply to author-parent
    assert network["authors"] == 2 and network["authors_in_conversations"] == 2
    assert network["reply_pairs"] == 1 and network["two_way_pairs"] == 0
    assert network["conversation_groups"] == 1 and network["largest_group_authors"] == 2
    hub = network["most_replied_authors"][0]
    assert hub["rank"] == 1 and hub["replies_received"] == 1 and hub["hate_replies_received"] == 1
    assert "author-parent" not in json.dumps(network)  # ranks only, no author keys
    assert network["flagged_comments_by_top10_authors_pct"] == 100.0
    quoted = facts["top_liked_flagged_comments"][0]["text"]
    assert "@Parent" not in quoted and "hate reply" in quoted  # mentions become pseudonyms
    assert "overview" not in report
    with app.state.session_factory() as session:
        assert session.get(ReportSnapshot, report_id).payload["overview"]["status"] == "ready"


@pytest.mark.asyncio
async def test_overview_is_unavailable_without_a_key(tmp_path, monkeypatch) -> None:
    app = _app(tmp_path)
    with app.state.session_factory.begin() as session:
        report_id = _seed_report(session).id
    monkeypatch.setattr(reports_api, "write_overview", lambda *args: pytest.fail("no key, no call"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        body = (await client.get(f"/api/reports/{report_id}/overview")).json()
    assert body == {"status": "unavailable"}


@pytest.mark.asyncio
async def test_overview_stays_off_when_the_job_switched_it_off(tmp_path, monkeypatch) -> None:
    app = _app(tmp_path)
    with app.state.session_factory.begin() as session:
        report = _seed_report(session)
        report_id = report.id
        job = session.get(AnalysisJob, session.get(AnalysisRun, report.analysis_run_id).job_id)
        job.request_options = {**(job.request_options or {}), "overview": False}
    monkeypatch.setattr(reports_api, "write_overview", lambda *args: pytest.fail("switched off, no call"))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        body = (await client.get(f"/api/reports/{report_id}/overview")).json()
    assert body == {"status": "unavailable"}
