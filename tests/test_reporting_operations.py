import re
from datetime import UTC, datetime
from io import BytesIO

import httpx
import pytest
from cryptography.fernet import Fernet
from openpyxl import load_workbook
from sqlalchemy import func, select

from app.core.config import Settings
from app.db.base import Base
from app.db.models import (
    AnalysisRun,
    CommentAnalysisResult,
    CommentSnapshot,
    ReportExport,
    ReportSnapshot,
    ScriptAnalysisResult,
    TranscriptSegment,
    TranscriptSnapshot,
    VideoMetadataSnapshot,
)
from app.db.repositories import AnalysisJobRepository
from app.main import create_app
from app.reporting.builder import ReportBuilder
from app.reporting.exports import ExportService
from app.reporting.network import CommentNetworkBuilder
from app.reporting.network_metrics import network_overview, node_metrics
from app.reporting.pseudonym import Pseudonymizer
from app.reporting.renderers import ExcelExporter, HtmlReportRenderer


def test_network_metrics_split_degree_and_strength() -> None:
    edges = [("a", "b"), ("a", "b"), ("b", "a"), ("c", "c")]
    values = node_metrics(["a", "b", "c", "d"], edges)
    assert values["a"] == {"in_degree": 1, "out_degree": 1, "degree": 2, "in_strength": 1, "out_strength": 2, "strength": 3, "self_replies": 0}
    assert values["c"]["degree"] == 0 and values["c"]["self_replies"] == 1
    overview = network_overview(["a", "b", "c", "d"], [(s, t, False) for s, t in edges])
    assert overview["edge_count"] == 2 and overview["reply_count"] == 3 and overview["self_reply_count"] == 1
    assert overview["connected_nodes"] == 2 and overview["isolated_nodes"] == 2
    assert overview["average_degree"] == 1.0 and overview["average_strength"] == 1.5
    assert abs(overview["average_degree"] - 2 * 3 * overview["density"] / 100) < 1e-9


def test_network_report_html_and_excel_builders(tmp_path) -> None:
    app = _app(tmp_path)
    with app.state.session_factory.begin() as session:
        report = _seed_report(session)
        assert report.payload["comment_analysis_summary"]["hate_speech_count"] == 1
        assert report.payload["comment_analysis_summary"]["group_hate_count"] == 1
        assert report.payload["comment_analysis_summary"]["insult_count"] == 0
        assert report.payload["network_summary"]["node_count"] == 2
        assert report.payload["analysis_config"]["retriever_config"]["example_min_similarity"] == 0.4
        session.scalar(select(CommentSnapshot).where(CommentSnapshot.youtube_comment_id == "reply")).text_original = "<script>alert(1)</script>"
        rendered = HtmlReportRenderer().render(session, report)
        for heading in ("많이 나온 유형", "많이 인용한 기준", "혐오·모욕으로 판정한 댓글", "집단 혐오", "영상 자막", "답글이 오간 구조"):
            assert heading in rendered
        assert "성별" in rendered and "targeted" in rendered
        assert "normal script" in rendered
        assert "<script>alert(1)</script>" not in rendered
        assert "&lt;script&gt;" in rendered
        assert "HATESCOPE" in rendered and "가명으로 바꿨습니다" not in rendered  # no pseudonymizer, nothing masked
        workbook = load_workbook(BytesIO(ExcelExporter().render(session, report)))
        assert workbook.sheetnames == ["summary", "comment_analysis", "script_analysis", "network_nodes", "network_edges"]
        assert workbook["comment_analysis"].max_row == 3
        assert workbook["comment_analysis"].cell(1, 6).value == "target_scope"
        assert workbook["comment_analysis"].cell(1, 8).value == "분석 사유"
        assert workbook["script_analysis"].cell(1, 8).value == "분석 사유"


