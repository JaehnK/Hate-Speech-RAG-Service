import { Heading } from "@astryxdesign/core/Heading";
import type { ReactNode } from "react";

import { PageHeader } from "../ui/common";

/** Where people send privacy requests. Empty: only the in-app feedback box is offered. */
const CONTACT_EMAIL = "hatescope@jaehunk.com";
const EFFECTIVE_DATE = "2026년 12월 23일";

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="hs-section">
      <Heading level={2}>{title}</Heading>
      {children}
    </section>
  );
}

export function PrivacyPage() {
  return (
    <div className="hs-page hs-page--narrow hs-privacy">
      <PageHeader
        title="개인정보처리방침"
        description={`HATESCOPE는 개인이 운영하는 비영리 포트폴리오 서비스입니다. 어떤 정보를 왜 모으고 어디에 맡기는지 적었습니다. 시행일 ${EFFECTIVE_DATE}.`}
      />

      <Part title="1. 모으는 정보">
        <ul className="hs-list">
          <li><strong>Google 로그인:</strong> Google 계정 식별값, 이메일, 이름, 프로필 사진 주소</li>
          <li><strong>로그인 세션:</strong> 세션 쿠키, 접속 IP, 브라우저 정보(User-Agent), 마지막 접속 시각</li>
          <li><strong>방문 집계(로그인하지 않아도):</strong> 접속 IP와 브라우저 정보를 그날만 쓰는 무작위 값과 섞어 만든 해시, 날짜, 처음 연 페이지, 들어온 경로(검색 사이트 이름 등). IP와 브라우저 정보 원본은 저장하지 않습니다.</li>
          <li><strong>서비스 이용:</strong> 분석을 요청한 영상 주소, 분석 결과와 보고서, 무료 분석 사용 기록, ‘의견 보내기’로 보낸 내용</li>
          <li><strong>직접 등록한 경우:</strong> Anthropic API 키(암호화해서 저장하고, 화면에는 끝자리만 보여줍니다)</li>
        </ul>
      </Part>

      <Part title="2. 분석 대상인 유튜브 공개 댓글">
        <ul className="hs-list">
          <li>분석을 요청한 영상의 공개 댓글과 답글(작성자 표시 이름, 채널 ID, 본문, 좋아요 수, 작성 시각)과 공개 자막을 YouTube API로 가져옵니다.</li>
          <li>목적은 표현의 혐오 여부 판정뿐이며, 사람의 성향을 판단하거나 프로필을 만들지 않습니다.</li>
          <li>보고서 화면과 내려받은 파일에서 작성자와 본문 속 @아이디는 실제 계정과 연결되지 않는 가명으로 보입니다. 보고서를 만든 사람만 자기 화면에서 실명 보기를 켤 수 있습니다.</li>
          <li>자신의 댓글이 분석에 쓰이지 않기를 원하면 아래 연락처로 알려 주세요. 확인 후 지웁니다.</li>
        </ul>
      </Part>

      <Part title="3. 쓰는 목적">
        <ul className="hs-list">
          <li>로그인과 본인 확인, 부정 이용 방지</li>
          <li>댓글 분석 실행과 결과 보관, 무료 분석 횟수 관리</li>
          <li>오류 확인과 서비스 개선(보내 주신 의견 포함)</li>
          <li>하루 방문자 수와, 방문에서 분석까지 이어지는 비율 같은 이용 통계</li>
        </ul>
        <p className="hs-home-note">광고, 마케팅, 외부 판매에는 쓰지 않습니다. 외부 방문 분석 도구나 광고용 추적 도구도 쓰지 않습니다.</p>
      </Part>

      <Part title="4. 보관 기간과 파기">
        <ul className="hs-list">
          <li>계정 정보와 분석 기록: 계정 삭제를 요청할 때까지 보관하고, 요청을 받으면 지체 없이 지웁니다.</li>
          <li>로그인 세션: 마지막 사용 후 14일이 지나면 만료됩니다.</li>
          <li>방문 집계: 해시를 만드는 무작위 값은 그날이 지나면 지웁니다. 그 뒤로는 남은 기록으로 누구였는지 되돌릴 수 없으며, 통계용으로만 보관합니다.</li>
          <li>직접 지운 보고서: 화면과 공유 링크에서 바로 사라지고, 데이터는 계정 삭제 때 함께 지웁니다.</li>
          <li>Anthropic API 키: 설정 화면에서 언제든 직접 지울 수 있습니다.</li>
        </ul>
      </Part>

      <Part title="5. 처리를 맡기는 곳과 국외 이전">
        <p className="hs-home-note">서비스를 돌리기 위해 아래 업체의 서비스를 씁니다. 정보는 각 서비스를 쓸 때 암호화된 통신으로 전달됩니다.</p>
        <ul className="hs-list">
          <li><strong>Google Cloud (미국):</strong> 서버와 데이터베이스 운영. 위 1·2번 정보 전체를 미국 리전에 보관합니다.</li>
          <li><strong>Google (미국):</strong> Google 로그인</li>
          <li><strong>Anthropic (미국):</strong> 댓글·자막 본문과 판정에 필요한 근거 문서를 보내 판정을 받습니다. 이용자의 계정 정보는 보내지 않습니다.</li>
          <li><strong>TypeSafe AI (미국):</strong> 기본으로 선택되는 ‘절약’ 방식에서, 혐오가 아닌 것이 확실한 댓글을 먼저 걸러내기 위해 댓글·답글·자막 본문을 보냅니다. 작성자 정보와 이용자의 계정 정보는 함께 보내지 않습니다. 보낸 내용의 보관은 <a href="https://typesafe.ai/legal/privacy-policy" target="_blank" rel="noreferrer">TypeSafe 개인정보처리방침</a>을 따릅니다.</li>
          <li><strong>Upstage (대한민국):</strong> 비슷한 사례를 찾기 위해 댓글 본문을 보내 검색용 벡터로 바꿉니다.</li>
          <li><strong>YouTube API 서비스:</strong> 공개 댓글과 자막을 가져옵니다. <a href="https://www.youtube.com/t/terms" target="_blank" rel="noreferrer">YouTube 서비스 약관</a>과 <a href="https://policies.google.com/privacy" target="_blank" rel="noreferrer">Google 개인정보처리방침</a>이 함께 적용됩니다.</li>
        </ul>
      </Part>

      <Part title="6. 쿠키">
        <p className="hs-home-note">로그인 상태를 유지하는 쿠키만 씁니다. 방문 수를 셀 때는 쿠키를 쓰지 않습니다. 브라우저 설정에서 쿠키를 막을 수 있지만, 그러면 로그인이 필요한 기능을 쓸 수 없습니다.</p>
      </Part>

      <Part title="7. 이용자의 권리">
        <p className="hs-home-note">언제든 내 정보의 열람, 정정, 삭제, 처리 정지를 요청할 수 있습니다. 보고서 삭제와 API 키 삭제는 화면에서 직접 할 수 있고, 계정 삭제와 그 밖의 요청은 아래 연락처로 보내 주세요.</p>
      </Part>

      <Part title="8. 안전하게 지키는 방법">
        <ul className="hs-list">
          <li>모든 통신은 HTTPS로 암호화합니다.</li>
          <li>API 키는 암호화해서 저장하고, 세션 토큰은 해시로만 저장합니다.</li>
          <li>데이터베이스는 외부에서 직접 접속할 수 없고, 운영자만 접근합니다.</li>
        </ul>
      </Part>

      <Part title="9. 연락처">
        <p className="hs-home-note">
          개인정보 보호책임자: HATESCOPE 운영자
          {CONTACT_EMAIL ? <> · <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a></> : <> · 로그인 후 보고서 화면 아래 ‘의견 보내기’</>}
        </p>
        <p className="hs-home-note">이 방침이 바뀌면 이 페이지에 시행일과 함께 알립니다.</p>
      </Part>
    </div>
  );
}
