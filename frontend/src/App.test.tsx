import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import App from "./App";
import { TierPicker } from "./pages/HomePage";
import { HateCommentCard } from "./report/HateCommentCard";

describe("public navigation", () => {
  it("renders the home page inside the shared shell while the session loads", () => {
    const html = renderToStaticMarkup(
      <MemoryRouter initialEntries={["/"]}>
        <App />
      </MemoryRouter>,
    );

    expect(html).toContain('alt="HATESCOPE"');
    expect(html).toContain("한 줄씩 읽고");
    expect(html).toContain("AI 판정은 법적 판단이 아닙니다");
    expect(html).toContain("방법론");
    expect(html).not.toContain("API 문서");
    expect(html).not.toContain('href="/docs"');
    expect(html).not.toContain("/api/health/readiness");
  });
});

describe("hate comment evidence", () => {
  it("renders expandable reasoning and cited references", () => {
    const html = renderToStaticMarkup(
      <HateCommentCard comment={{
        comment_snapshot_id: "snapshot-id",
        youtube_comment_id: "youtube-comment-id",
        is_reply: false,
        parent_youtube_comment_id: null,
        author_display_name: null,
        author_channel_id: null,
        text_original: "표현 원문",
        like_count: 10,
        published_at: null,
        analysis: {
          status: "succeeded",
          is_hate_speech: true,
          categories: ["age"],
          target_group: "노년층",
          hate_type: "집단 일반화",
          reasoning: "연령을 이유로 집단 전체를 비하합니다.",
          rag_context_status: "complete",
          similar_cases_used: [{ doc_id: "k-haters:train:42", source_dataset: "k-haters", mapped_categories: ["age"], score: 0.8 }],
          definition_docs_used: [
            { doc_id: "category:age:0", source_id: "internal_taxonomy", retrieval_tags: ["age"], source_label: "HateScope 분류 기준" },
            { doc_id: "normative:kr-kcsc-info-review-rule:1:abc", title: "정보통신에 관한 심의규정", section: "제8조 제3호 바목: 차별·편견 조장", source_url: "https://www.law.go.kr/x", source_label: "국내 법령·심의규정" },
          ],
        },
      }} />,
    );

    expect(html).toContain('<details class="hs-entry-more">');
    expect(html).toContain("<summary>판정 근거 보기</summary>");
    expect(html).toContain('aria-label="판정 근거"');
    expect(html).toContain("판정 근거 보기");
    expect(html).toContain("연령을 이유로 집단 전체를 비하합니다.");
    expect(html).toContain("K-HATERS 42번");
    expect(html).not.toContain("k-haters:train:42");
    expect(html).not.toContain("category:age:0");
    expect(html).toContain("HateScope 분류 기준");
    expect(html).toContain("정보통신에 관한 심의규정");
    expect(html).toContain("제8조 제3호 바목");
    expect(html).toContain("근거로 쓴 기준");
    expect(html).toContain("유형 정의 + 비슷한 사례");
    expect(html).toContain('rel="noopener noreferrer"');
  });

  it("labels a non-hate comment shown in an author's view as not hate", () => {
    const html = renderToStaticMarkup(
      <HateCommentCard comment={{
        comment_snapshot_id: "s2", youtube_comment_id: "c2", is_reply: true, parent_youtube_comment_id: "c1",
        author_display_name: "익명-ABCDEF", author_channel_id: "aabcdef", text_original: "평범한 답글", like_count: 0, published_at: null,
        analysis: {
          status: "succeeded", is_hate_speech: false, categories: ["unclassified"], target_scope: "none", target_group: null, hate_type: null,
          reasoning: "모욕이 없다.", rag_context_status: "complete", similar_cases_used: [], definition_docs_used: [],
        },
      }} />,
    );
    expect(html).toContain("혐오 아님");
    expect(html).toContain('data-verdict="none"');
    expect(html).toContain("혐오가 아닙니다.");
    expect(html).not.toContain("집단 혐오");
  });
});

describe("analysis tier picker", () => {
  it("shows one Jev switch for a prefilter / no-prefilter pair, the overview switch and the cost, all in view", () => {
    const base = { model: "claude-haiku-5-5", benchmark_accuracy: 0.767, benchmark_f1: 0.818 };
    const tiers = [
      { ...base, key: "economy", label: "절약", summary: "s", model_label: "Jev 1.14 + Claude Haiku 5.5", jev_prefilter: true, usd_per_1000_comments: 1.25 },
      { ...base, key: "standard", label: "기본", summary: "s", model_label: "Claude Haiku 5.5", jev_prefilter: false, usd_per_1000_comments: 1.45 },
    ];
    const off = renderToStaticMarkup(<TierPicker value="standard" onChange={() => undefined} disabled={false} tiers={tiers} />);
    const on = renderToStaticMarkup(<TierPicker value="economy" onChange={() => undefined} overview onOverviewChange={() => undefined} disabled={false} tiers={tiers} />);

    expect(off).not.toContain("<details");
    expect(off).toContain("댓글 1,000개에 약 $1.45");
    expect(on).toContain("댓글 1,000개에 약 $1.25");
    expect(off).not.toContain("AI 총평 쓰기");
    expect(on).toMatch(/type="checkbox" role="switch"[^>]*checked[^>]*\/><span class="hs-switch-track" aria-hidden="true"><\/span><span>AI 총평 쓰기/);
    expect(off).toContain('role="switch"');
    expect(off).not.toContain('type="radio"');
    expect(off).toContain('가벼운 모델(Jev)로 먼저 거르기<span class="hs-switch-hint"> · 14% 저렴, 정확도 같음</span>');
    expect(on).toMatch(/type="checkbox"[^>]*checked/);
  });

  it("shows plain labels with the model name and measured figures", () => {
    const html = renderToStaticMarkup(
      <TierPicker
        value="standard"
        onChange={() => undefined}
        disabled={false}
        tiers={[
          { key: "standard", label: "기본", summary: "모든 댓글을 AI가 분석합니다.", model: "m", model_label: "Claude Haiku 4.5", jev_prefilter: false, benchmark_accuracy: 0.748, benchmark_f1: 0.804, usd_per_1000_comments: 6.2 },
          { key: "max", label: "최고 정밀", summary: "가장 큰 AI 모델로 분석합니다.", model: "m2", model_label: "Claude Opus 5.5", jev_prefilter: false, benchmark_accuracy: null, benchmark_f1: null, usd_per_1000_comments: null },
        ]}
      />,
    );

    expect(html).toContain("기본");
    expect(html).toContain("Claude Haiku 4.5");
    expect(html).toContain("정확도 75%");
    expect(html).toContain("댓글 1,000개당 약 $6.20");
    expect(html).toContain('type="radio"');
    expect(html).toContain("비용은 등록한 Anthropic 키로 청구되는 추정치");
  });
});
