import { AppShell } from "@astryxdesign/core/AppShell";
import { Avatar } from "@astryxdesign/core/Avatar";
import { Button } from "@astryxdesign/core/Button";
import { DropdownMenu } from "@astryxdesign/core/DropdownMenu";
import { Spinner } from "@astryxdesign/core/Spinner";
import { TopNav, TopNavItem } from "@astryxdesign/core/TopNav";
import { useEffect } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";

import { recordVisit } from "../api";
import { AUTHOR, titleFor } from "../seo";

import { useSession } from "../session";

let visitSent = false;

export function AppLayout() {
  const { pathname } = useLocation();
  useEffect(() => {
    document.title = titleFor(pathname);
  }, [pathname]);
  useEffect(() => {
    if (visitSent) return; // once per page load; the server keeps one row per visitor a day
    visitSent = true;
    const params = new URLSearchParams(window.location.search);
    recordVisit(window.location.pathname, params.get("utm_source") ?? params.get("ref") ?? (document.referrer || null));
  }, []);
  return (
    <AppShell variant="wash" height="auto" topNav={<Header />}>
      <Outlet />
      <footer className="hs-footer">
        <span>© HATESCOPE</span>
        <Link to="/privacy">개인정보처리방침</Link>
        <a href={AUTHOR.url} target="_blank" rel="me noopener">GitHub</a>
      </footer>
    </AppShell>
  );
}

/** The wordmark; the light-on-dark artwork in dark mode, since the ink one disappears there. */
export function BrandLogo({ height = 24 }: { height?: number }) {
  const width = Math.round((height * 580) / 95);
  return (
    <picture>
      <source srcSet="/brand/hatescope-logo-reverse.svg" media="(prefers-color-scheme: dark)" />
      <img src="/brand/hatescope-logo.svg" alt="HATESCOPE" width={width} height={height} className="hs-wordmark" />
    </picture>
  );
}

function Header() {
  const { session, signIn, signOut } = useSession();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const active = (prefix: string) => pathname === prefix || pathname.startsWith(`${prefix}/`);
  const onHome = pathname === "/";

  async function onSignOut() {
    await signOut();
    navigate("/");
  }

  return (
    <TopNav
      label="주 메뉴"
      heading={<Link className="hs-brand" to="/" aria-label="HATESCOPE 홈"><BrandLogo /></Link>}
      endContent={
        <div className="hs-header-end">
          <TopNavItem label="샘플 보고서" href="/samples" />
          <TopNavItem label="방법론" href="/rag-methodology" isSelected={active("/rag-methodology")} />
          {session && <TopNavItem label="내 분석" href="/history" isSelected={active("/history") || active("/jobs")} />}
          {!onHome && <TopNavItem label="새 분석" href="/" />}
          {session === undefined ? (
            <Spinner size="sm" aria-label="로그인 상태 확인 중" />
          ) : session === null ? (
            <Button size="sm" variant="ghost" label="Google 로그인" onClick={signIn} />
          ) : (
            <DropdownMenu
              alignment="end"
              hasChevron={false}
              renderTrigger={(props) => (
                <button {...props} type="button" className="hs-account-trigger" aria-label="계정 메뉴">
                  <Avatar size="sm" name={session.display_name ?? session.email} src={session.avatar_url ?? undefined} tooltip={false} />
                </button>
              )}
              items={[
                {
                  type: "section",
                  title: session.display_name ?? session.email,
                  items: [
                    { label: "계정 설정", href: "/settings" },
                    { label: "로그아웃", onClick: () => void onSignOut() },
                  ],
                },
              ]}
            />
          )}
        </div>
      }
    />
  );
}
