/**
 * Page titles and the search/preview metadata the static HTML carries.
 * scripts/seo.mjs writes one HTML file per indexable route from ROUTES at build time, because link
 * previews (KakaoTalk, Slack, LinkedIn) read the HTML and never run this app.
 */
export const SITE_ORIGIN = "https://hatescope.jaehunk.com";
export const SITE_NAME = "HATESCOPE";
export const SAMPLE_REPORT_ID = "eae3ff5b-feb4-48fd-b7de-8ebc306c5856";

export type RouteMeta = { title: string; description: string };

export const ROUTES: Record<string, RouteMeta> = {
  "/": {
    title: "HATESCOPE · 유튜브 댓글 혐오표현 분석",
    description: "유튜브 영상의 댓글과 자막을 한 줄씩 읽고, 혐오표현인지를 분류 기준·법령·비슷한 사례를 근거로 판정합니다.",
  },
  "/samples": {
    title: "샘플 보고서 · HATESCOPE",
    description: "실제 유튜브 영상의 댓글을 분석한 공개 샘플 보고서입니다. 댓글 작성자 이름은 가렸습니다.",
  },
  "/rag-methodology": {
    title: "방법론 · HATESCOPE",
    description: "분류 기준, 국내외 규범 16개, 사람이 판정해 둔 댓글 17만여 건을 근거로 쓰는 판정 방식과 측정한 정확도를 설명합니다.",
  },
  [`/reports/${SAMPLE_REPORT_ID}`]: {
    title: "‘한국 세대갈등’ 영상 댓글 분석 · HATESCOPE 샘플 보고서",
    description: "댓글 2,343개 가운데 54.6%가 혐오·모욕으로 판정됐고, 그 중심에는 연령 비하가 있었습니다. 판정마다 근거를 붙인 샘플 보고서입니다.",
  },
};

const PRIVATE_TITLES: Record<string, string> = {
  "/history": "내 분석",
  "/settings": "설정",
  "/jobs": "분석 진행",
  "/reports": "분석 보고서",
};

/** The document title for a path; reports refine it once their video title loads. */
export function titleFor(pathname: string): string {
  const known = ROUTES[pathname];
  if (known) return known.title;
  const section = Object.keys(PRIVATE_TITLES).find((prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`));
  return section ? `${PRIVATE_TITLES[section]} · ${SITE_NAME}` : ROUTES["/"].title;
}