@pytest.mark.asyncio
async def test_report_detail_export_and_admin_apis(tmp_path) -> None:
    app = _app(tmp_path)
    with app.state.session_factory.begin() as session:
        report = _seed_report(session)
        report_id = report.id
        job = session.get(AnalysisRun, report.analysis_run_id)
        repository = AnalysisJobRepository(session)
        steps = repository.list_steps(job.job_id)
        failed = next(step for step in steps if step.step_key == "collect_comments")
        failed.status = "failed"
        failed.error_code = "YOUTUBE_QUOTA_EXCEEDED"
        repository.get(job.job_id).status = "partial_success"
        job_id = job.job_id

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        report_response = await client.get(f"/api/reports/{report_id}")
        comments = await client.get(f"/api/reports/{report_id}/comments", params={"is_hate_speech": True})
        scripts = await client.get(f"/api/reports/{report_id}/script-segments")
        network = await client.get(f"/api/reports/{report_id}/network")
        page = await client.get(f"/reports/{report_id}")
        assert report_response.status_code == 200
        assert len(comments.json()["items"]) == 1
        assert len(scripts.json()["items"]) == 1
        assert len(network.json()["edges"]) == 1
        assert "text/html" in page.headers["content-type"]

        for format in ("html", "xlsx"):
            created = await client.post(f"/api/reports/{report_id}/exports", json={"format": format})
            assert created.status_code == 202
            export_id = created.json()["export_id"]
            status_response = await client.get(f"/api/exports/{export_id}")
            download = await client.get(status_response.json()["download_url"])
            assert status_response.json()["status"] == "succeeded"
            assert download.status_code == 200
            assert download.content
        rejected = await client.post(f"/api/reports/{report_id}/exports", json={"format": "pdf"})
        assert rejected.status_code == 400

        unauthorized = await client.get("/api/admin/jobs")
        headers = {"X-Admin-Token": "test-admin-secret"}
        admin_jobs = await client.get("/api/admin/jobs", headers=headers)
        settings = await client.get("/api/admin/settings", headers=headers)
        retry = await client.post(f"/api/admin/jobs/{job_id}/retry", headers=headers)
        assert unauthorized.status_code == 401
        assert admin_jobs.status_code == 200
        assert "test-admin-secret" not in settings.text
        assert retry.status_code == 202
        assert retry.json()["status"] == "pending"


@pytest.mark.asyncio
async def test_report_comments_sort_hate_speech_by_likes(tmp_path) -> None:
    app = _app(tmp_path)
    with app.state.session_factory.begin() as session:
        report = _seed_report(session)
        run = session.get(AnalysisRun, report.analysis_run_id)
        popular = CommentSnapshot(
            job_id=run.job_id,
            youtube_video_id="abcdefghijk",
            youtube_comment_id="popular-hate",
            text_original="popular",
            like_count=20,
        )
        session.add(popular)
        session.flush()
        session.add(
            CommentAnalysisResult(
                analysis_run_id=run.id,
                comment_snapshot_id=popular.id,
                status="succeeded",
                is_hate_speech=True,
                categories=["identity"],
            )
        )
        report_id = report.id

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        first = await client.get(
            f"/api/reports/{report_id}/comments",
            params={"is_hate_speech": True, "sort": "like_count", "limit": 1},
        )
        second = await client.get(
            f"/api/reports/{report_id}/comments",
            params={"is_hate_speech": True, "sort": "like_count", "limit": 1, "cursor": 1},
        )

    assert first.status_code == 200
    assert first.json()["items"][0]["youtube_comment_id"] == "popular-hate"
    assert first.json()["total"] == 2
    assert first.json()["next_cursor"] == 1
    assert second.json()["items"][0]["like_count"] == 5
    assert not second.json()["has_more"]


