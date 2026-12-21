import httpx
import pytest
from sqlalchemy import select

from app import visits
from app.db.models import SiteEvent, VisitSalt
from tests.test_auth_oauth_byok import _login
from tests.test_trial import HEADERS, _app, _settings, _worker

BROWSER = "Mozilla/5.0 (Windows NT 10.0) Chrome/131.0"
ADMIN = {"X-Admin-Token": "admin-secret"}


def _from(ip: str, agent: str = BROWSER) -> dict[str, str]:
    return {**HEADERS, "User-Agent": agent, "X-Forwarded-For": f"{ip}, 10.0.0.1"}


@pytest.mark.asyncio
async def test_visits_are_counted_once_a_day_without_cookies_or_raw_ips(tmp_path) -> None:
    app = _app(_settings(tmp_path))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post("/api/visits", json={"path": "/samples?x=1", "source": "https://www.naver.com/search?q=혐오"}, headers=_from("1.2.3.4"))
        assert first.status_code == 204 and "set-cookie" not in first.headers
        await client.post("/api/visits", json={"path": "/privacy"}, headers=_from("1.2.3.4"))  # same person, same day
        await client.post("/api/visits", json={"path": "/", "source": "everytime"}, headers=_from("5.6.7.8"))
        await client.post("/api/visits", json={"path": "/"}, headers=_from("9.9.9.9", "Googlebot/2.1"))
        await client.post("/api/visits", json={"path": "/", "source": "https://hatescope.jaehunk.com/samples"}, headers=_from("7.7.7.7"))
        assert (await client.post("/api/visits", json={"path": "/"}, headers={"User-Agent": BROWSER})).status_code == 403

    with app.state.session_factory() as session:
        events = session.scalars(select(SiteEvent).order_by(SiteEvent.created_at)).all()
        assert [(event.path, event.referrer) for event in events] == [("/samples", "naver.com"), ("/", "everytime"), ("/", None)]
        assert all(len(event.visitor) == 64 and "1.2.3.4" not in event.visitor for event in events)
        assert session.scalar(select(VisitSalt)).day == visits.today()


@pytest.mark.asyncio
async def test_admin_funnel_joins_visits_previews_signups_and_analyses(tmp_path) -> None:
    app = _app(_settings(tmp_path))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for ip in ("1.1.1.1", "2.2.2.2", "3.3.3.3", "4.4.4.4"):
            await client.post("/api/visits", json={"path": "/"}, headers=_from(ip))
        client.headers.update({"User-Agent": BROWSER, "X-Forwarded-For": "1.1.1.1"})
        await _login(client)
        await client.get("/api/analysis-jobs/preview", params={"input_value": "abcdefghijk"})
        await client.get("/api/analysis-jobs/preview", params={"input_value": "abcdefghijk"})
        await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk"}, headers=HEADERS)
        assert _worker(app).run_once()

        assert (await client.get("/api/admin/funnel")).status_code == 401
        funnel = (await client.get("/api/admin/funnel", params={"days": 7}, headers=ADMIN)).json()

    assert len(funnel["daily"]) == 7 and funnel["daily"][0]["day"] == visits.today().isoformat()
    totals = funnel["totals"]
    assert (totals["visitors"], totals["previewers"], totals["signups"], totals["analyses"], totals["trial_analyses"], totals["finished"]) == (4, 1, 1, 1, 1, 1)
    assert totals["preview_rate"] == 25.0 and totals["analysis_rate"] == 25.0
    assert funnel["landing_pages"] == [{"value": "/", "visitors": 4}]


def test_old_salts_are_deleted_so_yesterdays_hashes_cannot_be_rebuilt(tmp_path) -> None:
    from datetime import timedelta

    app = _app(_settings(tmp_path))
    with app.state.session_factory.begin() as session:
        session.add(VisitSalt(day=visits.today() - timedelta(days=1), salt="yesterday"))
    with app.state.session_factory.begin() as session:
        visits.daily_salt(session, visits.today())
    with app.state.session_factory() as session:
        assert [salt.day for salt in session.scalars(select(VisitSalt))] == [visits.today()]


def test_sources_and_bots() -> None:
    assert visits.clean_source("https://m.blog.naver.com/x") == "blog.naver.com"
    assert visits.clean_source("Everytime!!") == "everytime"
    assert visits.clean_source("https://haterag.jaehunk.com/") is None
    assert visits.is_bot(None) and visits.is_bot("Yeti/1.1 (Naver)") and not visits.is_bot(BROWSER)
