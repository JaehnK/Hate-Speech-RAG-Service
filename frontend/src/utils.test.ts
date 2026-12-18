import { describe, expect, it } from "vitest";

import { categoryLabel, formatPlaybackTime, itemProgressText, ratioPercent, readableReasoning, reportIdFromPath } from "./utils";

describe("report helpers", () => {
  it("extracts a report id from an API path", () => {
    expect(reportIdFromPath("/api/reports/report-123")).toBe("report-123");
    expect(reportIdFromPath(null)).toBeNull();
  });

  it("calculates safe percentages", () => {
    expect(ratioPercent(4, 10)).toBe(40);
    expect(ratioPercent(4, 0)).toBe(0);
  });

  it("formats transcript timestamps", () => {
    expect(formatPlaybackTime(7.8)).toBe("0:07");
    expect(formatPlaybackTime(3661)).toBe("1:01:01");
  });

  it("formats detailed RAG item progress", () => {
    expect(itemProgressText("analyze_comments", { total: 404, completed: 127, succeeded: 125, failed: 2 }))
      .toBe("댓글·답글 127 / 404 완료 · 성공 125 · 실패 2");
    expect(itemProgressText("analyze_script", { total: 33, completed: 10, succeeded: 10, failed: 0 }))
      .toContain("세그먼트 10 / 33 완료");
  });

  it("translates canonical category codes for display", () => {
    expect(categoryLabel("identity")).toBe("출신·인종·종교·장애 등 비하");
    expect(categoryLabel("state_authority")).toBe("정부·공직자 공격");
    expect(categoryLabel("non_state_community")).toBe("지지층·진영 비하 (이전 분류)");
    expect(categoryLabel("political_actor")).toBe("정치인·정당·기관 공격");
    expect(categoryLabel("political_camp")).toBe("지지층·진영 비하");
    expect(categoryLabel("unclassified")).toBe("혐오 아님");
  });

  it("preserves an unknown category code in the fallback label", () => {
    expect(categoryLabel("future_category")).toBe("알 수 없는 분류 (future_category)");
  });
});

describe("readable reasoning", () => {
  it("turns category codes and output fields into Korean words", () => {
    expect(readableReasoning("political_actor와 profanity를 함께 선택하고 target_scope는 group으로 판정한다."))
      .toBe("'정치인·정당·기관 공격'와 '욕설·모욕·기타 공격'를 함께 선택하고 대상 범위는 집단으로 판정한다.");
    expect(readableReasoning("대상은 한 개인이므로 individual이다. 정치 카테고리는 쓰지 않는다")).toBe("대상은 한 개인이므로 개인 대상이다. 정치 유형는 쓰지 않는다");
    expect(readableReasoning(null)).toBe("");
  });
});
