"""Turn cited document ids into readable sources for reports.

The classifier records cited definition documents by id (for example
`normative:kr-kcsc-info-review-rule:2:…`). Reports show the source title, the cited
section, its type and a link instead, looked up from the normative corpus shipped
with the app (data/normative). Unknown ids pass through unchanged.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from app.analysis.normative_corpus import DEFAULT_CORPUS_DIR, load_normative_documents
from app.analysis.taxonomy import CATEGORY_CARDS

SOURCE_TYPE_LABELS = {
    "official_standard": "국내 법령·심의규정",
    "official_guideline": "국가인권위원회 기준",
    "international_summary": "국제 기준 요약",
    "platform_summary": "플랫폼 정책 요약",
    "dataset_guideline": "데이터셋 라벨 기준",
    "internal_taxonomy": "HateScope 분류 기준",
}


# Short names for the report, where the full titles (paper names, statute names) do not fit a line.
SHORT_TITLES = {
    "dataset-beep": "BEEP 데이터셋 라벨 기준",
    "dataset-k-haters-paper": "K-HATERS 데이터셋 라벨 기준",
    "dataset-k-mhas": "K-MHaS 데이터셋 라벨 기준",
    "dataset-kold": "KOLD 데이터셋 라벨 기준",
    "intl-europe": "유럽 혐오표현 기준",
    "intl-national-laws": "해외 혐오표현 법제",
    "intl-rabat-plan": "UN 라바트 행동계획",
    "intl-treaty-bodies": "ICCPR·인종차별철폐위원회 기준",
    "intl-un-strategy": "UN 혐오표현 전략",
    "kr-criminal-act-insult": "형법 제311조(모욕)",
    "kr-kcsc-info-review-rule": "정보통신에 관한 심의규정",
    "kr-network-act-44-7": "정보통신망법 제44조의7",
    "kr-nhrck-counter-guide": "인권위 혐오표현 대항 안내서",
    "kr-nhrck-hate-speech-study-2016": "인권위 혐오표현 실태조사",
    "platform-youtube-harassment": "YouTube 괴롭힘 정책",
    "platform-youtube-hate-speech": "YouTube 증오성 발언 정책",
}

# Internal taxonomy cards have no title of their own; readers should not see "taxonomy:hate_threshold:0".
TAXONOMY_TITLES = {
    "taxonomy:allowed_categories": "허용 유형 목록",
    "taxonomy:hate_threshold": "혐오·공격 판정 기준",
    "taxonomy:non_hate_rule": "혐오가 아닌 경우의 규칙",
    "taxonomy:political_target": "정치적 대상 구분",
    "taxonomy:context_exception": "문맥 예외 (인용·보도·반박)",
    "taxonomy:multi_label_rule": "유형을 여럿 붙이는 규칙",
    "taxonomy:hate_type": "표현 방식 기준",
    "taxonomy:target_group": "공격 대상 기준",
    "conflict:exclusive_categories": "유형 충돌 규칙",
}


def _taxonomy_title(doc_id: str) -> tuple[str, str]:
    """(title, section) for an internal taxonomy card id such as `category:gender:0`."""
    stem = doc_id.rsplit(":", 1)[0]
    if stem.startswith("category:"):
        card = CATEGORY_CARDS.get(stem.split(":", 1)[1])
        return (card.name if card else "분류 기준 항목", "유형 정의")
    return (TAXONOMY_TITLES.get(stem, "분류 기준 항목"), "판정 규칙")


@lru_cache(maxsize=1)
def _normative_index(corpus_dir: str = DEFAULT_CORPUS_DIR) -> dict[str, dict[str, str]]:
    try:
        documents = load_normative_documents(corpus_dir)
    except (OSError, ValueError):
        return {}
    index = {}
    for document in documents:
        first_line = document.chunk_text.split("\n", 1)[0]
        section = first_line.split("] ", 1)[1] if "] " in first_line else first_line
        index[document.doc_id] = {
            "title": document.source_title,
            "short_title": SHORT_TITLES.get(document.source_id, document.source_title),
            "source_id": document.source_id,
            "section": section,
            "source_url": document.source_url or "",
            "source_type": document.document_type,
        }
    return index


def describe_citation(item: Any) -> dict[str, Any]:
    """Add title, section, source_url, source_type and source_label to a cited document."""
    if not isinstance(item, dict):
        return {"doc_id": str(item)}
    doc_id = str(item.get("doc_id") or "")
    enriched = dict(item)
    known = _normative_index().get(doc_id)
    if known:
        enriched.update(known)
    elif item.get("source_id") == "internal_taxonomy" or doc_id.startswith(("taxonomy:", "category:", "conflict:")):
        enriched.setdefault("source_type", "internal_taxonomy")
        title, section = _taxonomy_title(doc_id)
        enriched.setdefault("title", title)
        enriched.setdefault("short_title", enriched["title"])
        enriched.setdefault("section", section)
    source_type = enriched.get("source_type")
    if source_type in SOURCE_TYPE_LABELS:
        enriched["source_label"] = SOURCE_TYPE_LABELS[source_type]
    return enriched


def describe_citations(items: Any) -> list[dict[str, Any]]:
    return [describe_citation(item) for item in (items or [])]
