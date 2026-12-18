import { ExternalLink } from "lucide-react";

import { ragContextLabel } from "../labels";
import type { ReportComment } from "../types";
import { categoryLabel, formatNumber, readableReasoning } from "../utils";

export type Verdict = "group" | "insult" | "none" | "failed";

export const VERDICT_LABELS: Record<Verdict, string> = { group: "집단 혐오", insult: "모욕·욕설", none: "혐오 아님", failed: "판정 실패" };

export function verdictOf(comment: ReportComment): Verdict {
  const { analysis } = comment;
  if (analysis.status !== "succeeded") return "failed";
  if (!analysis.is_hate_speech) return "none";
  return analysis.target_scope === "individual" ? "insult" : "group";
}

const DATASET_NAMES: Record<string, string> = { "k-haters": "K-HATERS", kold: "KOLD", beep: "BEEP", "k-mhas": "K-MHaS" };

/** "k-haters:train:22552" -> ["K-HATERS", "22552"]. */
function caseRef(docId: string | undefined, dataset: string | undefined): [string, string] | null {
  if (!docId) return null;
  const parts = docId.split(":");
  const name = DATASET_NAMES[(dataset ?? parts[0]).toLowerCase()] ?? (dataset ?? parts[0]).toUpperCase();
  return [name, parts[parts.length - 1]];
}

/** Similar cases grouped by dataset: "K-HATERS 22552번, 36442번". */
export function similarCasesLine(comment: ReportComment, max = 2): string {
  const groups = new Map<string, string[]>();
  for (const item of comment.analysis.similar_cases_used ?? []) {
    const ref = caseRef(item.doc_id, item.source_dataset);
    if (!ref) continue;
    groups.set(ref[0], [...(groups.get(ref[0]) ?? []), ref[1]]);
  }
  return [...groups.entries()]
    .map(([name, ids]) => `${name} ${ids.slice(0, max).map((id) => `${id}번`).join(", ")}${ids.length > max ? ` 외 ${ids.length - max}건` : ""}`)
    .join(", ");
}

/**
 * One comment on the left, its grounds in the margin on the right (under it on narrow screens).
 * Full evidence opens below. A person is never labelled: the verdict is about the words.
 */
export function HateCommentCard({ comment }: { comment: ReportComment }) {
  const { analysis } = comment;
  const verdict = verdictOf(comment);
  const sources = [...new Set((analysis.definition_docs_used ?? []).filter((item) => item.source_type !== "internal_taxonomy").map((item) => item.short_title ?? item.title).filter(Boolean))];
  const cases = similarCasesLine(comment);
  const meta = [
    verdict === "group" || verdict === "insult" ? (analysis.categories ?? []).map(categoryLabel).join(", ") : null,
    [comment.is_reply ? "답글" : null, `좋아요 ${formatNumber(comment.like_count)}`].filter(Boolean).join(", "),
  ].filter(Boolean);
  return (
    <article className="hs-entry" data-verdict={verdict}>
      <div className="hs-entry-body">
        <div className="hs-entry-meta"><i aria-hidden /><strong>{VERDICT_LABELS[verdict]}</strong>{meta.map((part) => <span key={part}> · {part}</span>)}</div>
        <p className="hs-entry-text">{comment.text_original || "내용이 없는 댓글입니다."}</p>
      </div>
      <aside className="hs-entry-basis" aria-label="판정 근거">
        <p>{verdict === "none" ? "혐오가 아닙니다." : readableReasoning(analysis.reasoning) || "저장된 판정 이유가 없습니다."}</p>
        {sources.length > 0 && <p className="hs-entry-source">{sources.join(", ")}</p>}
        {cases && <p className="hs-entry-source">{cases}</p>}
        <details className="hs-entry-more">
          <summary>판정 근거 보기</summary>
          <dl className="hs-kv">
            <div><dt>공격 대상</dt><dd>{analysis.target_group || "특정되지 않음"}</dd></div>
            <div><dt>표현 방식</dt><dd>{analysis.hate_type || "특정되지 않음"}</dd></div>
            <div><dt>찾은 근거</dt><dd>{ragContextLabel(analysis.rag_context_status)}</dd></div>
          </dl>
          <h4>근거로 쓴 기준</h4>
          {(analysis.definition_docs_used ?? []).length > 0 ? (
            <ul className="hs-citations">
              {(analysis.definition_docs_used ?? []).map((item, index) => (
                <li key={`${item.doc_id ?? "definition"}-${index}`}>
                  <strong>{item.title ?? item.doc_id ?? "문서 ID 없음"}</strong>
                  <span>
                    {[item.section, item.source_label].filter(Boolean).join(" · ")}
                    {item.source_url && <> · <a href={item.source_url} target="_blank" rel="noopener noreferrer">원문 <ExternalLink size={12} aria-hidden /></a></>}
                  </span>
                  {!item.title && item.doc_id && <span className="hs-code">{item.doc_id}</span>}
                </li>
              ))}
            </ul>
          ) : <p>인용한 기준 문서가 없습니다.</p>}
          <h4>비슷한 사례</h4>
          {(analysis.similar_cases_used ?? []).length > 0 ? (
            <ul className="hs-citations">
              {(analysis.similar_cases_used ?? []).map((item, index) => (
                <li key={`${item.doc_id ?? "case"}-${index}`}>
                  <span className="hs-code">{item.doc_id ?? "문서 ID 없음"}</span>
                  <span>{item.source_dataset ?? "출처 기록 없음"}{item.mapped_categories?.length ? ` · ${item.mapped_categories.map(categoryLabel).join(", ")}` : ""}</span>
                </li>
              ))}
            </ul>
          ) : <p>인용한 비슷한 사례가 없습니다.</p>}
          <p className="hs-home-note">비슷한 사례는 비교용 참고 자료이며, 최종 판단이나 법적 근거가 아닙니다.</p>
        </details>
      </aside>
    </article>
  );
}
