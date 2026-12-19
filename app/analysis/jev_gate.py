"""Optional Jev pre-filter in front of the RAG classifier (JEV_PREFILTER_ENABLED).

Items Jev scores as confidently non-hateful skip retrieval and the LLM. The runtime screens
every item with Jev first, many at a time, and sends only the rest to RAG. The filter only
ever turns an item into "not hate"; it never labels anything as hate, and any Jev
failure falls back to RAG, so the filter can never fail an item.

The threshold was validated on public benchmarks and a YouTube sample (docs/47). The
measured residual miss rate (1 of 174 filtered YouTube comments) is accepted rather
than patched with ad-hoc rules; filtered items are labelled as such in reports.
"""

from __future__ import annotations

import logging

from app.analysis.jev_client import JEV_QUESTION_VERSION, JevClient
from app.analysis.models import ValidationResult
from app.analysis.rag_classifier import ClassificationResult
from app.analysis.taxonomy import DEFAULT_DEFINITION_CORPUS_VERSION
from app.analysis.vector_store import AUTHORITATIVE_COLLECTION_NAME, EXAMPLE_COLLECTION_NAME

logger = logging.getLogger(__name__)

JEV_FILTERED_STATUS = "jev_filtered"
DEFAULT_JEV_THRESHOLD = 0.07


class JevPrefilter:
    """Screens items before RAG; the runtime calls it from many threads at once.

    Returns a filtered "not hate" result for items Jev clears, None for everything that
    still needs RAG: scores at or above the threshold, and any Jev failure.
    """

    def __init__(self, jev_client: JevClient, threshold: float = DEFAULT_JEV_THRESHOLD) -> None:
        self.jev_client = jev_client
        self.threshold = threshold

    def screen(self, input_text: str) -> ClassificationResult | None:
        try:
            score = self.jev_client.score(input_text)
        except Exception as exc:
            logger.warning("jev prefilter failed, falling back to RAG: %s", type(exc).__name__)
            return None
        if score.p_hate >= self.threshold:
            return None
        return _filtered_result(score.p_hate, score.model, self.threshold)

    def close(self) -> None:
        self.jev_client.close()


def _filtered_result(p_hate: float, model: str, threshold: float) -> ClassificationResult:
    return ClassificationResult(
        payload={
            "is_hate_speech": False,
            "categories": ["unclassified"],
            "target_group": None,
            "hate_type": None,
            "reasoning": (
                f"Jev 사전 필터: 혐오 확률 {p_hate:.2f}가 기준 {threshold:.2f} 미만이라 "
                "LLM 분류 없이 혐오 아님으로 판정했습니다."
            ),
            "similar_cases_used": [],
            "definition_docs_used": [],
            "jev_p_hate": p_hate,
        },
        prompt_version=JEV_QUESTION_VERSION,
        model=model,
        usage={},
        validation=ValidationResult(valid=True, errors=()),
        attempts=1,
        rag_context_status=JEV_FILTERED_STATUS,
        example_collection=EXAMPLE_COLLECTION_NAME,
        definition_collection=AUTHORITATIVE_COLLECTION_NAME,
        definition_corpus_version=DEFAULT_DEFINITION_CORPUS_VERSION,
        retrieved_examples=(),
        retrieved_definitions=(),
    )