@pytest.mark.asyncio
async def test_public_sample_export_is_anonymous_and_reused(tmp_path) -> None:
    app = _app(
        tmp_path,
        frontend_origin="http://test",
        google_client_id="google-client-id",
        google_client_secret="google-client-secret",
        api_key_encryption_key=Fernet.generate_key().decode(),
    )
    with app.state.session_factory.begin() as session:
        report = _seed_report(session)
        report_id = report.id
    headers = {"Origin": "http://test", "X-Requested-With": "hatespeechraw"}

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as visitor:
        private = await visitor.post(f"/api/reports/{report_id}/exports", json={"format": "html"}, headers=headers)
        assert private.status_code == 401

        with app.state.session_factory.begin() as session:
            session.get(ReportSnapshot, report_id).is_public_sample = True

        export_ids = {}
        for format in ("html", "xlsx"):
            first = await visitor.post(f"/api/reports/{report_id}/exports", json={"format": format}, headers=headers)
            again = await visitor.post(f"/api/reports/{report_id}/exports", json={"format": format}, headers=headers)
            assert first.status_code == again.status_code == 202
            assert again.json()["export_id"] == first.json()["export_id"]
            export_ids[format] = first.json()["export_id"]
            status_response = await visitor.get(first.json()["status_url"])
            download = await visitor.get(status_response.json()["download_url"])
            assert download.status_code == 200
            assert download.content
        assert export_ids["html"] != export_ids["xlsx"]

    with app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ReportExport)) == 2


def test_mentions_become_pseudonyms_but_emails_stay() -> None:
    pseudonymizer = Pseudonymizer("key-a")
    rewrite = pseudonymizer.mentions([("@Dasom-h9l2k", "UCdasom", "s1"), ("홍길동", None, "s2")])
    dasom = Pseudonymizer.label(pseudonymizer.author("UCdasom", "s1"))
    assert rewrite("@dasom-H9L2K님 말이 맞아요.") == f"@{dasom}님 말이 맞아요."  # case-insensitive, particle kept
    assert rewrite("@stranger 그리고 @stranger") == "@{0} 그리고 @{0}".format(pseudonymizer.mention_label("stranger"))
    assert rewrite("문의 me@example.com") == "문의 me@example.com"
    assert rewrite(None) is None and rewrite("@ 혼자") == "@ 혼자"


def test_pseudonyms_are_stable_keyed_and_short() -> None:
    first, again, other = Pseudonymizer("key-a"), Pseudonymizer("key-a"), Pseudonymizer("key-b")
    pseudonym = first.author("UCchannel", "snapshot-1")
    assert pseudonym == again.author("UCchannel", "snapshot-2")  # same channel, any report or video
    assert pseudonym != other.author("UCchannel", "snapshot-1")  # needs the key
    assert pseudonym == first.node_key("UCchannel") and len(pseudonym) == 17 and pseudonym.startswith("a")
    assert first.author(None, "s1") != first.author(None, "s2")
    assert first.comment("Ugx1") != pseudonym and first.comment(None) is None
    name = Pseudonymizer.label(pseudonym)
    assert re.fullmatch(r"\S+( \S+)? \S+ [1-9][0-9]", name)  # adjective (may hold a space), noun, 10 to 99
    assert name == Pseudonymizer.label(again.author("UCchannel", "snapshot-9"))
    names = {Pseudonymizer.label(first.node_key(f"UC{index}")) for index in range(1100)}
    assert len(names) >= 1095  # about 0.7 clashes expected among 1,100 authors


