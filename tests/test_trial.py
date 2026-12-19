from datetime import timedelta

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app import trial
from app.collectors.comments import CommentCollector
from app.core.config import Settings
from app.db.base import Base
from app.db.models import AnalysisJob, Feedback, TrialGrant, utcnow
from app.jobs.fake_pipeline import build_fake_handlers
from app.jobs.orchestrator import StepResult
from app.jobs.worker import JobWorker
from app.main import create_app
from app.worker_main import _api_keys_for_job
from tests.test_auth_oauth_byok import FakeKeyValidator, FakeOAuthProvider, _login

HEADERS = {"Origin": "http://test", "X-Requested-With": "hatespeechraw"}


def _settings(tmp_path, **overrides) -> Settings:
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'trial.db'}",
        frontend_origin="http://test",
        google_client_id="google-client-id",
        google_client_secret="google-client-secret",
        api_key_encryption_key=Fernet.generate_key().decode(),
        anthropic_api_key="server-anthropic-key",
        admin_token="admin-secret",
        **overrides,
    )


def _app(settings: Settings):
    app = create_app(settings, FakeOAuthProvider(), FakeKeyValidator())
    Base.metadata.create_all(app.state.engine)
    app.state.video_lookup = lambda video_id: {
        "snippet": {"title": "세대갈등", "channelTitle": "채널", "thumbnails": {"high": {"url": "https://i.ytimg.com/x.jpg"}}},
        "statistics": {"commentCount": "3400"},
    }
    return app


def _worker(app, comments: int = 120) -> JobWorker:
    handlers = build_fake_handlers()
    handlers["collect_comments"] = lambda _s, _j: StepResult(metrics={"comments_collected": comments})
    return JobWorker(app.state.session_factory, handlers=handlers)


@pytest.mark.asyncio
async def test_a_new_user_gets_two_free_analyses_on_the_server_key(tmp_path) -> None:
    settings = _settings(tmp_path)
    app = _app(settings)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await _login(client)
        session_info = (await client.get("/api/auth/session")).json()
        assert session_info["trial"]["remaining"] == 2 and session_info["trial"]["max_comments"] == 1000

        preview = (await client.get("/api/analysis-jobs/preview", params={"input_value": "abcdefghijk"})).json()
        assert preview["funding"] == "trial" and preview["planned_comments"] == 1000
        assert preview["video"]["title"] == "세대갈등" and preview["blocked"] is None

        first = await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk", "overview": False}, headers=HEADERS)
        assert first.status_code == 202 and first.json()["funding"] == "trial"
        busy = await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk"}, headers=HEADERS)
        assert busy.status_code == 409 and busy.json()["error"]["code"] == "TRIAL_BUSY"

        with app.state.session_factory() as session:
            job = session.scalar(select(AnalysisJob))
            assert job.request_options == {
                "analysis_tier": trial.trial_tier(settings),
                "overview": True,  # the overview is the point of the trial
                "funding": "trial",
                "max_comments": 1000,
                "comment_order": "relevance",
            }
            keys, owner = _api_keys_for_job(settings, app.state.session_factory, job.id)
            assert keys["anthropic"] == "server-anthropic-key" and owner is None

        assert _worker(app).run_once()
        second = await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk"}, headers=HEADERS)
        assert second.status_code == 202
        assert _worker(app).run_once()

        assert (await client.get("/api/auth/session")).json()["trial"]["remaining"] == 0
        done = await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk"}, headers=HEADERS)
        assert done.status_code == 422 and done.json()["error"]["code"] == "TRIAL_EXHAUSTED"
        blocked = (await client.get("/api/analysis-jobs/preview", params={"input_value": "abcdefghijk"})).json()["blocked"]
        assert blocked["code"] == "TRIAL_EXHAUSTED"

        # A user with their own key never touches the trial.
        await client.put("/api/me/api-keys/anthropic", json={"api_key": "anthropic-secret"}, headers=HEADERS)
        own = await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk"}, headers=HEADERS)
        assert own.status_code == 202 and own.json()["funding"] == "own_key"

    with app.state.session_factory() as session:
        assert [grant.status for grant in session.scalars(select(TrialGrant))] == ["consumed", "consumed"]


@pytest.mark.asyncio
async def test_a_trial_that_reads_no_comments_is_refunded(tmp_path) -> None:
    app = _app(_settings(tmp_path))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await _login(client)
        await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk"}, headers=HEADERS)
        assert _worker(app, comments=0).run_once()
        assert (await client.get("/api/auth/session")).json()["trial"]["remaining"] == 2
    with app.state.session_factory() as session:
        assert session.scalar(select(TrialGrant)).status == "refunded"


@pytest.mark.asyncio
async def test_the_monthly_budget_closes_the_trial(tmp_path) -> None:
    app = _app(_settings(tmp_path, trial_monthly_budget_usd=2.0))  # one trial is estimated at $1.55-1.75
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await _login(client)
        assert (await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk"}, headers=HEADERS)).status_code == 202
        assert _worker(app).run_once()
        closed = await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk"}, headers=HEADERS)
        assert closed.status_code == 422 and closed.json()["error"]["code"] == "TRIAL_BUDGET_EXHAUSTED"

        # Last month's spending does not count against this month.
        with app.state.session_factory.begin() as session:
            session.scalar(select(TrialGrant)).created_at = utcnow() - timedelta(days=40)
        assert (await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk"}, headers=HEADERS)).status_code == 202


@pytest.mark.asyncio
async def test_feedback_and_admin_stats(tmp_path) -> None:
    settings = _settings(tmp_path)
    app = _app(settings)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await _login(client)
        await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk"}, headers=HEADERS)
        assert _worker(app).run_once()
        sent = await client.post("/api/me/feedback", json={"message": "  좋아요  ", "page": "/reports/x"}, headers=HEADERS)
        assert sent.status_code == 201
        assert (await client.get("/api/admin/stats")).status_code in {401, 403}
        stats = (await client.get("/api/admin/stats", headers={"X-Admin-Token": "admin-secret"})).json()
        assert stats["users"] == 1 and stats["active_users"] == 1 and stats["feedback"] == 1
        assert stats["trial"]["grants"]["consumed"] == 1 and stats["trial"]["month_spend_usd"] == round(trial.estimate_usd(1000, settings), 2)
        feedback = (await client.get("/api/admin/feedback", headers={"X-Admin-Token": "admin-secret"})).json()["items"]
        assert feedback[0]["message"] == "좋아요"
    with app.state.session_factory() as session:
        assert session.scalar(select(Feedback)).page == "/reports/x"


def test_collector_stops_at_the_cap_in_relevance_order(tmp_path) -> None:
    from app.db.session import build_engine, build_session_factory
    from app.external.youtube import CommentRecord

    calls = {}

    class Client:
        def iter_comments(self, video_id, order="time"):
            calls["order"] = order
            for index in range(5):
                yield CommentRecord(
                    youtube_comment_id=f"c{index}", parent_youtube_comment_id=None, author_display_name="a", author_channel_id=None,
                    text_display="t", text_original="t", like_count=0, reply_count=0, published_at=None, updated_at=None, raw_payload={},
                )

    engine = build_engine(f"sqlite:///{tmp_path / 'c.db'}")
    Base.metadata.create_all(engine)
    with build_session_factory(engine)() as session:
        job = AnalysisJob(input_value="x", youtube_video_id="abcdefghijk", request_options={"max_comments": 3, "comment_order": "relevance"})
        session.add(job)
        session.flush()
        assert len(CommentCollector(Client()).collect_all(session, job)) == 3
    assert calls["order"] == "relevance"
