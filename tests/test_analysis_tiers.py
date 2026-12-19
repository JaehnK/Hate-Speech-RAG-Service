from uuid import UUID

import httpx
import pytest

from app.analysis.analysis_tiers import DEFAULT_TIER, TIERS, available_tiers, default_tier, resolve_tier
from app.core.config import Settings
from app.core.errors import DomainError
from app.db.base import Base
from app.db.models import AnalysisJob
from app.main import create_app
from app.worker_main import _analysis_run_values


def _settings(tmp_path=None, **overrides) -> Settings:
    values = {"_env_file": None, **overrides}
    if tmp_path is not None:
        values["database_url"] = f"sqlite:///{tmp_path / 'jobs.db'}"
    return Settings(**values)


def test_economy_tier_needs_jev_enabled() -> None:
    off = _settings()
    on = _settings(jev_prefilter_enabled=True, typesafe_api_key="k")

    assert "economy" not in [tier.key for tier in available_tiers(off)]
    assert [tier.key for tier in available_tiers(on)] == list(TIERS)
    with pytest.raises(DomainError):
        resolve_tier("economy", off)
    assert resolve_tier("economy", on).jev_prefilter is True


def test_missing_tier_defaults_and_unknown_tier_is_rejected() -> None:
    settings = _settings()
    assert resolve_tier(None, settings).key == DEFAULT_TIER
    with_jev = _settings(jev_prefilter_enabled=True, typesafe_api_key="k")
    assert default_tier(with_jev) == "economy"
    assert resolve_tier(None, with_jev).jev_prefilter is True
    with pytest.raises(DomainError) as error:
        resolve_tier("turbo", settings)
    assert error.value.status_code == 422


def test_run_values_record_tier_model() -> None:
    values = _analysis_run_values(_settings(), TIERS["standard"])

    assert values["llm_model"] == "claude-haiku-5-5"
    assert values["retriever_config"]["analysis_tier"] == "standard"
    assert values["retriever_config"]["jev_prefilter"]["enabled"] is False


@pytest.mark.asyncio
async def test_job_api_lists_tiers_and_stores_selection(tmp_path) -> None:
    app = create_app(_settings(tmp_path))
    Base.metadata.create_all(app.state.engine)
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        tiers = await client.get("/api/analysis-jobs/tiers")
        created = await client.post(
            "/api/analysis-jobs", json={"input_value": "abcdefghijk", "analysis_tier": "standard"}
        )
        unavailable = await client.post(
            "/api/analysis-jobs", json={"input_value": "abcdefghijk", "analysis_tier": "economy"}
        )
        status = await client.get(created.json()["status_url"])
        quiet = await client.post("/api/analysis-jobs", json={"input_value": "abcdefghijk", "overview": False})

    assert tiers.status_code == 200
    assert tiers.json()["default"] == DEFAULT_TIER
    assert "economy" not in [item["key"] for item in tiers.json()["items"]]
    assert created.status_code == 202
    assert status.json()["analysis_tier"] == "standard"
    assert unavailable.status_code == 422
    assert unavailable.json()["error"]["code"] == "ANALYSIS_TIER_UNAVAILABLE"
    with app.state.session_factory() as session:
        assert session.get(AnalysisJob, UUID(created.json()["job_id"])).request_options["overview"] is True
        assert session.get(AnalysisJob, UUID(quiet.json()["job_id"])).request_options["overview"] is False


@pytest.mark.asyncio
async def test_methodology_publishes_running_prompt_and_models() -> None:
    from app.analysis.prompt_template import build_category_prompt

    settings = _settings(jev_prefilter_enabled=True, typesafe_api_key="k")
    transport = httpx.ASGITransport(app=create_app(settings))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        body = (await client.get("/api/methodology")).json()

    assert body["prompt_version"] == settings.rag_prompt_version
    real = build_category_prompt("x", "comment", (), (), (), prompt_version=settings.rag_prompt_version)
    rule_lines = [line for line in real.splitlines() if line and "(empty)" not in line and "\"x\"" not in line]
    assert all(line in body["prompt"] for line in rule_lines)
    assert "(empty)" not in body["prompt"]
    assert body["models"]["classifier"] == ["claude-haiku-5-5"]
    assert body["models"]["prefilter"]["model"] == "jev-1.14.0"
    assert [card["doc_id"] for card in body["pinned_cards"]] == ["taxonomy:hate_threshold:0", "taxonomy:context_exception:0"]
    assert sum(slot["count"] for slot in body["retrieval"]["authoritative_slots"]) == 7

    from app.analysis.taxonomy import TAXONOMY_CATEGORY_CODES, build_internal_taxonomy_documents

    assert [category["code"] for category in body["taxonomy"]["categories"]] == list(TAXONOMY_CATEGORY_CODES)
    assert all(category["name"] and category["include"] for category in body["taxonomy"]["categories"])
    assert body["corpus"]["taxonomy_items"] == len(build_internal_taxonomy_documents())
    assert body["corpus"]["normative_chunks"] > 0 and body["corpus"]["normative_sources"] > 0
    assert "라벨링" not in body["prompt"] and "범주" not in body["prompt"]
