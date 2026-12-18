from app.analysis.citations import describe_citation
from app.analysis.taxonomy import build_internal_taxonomy_documents


def test_internal_taxonomy_citations_read_as_names_not_ids() -> None:
    for document in build_internal_taxonomy_documents():
        cited = describe_citation({"doc_id": document.doc_id, "source_id": "internal_taxonomy"})
        assert cited["title"] and ":" not in cited["title"], document.doc_id
        assert cited["section"] in {"유형 정의", "판정 규칙"}
        assert cited["source_label"] == "HateScope 분류 기준"

    assert describe_citation({"doc_id": "taxonomy:hate_threshold:0"})["title"] == "혐오·공격 판정 기준"
    assert describe_citation({"doc_id": "category:political_actor:0"})["title"] == "정치인·정당·기관 공격"


def test_a_title_already_recorded_is_kept() -> None:
    assert describe_citation({"doc_id": "category:age:0", "title": "기록된 제목"})["title"] == "기록된 제목"