@pytest.mark.asyncio
async def test_public_sample_hides_authors_and_comment_ids(tmp_path) -> None:
    app = _app(tmp_path)
    with app.state.session_factory.begin() as session:
        report = _seed_report(session)
        report.is_public_sample = True
        report_id = report.id
        session.add(ReportExport(report_snapshot_id=report.id, format="html", status="succeeded", file_blob=b"private"))
        reply_row = session.scalar(select(CommentSnapshot).where(CommentSnapshot.youtube_comment_id == "reply"))
        reply_row.text_original = "@Parent 말이 틀렸지, @outsider_99 너도"
        session.scalar(select(CommentAnalysisResult).where(CommentAnalysisResult.comment_snapshot_id == reply_row.id)).reasoning = "@Parent님을 깎아내림"
    leaks = ("author-parent", "author-reply", "Parent", "Reply", '"parent"', '"reply"', "outsider_99")

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        comments = (await client.get(f"/api/reports/{report_id}/comments")).json()["items"]
        network = (await client.get(f"/api/reports/{report_id}/network")).json()
        page = (await client.get(f"/reports/{report_id}")).text
        reply = next(item for item in comments if item["is_reply"])
        parent = next(item for item in comments if not item["is_reply"])
        assert reply["parent_youtube_comment_id"] == parent["youtube_comment_id"]  # threads survive
        assert {node["node_key"] for node in network["nodes"]} == {item["author_channel_id"] for item in comments}
        assert all(re.fullmatch(r".+ [1-9][0-9]", node["label"]) for node in network["nodes"])
        assert all(item["author_display_name"] == next(node["label"] for node in network["nodes"] if node["node_key"] == item["author_channel_id"]) for item in comments)
        parent_name = parent["author_display_name"]
        assert reply["text_original"].startswith(f"@{parent_name} 말이 틀렸지, @")  # the parent's own pseudonym
        assert reply["analysis"]["reasoning"] == f"@{parent_name}님을 깎아내림"  # the particle stays
        filtered = await client.get(f"/api/reports/{report_id}/comments", params={"author_channel_id": reply["author_channel_id"]})
        assert [item["comment_snapshot_id"] for item in filtered.json()["items"]] == [reply["comment_snapshot_id"]]
        report_json = (await client.get(f"/api/reports/{report_id}")).text
        for body in (str(comments), str(network), report_json):
            assert not any(leak in body for leak in leaks)
        assert "author-parent" not in page and ">Parent<" not in page

        published = await client.put(f"/api/admin/reports/{report_id}/public-sample", headers={"X-Admin-Token": "test-admin-secret"})
        assert published.status_code == 200

    with app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ReportExport)) == 0  # private-era file dropped
        report = session.get(ReportSnapshot, report_id)
        workbook = load_workbook(BytesIO(ExcelExporter(Pseudonymizer("k")).render(session, report)))
        cells = {str(cell.value) for sheet in workbook for row in sheet.iter_rows() for cell in row}
        assert not cells & {"parent", "reply", "author-parent", "author-reply", "Parent", "Reply"}
        assert not any("@Parent" in cell or "outsider_99" in cell for cell in cells)
        report.is_public_sample = False
        workbook = load_workbook(BytesIO(ExcelExporter(Pseudonymizer("k")).render(session, report)))
        assert "parent" not in {str(cell.value) for cell in workbook["comment_analysis"]["A"]}  # owners' downloads are masked too
        workbook = load_workbook(BytesIO(ExcelExporter(Pseudonymizer("k")).render(session, report, masked=False)))
        assert "parent" in {str(cell.value) for cell in workbook["comment_analysis"]["A"]}  # local single-user mode keeps real IDs


def test_public_sample_does_not_reuse_exports_from_previous_deploy(tmp_path) -> None:
    app = _app(tmp_path)
    with app.state.session_factory() as session:
        report = _seed_report(session)
        report.is_public_sample = True
        session.add(ReportExport(report_snapshot_id=report.id, format="html", status="succeeded", file_blob=b"old", created_at=datetime(2026, 1, 1, tzinfo=UTC)))
        session.commit()
        service = ExportService()
        assert service.latest_succeeded(session, report, "html") is None
        fresh = service.create(session, report, "html")
        assert service.latest_succeeded(session, report, "html").id == fresh.id


def _app(tmp_path, **overrides):
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path / 'reporting.db'}",
            admin_token="test-admin-secret",
            _env_file=None,
            **overrides,
        )
    )
    Base.metadata.create_all(app.state.engine)
    return app


