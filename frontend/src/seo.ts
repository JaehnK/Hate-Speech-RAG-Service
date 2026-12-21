/**
 * Page titles and the search/preview metadata the static HTML carries.
 * scripts/seo.mjs writes one HTML file per indexable route from ROUTES at build time, because link
 * previews (KakaoTalk, Slack, LinkedIn) read the HTML and never run this app.
 */
export const SITE_ORIGIN = "https://hatescope.jaehunk.com";
export const SITE_NAME = "HATESCOPE";
export const SAMPLE_REPORT_ID = "eae3ff5b-feb4-48fd-b7de-8ebc306c5856";

/**
 * `body` is static HTML put inside #root of the route's built page, so crawlers that do not run
 * JavaScript (Naver's) still read the page's text; the app replaces it as soon as it starts.
 */
export type RouteMeta = { title: string; description: string; body?: string };

const NAV = `<nav><a href="/">분석하기</a> · <a href="/samples">샘플 보고서</a> · <a href="/rag-methodology">방법론</a> · <a href="/privacy">개인정보처리방침</a></nav>`;

export const ROUTES: Record<string, RouteMeta> = {
  "/": {
    title: "HATESCOPE · 유튜브 댓글 혐오표현 분석",
    description: "유튜브 영상의 댓글과 자막을 한 줄씩 읽고, 혐오표현인지를 분류 기준·법령·비슷한 사례를 근거로 판정합니다.",
    body: `<h1>유튜브 댓글, 한 줄씩 읽고 근거를 답니다</h1>
<p>HATESCOPE는 유튜브 영상 주소를 넣으면 댓글과 답글, 자막을 모아 한 줄씩 혐오표현인지 판정하는 서비스입니다. 판정마다 분류 기준, 국가인권위원회 안내서 같은 국내외 규범, 사람이 먼저 판정해 둔 비슷한 댓글을 근거로 붙입니다.</p>
<p>결과는 집단 혐오, 모욕·욕설, 혐오 아님으로 나뉘고, 연령 비하·지역 비하·성별 비하 같은 유형과 AI 총평, 답글이 오간 구조를 보고서로 보여줍니다. Google 로그인만 하면 무료로 2번 분석할 수 있습니다.</p>
<p>사람이 아니라 표현을 판정합니다. AI 판정은 참고용이며 법적 판단이 아닙니다.</p>
${NAV}`,
  },
  "/samples": {
    title: "샘플 보고서 · HATESCOPE",
    description: "실제 유튜브 영상의 댓글을 분석한 공개 샘플 보고서입니다. 댓글 작성자 이름은 가렸습니다.",
    body: `<h1>샘플 보고서</h1>
<p>실제 유튜브 영상의 댓글을 HATESCOPE로 분석한 공개 보고서입니다. 작성자는 실제 계정과 연결되지 않는 가명으로 바꿨습니다.</p>
<p><a href="/reports/${SAMPLE_REPORT_ID}">‘한국 세대갈등’ 영상 댓글 분석 보고서 보기</a></p>
${NAV}`,
  },
  "/rag-methodology": {
    title: "방법론 · HATESCOPE",
    description: "분류 기준, 국내외 규범 16개, 사람이 판정해 둔 댓글 17만여 건을 근거로 쓰는 판정 방식과 측정한 정확도를 설명합니다.",
    body: `<h1>Three-Vector RAG 판정 방식</h1>
<p>댓글·답글·자막 구간마다 세 가지 근거를 따로 찾아 판정합니다. 첫째는 16개 항목의 혐오표현 분류 기준, 둘째는 국내외 규범 16개를 나눈 58개 조항(법령, 심의 기준, 국가인권위원회 안내서 등), 셋째는 K-HATERS 등 사람이 먼저 판정해 둔 댓글 172,157건 가운데 뜻이 가까운 사례입니다.</p>
<p>판정 정확도는 공개 데이터 970건으로 측정했고, 비용을 줄이는 가벼운 모델(Jev) 사전 필터도 같은 기준으로 검증했습니다. 검색 결과는 사실의 증명이나 자동화된 최종 판단으로 취급하지 않습니다.</p>
${NAV}`,
  },
  "/privacy": {
    title: "개인정보처리방침 · HATESCOPE",
    description: "HATESCOPE가 모으는 정보, 쓰는 목적, 보관 기간, 처리를 맡기는 곳과 이용자의 권리를 설명합니다.",
    body: `<h1>개인정보처리방침</h1>
<p>HATESCOPE가 모으는 정보(Google 로그인 정보, 분석 기록, 쿠키 없는 방문 집계), 쓰는 목적, 보관 기간, 처리를 맡기는 곳(Google Cloud, Anthropic, Upstage, YouTube API 서비스)과 이용자의 권리를 설명합니다.</p>
<p>문의: hatescope@jaehunk.com</p>
${NAV}`,
  },
  [`/reports/${SAMPLE_REPORT_ID}`]: {
    title: "‘한국 세대갈등’ 영상 댓글 분석 · HATESCOPE 샘플 보고서",
    description: "댓글 2,343개 가운데 54.6%가 혐오·모욕으로 판정됐고, 그 중심에는 연령 비하가 있었습니다. 판정마다 근거를 붙인 샘플 보고서입니다.",
    body: `<h1>‘한국 세대갈등’ 영상 댓글 분석</h1>
<p>판정한 댓글 2,343개 가운데 54.6%가 혐오로 분류됐고, 그 중심에는 연령 비하 표현이 있습니다. 집단 혐오는 1,011개(43.1%), 모욕·욕설은 268개(11.4%), 혐오 아님은 1,064개(45.4%)입니다.</p>
<p>혐오 판정 댓글 가운데 연령 비하가 769개로 가장 많고, 판정마다 분류 기준, 국내외 규범, 비슷한 사례를 근거로 붙였습니다. 작성자는 가명으로 바꿨습니다.</p>
${NAV}`,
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