def _seed_report(session):
    job = AnalysisJobRepository(session).create("abcdefghijk", "abcdefghijk")
    session.add(VideoMetadataSnapshot(job_id=job.id, youtube_video_id="abcdefghijk", title="Test Video", channel_title="Test Channel", comment_count=2))
    parent = CommentSnapshot(
        job_id=job.id,
        youtube_video_id="abcdefghijk",
        youtube_comment_id="parent",
        author_display_name="Parent",
        author_channel_id="author-parent",
        text_original="normal",
        like_count=1,
    )
    session.add(parent)
    session.flush()
    reply = CommentSnapshot(
        job_id=job.id,
        youtube_video_id="abcdefghijk",
        youtube_comment_id="reply",
        parent_youtube_comment_id="parent",
        parent_comment_snapshot_id=parent.id,
        is_reply=True,
        reply_depth=1,
        author_display_name="Reply",
        author_channel_id="author-reply",
        text_original="hate reply",
        like_count=5,
    )
    transcript = TranscriptSnapshot(job_id=job.id, youtube_video_id="abcdefghijk", source_type="public_caption", status="succeeded")
    session.add_all([reply, transcript])
    session.flush()
    segment = TranscriptSegment(transcript_snapshot_id=transcript.id, segment_index=0, text="normal script")
    run = AnalysisRun(
        job_id=job.id,
        youtube_video_id="abcdefghijk",
        status="running",
        llm_provider="fake",
        llm_model="fake",
        embedding_provider="hash",
        embedding_model="hash",
        example_vector_collection="examples",
        definition_vector_collection="definitions",
        definition_corpus_version="test-v1",
        retriever_config={"example_min_similarity": 0.4},
        prompt_versions={"comment": "test-v1", "script": "test-v1"},
    )
    session.add_all([segment, run])
    session.flush()
    session.add_all(
        [
            CommentAnalysisResult(analysis_run_id=run.id, comment_snapshot_id=parent.id, status="succeeded", is_hate_speech=False, categories=["unclassified"]),
            CommentAnalysisResult(analysis_run_id=run.id, comment_snapshot_id=reply.id, status="succeeded", is_hate_speech=True, categories=["gender"], reasoning="targeted"),
            ScriptAnalysisResult(analysis_run_id=run.id, transcript_segment_id=segment.id, status="succeeded", is_hate_speech=False, categories=["unclassified"]),
        ]
    )
    session.flush()
    CommentNetworkBuilder().build(session, run)
    return ReportBuilder().build(session, run)


def test_target_scope_prefers_the_model_field_and_falls_back_to_categories() -> None:
    from types import SimpleNamespace

    from app.reporting.builder import target_scope

    def result(is_hate, categories, raw=None):
        return SimpleNamespace(is_hate_speech=is_hate, categories=categories, raw_response=raw)

    assert target_scope(result(False, ["unclassified"])) == "none"
    assert target_scope(result(True, ["profanity"])) == "individual"
    assert target_scope(result(True, ["profanity", "no_target"])) == "individual"
    assert target_scope(result(True, ["gender", "profanity"])) == "group"
    assert target_scope(result(True, ["state_authority", "profanity"], {"target_scope": "individual"})) == "individual"


@pytest.mark.asyncio
async def test_comment_lines_and_scope_filter(tmp_path) -> None:
    from app.analysis.citations import _normative_index

    statute = next(doc_id for doc_id, entry in _normative_index().items() if entry["source_id"] == "kr-criminal-act-insult")
    app = _app(tmp_path)
    with app.state.session_factory.begin() as session:
        report = _seed_report(session)
        report_id = report.id
        reply = session.scalar(select(CommentSnapshot).where(CommentSnapshot.youtube_comment_id == "reply"))
        result = session.scalar(select(CommentAnalysisResult).where(CommentAnalysisResult.comment_snapshot_id == reply.id))
        result.definition_docs_used = [
            {"doc_id": statute},
            {"doc_id": statute},
            {"doc_id": "taxonomy:hate_threshold:0"},
            {"doc_id": "category:gender:0", "source_id": "internal_taxonomy"},  # how production records them
        ]

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        body = (await client.get(f"/api/reports/{report_id}/comment-lines")).json()
        group = (await client.get(f"/api/reports/{report_id}/comments", params={"scope": "group"})).json()
        individual = (await client.get(f"/api/reports/{report_id}/comments", params={"scope": "individual"})).json()

    assert sorted(line[2] for line in body["lines"]) == ["group", "none"]
    assert all(isinstance(line[1], int) for line in body["lines"])
    assert body["citations"] == [{"title": "형법 제311조(모욕)", "count": 1}]  # once per comment, taxonomy left out
    assert [item["youtube_comment_id"] for item in group["items"]] == ["reply"] and group["total"] == 1
    assert individual["total"] == 0
