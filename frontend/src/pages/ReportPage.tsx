import { Banner } from "@astryxdesign/core/Banner";
import { Skeleton } from "@astryxdesign/core/Skeleton";
import { type FormEvent, lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { type CommentFilters, type CommentLines, createExport, getCommentLines, getExport, getHateComments, getReport, getReportNetwork, getReportOverview, getScriptSegments, deleteReport, sendFeedback, setReportSharing } from "../api";
import { errorMessage } from "../labels";
import { useSession } from "../session";
import { HateCommentCard, VERDICT_LABELS } from "../report/HateCommentCard";
import type { CommentNetwork, Report, ReportComment, ReportCommentPage, ReportOverview, ReportScriptSegment, ReportScriptSegmentPage } from "../types";
import { ErrorState, SkeletonBlock, SkeletonLines } from "../ui/common";
import { categoryLabel, formatDate, formatDay, formatNumber, formatPlaybackTime, ratioPercent, readableReasoning } from "../utils";

/*
 * Report, after design-handoff/hatescope-redesign/design/source/Report4.dc.html:
 * donut and a sentence whose numbers filter everything below, all comments as a strip,
 * comments with their grounds in the margin, top types and cited sources, the transcript,
 * and the reply graph (red on replies only).
 */

const CommentNetworkGraph = lazy(() => import("../CommentNetworkGraph").then((module) => ({ default: module.CommentNetworkGraph })));

type Pick = "group" | "insult" | "none" | null;
type ActiveFilter = { kind: "category"; value: string } | { kind: "author"; value: string; label: string } | null;

const PAGE = 40;

export function ReportPage() {
  const { reportId = "" } = useParams();
  const [report, setReport] = useState<Report | null>(null);
  const [lines, setLines] = useState<CommentLines | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [exporting, setExporting] = useState<string | null>(null);
  const [pick, setPick] = useState<Pick>(null);
  const [filter, setFilter] = useState<ActiveFilter>(null);
  // Owner only, this screen only: real authors instead of pseudonyms. Off on every visit.
  const [reveal, setReveal] = useState(false);
  const videoTitle = report?.video.title ?? report?.title;

  useEffect(() => {
    if (videoTitle) document.title = `${videoTitle} 댓글 분석 · HATESCOPE`;
  }, [videoTitle]);

  useEffect(() => {
    let active = true;
    setReport(null);
    setLines(null);
    setError(null);
    setPick(null);
    setFilter(null);
    setReveal(false);
    void getReport(reportId).then((value) => { if (active) setReport(value); }).catch((cause) => { if (active) setError(errorMessage(cause)); });
    void getCommentLines(reportId).then((value) => { if (active) setLines(value); }).catch(() => undefined);
    return () => { active = false; };
  }, [reportId]);

  async function toggleReveal(next: boolean) {
    setReveal(next);
    // Author filters hold the old names' keys, which mean nothing after the switch.
    if (filter?.kind === "author") setFilter(null);
    try {
      setReport(await getReport(reportId, next));
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }

  async function exportReport(format: "html" | "xlsx") {
    setExporting(format);
    setExportError(null);
    try {
      const created = await createExport(reportId, format, reveal);
      const result = await getExport(created.export_id);
      if (!result.download_url) throw new Error("내보내기 파일이 아직 준비되지 않았습니다. 잠시 후 다시 시도해주세요.");
      window.location.assign(result.download_url);
    } catch (cause) {
      setExportError(errorMessage(cause));
    } finally {
      setExporting(null);
    }
  }

  if (error) return <ErrorState message={error} />;
  if (!report) return <ReportSkeleton />;

  const toComments = () => document.getElementById("comments")?.scrollIntoView({ behavior: "smooth", block: "start" });
  const showAuthor = (authorKey: string, label: string) => {
    if (authorKey.startsWith("anonymous:")) return;
    setPick(null);
    setFilter({ kind: "author", value: authorKey, label });
    toComments();
  };
  const showCategory = (value: string) => { setPick(null); setFilter({ kind: "category", value }); toComments(); };
  const collected = report.collection_summary.comments_collected + report.collection_summary.replies_collected;

  return (
    <div className="hs-report">
      <header className="hs-report-head">
        <h1>{report.video.title ?? report.title}</h1>
        {(report.can_manage !== false || report.is_public_sample) && <div className="hs-report-downloads">
          <button type="button" className="hs-textlink" onClick={() => void exportReport("html")} disabled={exporting !== null} aria-busy={exporting === "html"}>{exporting === "html" ? "만드는 중…" : "HTML 내려받기"}</button>
          <button type="button" className="hs-textlink" onClick={() => void exportReport("xlsx")} disabled={exporting !== null} aria-busy={exporting === "xlsx"}>{exporting === "xlsx" ? "만드는 중…" : "Excel 내려받기"}</button>
        </div>}
      </header>
      <VideoSource report={report} collected={collected} />
      {report.can_manage && !report.is_public_sample && (
        <div className="hs-report-manage">
          <ShareControl reportId={reportId} isShared={Boolean(report.is_shared)} onChange={(isShared) => setReport({ ...report, is_shared: isShared })} />
          <label className="hs-analyze-option hs-switch">
            <input type="checkbox" role="switch" checked={reveal} onChange={(event) => void toggleReveal(event.target.checked)} />
            <span className="hs-switch-track" aria-hidden="true" />
            <span>작성자 실명 보기<span className="hs-switch-hint"> · {reveal ? "나에게만 실제 아이디가 보입니다. 캡처하거나 내려받기 전에 꺼 주세요" : "끄면 나에게도 가명으로 보입니다. 공유 링크로 보는 사람은 항상 가명입니다"}</span></span>
          </label>
          <DeleteControl reportId={reportId} />
        </div>
      )}

      {exportError && <Banner status="error" title="내려받지 못했습니다" description={exportError} isDismissable onDismiss={() => setExportError(null)} />}
      {report.failure_summary.length > 0 && <Banner status="warning" title="일부 단계를 건너뛰었습니다" description="아래 결과는 모을 수 있었던 데이터만으로 만든 것입니다." />}

      <Review reportId={reportId} />
      <Overview report={report} lines={lines} pick={pick} onPick={(next) => { setFilter(null); setPick(next); }} onCategory={showCategory} />
      <TypesAndSources report={report} lines={lines} onCategory={showCategory} />
      <CommentsSection
        reportId={reportId}
        report={report}
        pick={pick}
        filter={filter}
        reveal={reveal}
        onClear={() => { setPick(null); setFilter(null); }}
      />
      <ScriptSection reportId={reportId} report={report} />
      <NetworkSection reportId={reportId} reveal={reveal} onShowAuthor={showAuthor} />
      {report.is_public_sample && <p className="hs-home-note hs-report-foot">공개 샘플은 작성자를 실제 계정과 연결되지 않는 가명으로 보여줍니다. 본문 속 @아이디도 같은 방식으로 바꿨습니다.</p>}
      {!report.is_public_sample && report.is_shared && report.can_manage === false && <p className="hs-home-note hs-report-foot">공유 링크로 보는 보고서는 작성자를 실제 계정과 연결되지 않는 가명으로 보여줍니다. 본문 속 @아이디도 같은 방식으로 바꿨습니다.</p>}
      <FeedbackBox reportId={reportId} />
    </div>
  );
}

/* ---------- Feedback (signed-in readers) ---------- */

function FeedbackBox({ reportId }: { reportId: string }) {
  const { session } = useSession();
  const [message, setMessage] = useState("");
  const [state, setState] = useState<"idle" | "sending" | "sent">("idle");
  const [error, setError] = useState<string | null>(null);
  if (!session) return null;

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!message.trim()) return;
    setState("sending");
    setError(null);
    try {
      await sendFeedback(message.trim(), reportId);
      setState("sent");
      setMessage("");
    } catch (cause) {
      setError(errorMessage(cause));
      setState("idle");
    }
  }

  return (
    <section className="hs-report-section hs-feedback" aria-labelledby="feedback-title">
      <h2 id="feedback-title">의견 보내기</h2>
      {state === "sent" ? (
        <p className="hs-home-note" role="status">고맙습니다. 보내주신 의견은 다음 개선에 반영하겠습니다.</p>
      ) : (
        <form onSubmit={(event) => void send(event)}>
          <label htmlFor="feedback-message" className="hs-home-note">판정이 이상한 댓글, 헷갈린 화면, 있었으면 하는 기능 무엇이든 적어 주세요.</label>
          <textarea id="feedback-message" rows={4} maxLength={2000} value={message} onChange={(event) => setMessage(event.target.value)} disabled={state === "sending"} />
          <div className="hs-feedback-actions">
            <button type="submit" className="hs-textlink" disabled={state === "sending" || !message.trim()}>{state === "sending" ? "보내는 중…" : "보내기"}</button>
            {error && <p className="hs-analyze-error" role="alert">{error}</p>}
          </div>
        </form>
      )}
    </section>
  );
}

/* ---------- Link sharing (owner only) ---------- */

function ShareControl({ reportId, isShared, onChange }: { reportId: string; isShared: boolean; onChange: (isShared: boolean) => void }) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const link = `${window.location.origin}/reports/${reportId}`;

  async function toggle(next: boolean) {
    setSaving(true);
    setError(null);
    try {
      onChange((await setReportSharing(reportId, next)).is_shared);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setSaving(false);
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("링크를 복사하지 못했습니다. 주소창의 주소를 복사해 주세요.");
    }
  }

  return (
    <div className="hs-share">
      <label className="hs-analyze-option hs-switch">
        <input type="checkbox" role="switch" checked={isShared} disabled={saving} onChange={(event) => void toggle(event.target.checked)} />
        <span className="hs-switch-track" aria-hidden="true" />
        <span>링크 공유<span className="hs-switch-hint"> · {isShared ? "로그인 없이 이 주소로 볼 수 있습니다. 작성자는 가명으로 보입니다" : "켜면 로그인 없이 이 주소로 볼 수 있습니다"}</span></span>
      </label>
      {isShared && (
        <button type="button" className="hs-textlink" onClick={() => void copy()} aria-live="polite">{copied ? "복사했습니다" : "링크 복사"}</button>
      )}
      {error && <p className="hs-analyze-error" role="alert">{error}</p>}
    </div>
  );
}

/** Owner only. Asks once inline, then hides the report (the server keeps it with deleted_at). */
function DeleteControl({ reportId }: { reportId: string }) {
  const navigate = useNavigate();
  const [asking, setAsking] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function remove() {
    setDeleting(true);
    setError(null);
    try {
      await deleteReport(reportId);
      navigate("/history", { replace: true });
    } catch (cause) {
      setError(errorMessage(cause));
      setDeleting(false);
    }
  }

  return (
    <div className="hs-delete" role="group" aria-label="보고서 삭제">
      {!asking ? (
        <button type="button" className="hs-textlink hs-textlink--quiet" onClick={() => setAsking(true)}>보고서 삭제</button>
      ) : (
        <>
          <span>이 보고서를 삭제할까요? 내 분석 목록과 공유 링크에서 사라집니다.</span>
          <button type="button" className="hs-textlink hs-textlink--danger" onClick={() => void remove()} disabled={deleting} aria-busy={deleting}>{deleting ? "삭제하는 중…" : "삭제"}</button>
          <button type="button" className="hs-textlink" onClick={() => setAsking(false)} disabled={deleting}>취소</button>
        </>
      )}
      {error && <p className="hs-analyze-error" role="alert">{error}</p>}
    </div>
  );
}

/* ---------- Loading shapes ---------- */

/** The report's opening while it loads: title, video strip, overview and the first figures. */
function ReportSkeleton() {
  return (
    <SkeletonBlock label="보고서를 불러오는 중입니다" className="hs-report hs-report-skeleton">
      <Skeleton radius={0} height={52} width="72%" />
      <Skeleton radius={0} height={52} width="48%" index={1} />
      <div className="hs-report-source">
        <Skeleton radius={0} width={240} height={135} index={2} />
        <div className="hs-report-source-text"><SkeletonLines count={3} start={3} /></div>
      </div>
      <div className="hs-skeleton-gap" />
      <SkeletonLines count={2} height={30} start={4} />
      <div className="hs-review-findings">
        {[0, 1, 2, 3].map((index) => <SkeletonLines key={index} count={3} start={5 + index} />)}
      </div>
    </SkeletonBlock>
  );
}

/** Rows shaped like comment entries. */
function EntrySkeleton({ label, rows = 3 }: { label: string; rows?: number }) {
  return (
    <SkeletonBlock label={label}>
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className="hs-entry hs-entry-skeleton">
          <Skeleton radius={0} width={120} height={16} index={index} />
          <div className="hs-skeleton-grow"><SkeletonLines count={2} height={22} start={index + 1} /></div>
        </div>
      ))}
    </SkeletonBlock>
  );
}

/* ---------- The video the report reads ---------- */

/** Thumbnail and facts of the source video, both linking to it on YouTube. */
function VideoSource({ report, collected }: { report: Report; collected: number }) {
  const href = `https://www.youtube.com/watch?v=${encodeURIComponent(report.youtube_video_id)}`;
  const fallback = `https://i.ytimg.com/vi/${encodeURIComponent(report.youtube_video_id)}/hqdefault.jpg`;
  const { video } = report;
  const facts = [
    video.channel_title,
    video.published_at && `${formatDay(video.published_at)} 게시`,
    video.view_count != null && `조회수 ${formatNumber(video.view_count)}회`,
  ].filter(Boolean).join(" · ");
  return (
    <div className="hs-report-source">
      <a className="hs-report-thumb" href={href} target="_blank" rel="noopener noreferrer" tabIndex={-1} aria-hidden="true">
        <img
          src={video.thumbnail_url ?? fallback}
          alt=""
          width={320}
          height={180}
          loading="lazy"
          onError={(event) => { if (event.currentTarget.src !== fallback) event.currentTarget.src = fallback; }}
        />
      </a>
      <div className="hs-report-source-text">
        {facts && <p className="hs-report-source-facts">{facts}</p>}
        <p className="hs-home-note">{formatDay(report.created_at)} 분석 · 댓글과 답글 {formatNumber(collected)}개</p>
        <a className="hs-report-source-link" href={href} target="_blank" rel="noopener noreferrer">유튜브에서 원본 영상 보기<span aria-hidden="true"> ↗</span><span className="hs-visually-hidden"> (새 창)</span></a>
      </div>
    </div>
  );
}

/* ---------- Overview by the social media PhD ---------- */

/** Claude's reading of the whole report. Written on the first visit, so it may arrive late; hidden if it cannot be written. */
export function Review({ reportId }: { reportId: string }) {
  const [overview, setOverview] = useState<ReportOverview | null>(null);

  useEffect(() => {
    let active = true;
    setOverview(null);
    void getReportOverview(reportId)
      .then((value) => { if (active) setOverview(value); })
      .catch(() => { if (active) setOverview({ status: "unavailable" }); });
    return () => { active = false; };
  }, [reportId]);

  if (overview?.status === "unavailable") return null;
  return (
    <section className="hs-review" aria-labelledby="review-title" aria-busy={overview === null}>
      <p className="hs-review-by" id="review-title">AI 총평</p>
      {overview === null ? (
        <>
          <p className="hs-review-wait" role="status">AI가 보고서를 읽고 총평을 쓰고 있습니다. 처음 여는 보고서는 30초쯤 걸립니다.</p>
          <div className="hs-review-skeleton" aria-hidden="true">
            <SkeletonLines count={2} height={30} />
            <div className="hs-review-findings">
              {[0, 1, 2, 3].map((index) => (
                <div key={index}>
                  <Skeleton radius={0} height={20} width="40%" index={index} />
                  <SkeletonLines count={3} start={index + 1} />
                </div>
              ))}
            </div>
          </div>
        </>
      ) : (
        <>
          <p className="hs-review-headline">{overview.headline}</p>
          <ol className="hs-review-findings">
            {overview.findings.map((finding) => (
              <li key={finding.title}>
                <h3>{finding.title}</h3>
                <p>{finding.body}</p>
              </li>
            ))}
          </ol>
          <p className="hs-home-note">{overview.caveat} 이 글은 AI가 소셜미디어 연구자의 관점을 맡아 이 보고서의 집계만 보고 썼습니다.</p>
        </>
      )}
    </section>
  );
}

/* ---------- Donut, sentence and strip ---------- */

function Overview({ report, lines, pick, onPick, onCategory }: { report: Report; lines: CommentLines | null; pick: Pick; onPick: (pick: Pick) => void; onCategory: (category: string) => void }) {
  const [byType, setByType] = useState(false);
  const summary = report.comment_analysis_summary;
  const judged = summary.succeeded;
  const split = summary.group_hate_count !== undefined;
  const counts = {
    group: split ? summary.group_hate_count ?? 0 : summary.hate_speech_count,
    insult: split ? summary.insult_count ?? 0 : 0,
    none: Math.max(0, judged - summary.hate_speech_count),
  };
  const pct = (count: number) => ratioPercent(count, judged);
  const center = pick ? [pct(counts[pick]), VERDICT_LABELS[pick]] as const : [pct(counts.group + counts.insult), split ? "혐오·모욕" : "혐오표현"] as const;
  const choose = (next: Exclude<Pick, null>) => () => onPick(pick === next ? null : next);
  const failedLengths = lines?.lines.filter((line) => line[2] === "failed").map((line) => line[1]) ?? [];

  const flagged = counts.group + counts.insult;
  const types = typeSegments(summary.category_distribution);
  const canDrill = flagged > 0 && types.length > 0;

  if (byType && canDrill) {
    const total = types.reduce((sum, segment) => sum + segment.count, 0);
    return (
      <section className="hs-overview" aria-label="혐오·모욕 댓글의 세부 유형">
        <div className="hs-overview-top">
          <Donut
            segments={types.map((segment) => ({ key: segment.key, value: segment.count, tone: segment.tone }))}
            total={total}
            center={[ratioPercent(types[0].count, total), types[0].label]}
            label={`혐오·모욕 댓글 ${formatNumber(flagged)}개에 붙은 유형 ${formatNumber(total)}개: ${types.map((segment) => `${segment.label} ${formatNumber(segment.count)}개`).join(", ")}. 누르면 판정 비율로 돌아갑니다`}
            onToggle={() => setByType(false)}
          />
          <div className="hs-overview-text">
            <p className="hs-overview-kicker">혐오·모욕 댓글 {formatNumber(flagged)}개의 세부 유형</p>
            <ul className="hs-leaders hs-type-legend">
              {types.map((segment) => (
                <li key={segment.key}>
                  {segment.categories.length === 1 ? (
                    <button type="button" onClick={() => onCategory(segment.categories[0])} aria-label={`${segment.label} 댓글 ${formatNumber(segment.count)}개 보기`}>
                      <b className="hs-swatch" data-tone={segment.tone} aria-hidden /><span>{segment.label}</span><i aria-hidden /><strong>{formatNumber(segment.count)}</strong><em>{ratioPercent(segment.count, total).toFixed(1)}%</em>
                    </button>
                  ) : (
                    <><b className="hs-swatch" data-tone={segment.tone} aria-hidden /><span>{segment.label}</span><i aria-hidden /><strong>{formatNumber(segment.count)}</strong><em>{ratioPercent(segment.count, total).toFixed(1)}%</em></>
                  )}
                </li>
              ))}
            </ul>
            <p className="hs-home-note">
              한 댓글에 유형이 여럿 붙으면 각각 세어, 붙은 유형 {formatNumber(total)}개를 100%로 나눴습니다. 유형을 누르면 그 댓글만 봅니다.{" "}
              <button type="button" className="hs-textlink" onClick={() => setByType(false)}>판정 비율로 돌아가기</button>
            </p>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="hs-overview" aria-label="판정 요약">
      <div className="hs-overview-top">
        <Donut
          segments={(["group", "insult", "none"] as const).map((key) => ({ key, value: counts[key], tone: key, dim: Boolean(pick && pick !== key) }))}
          total={judged}
          center={center}
          label={`${(["group", "insult", "none"] as const).map((key) => `${VERDICT_LABELS[key]} ${ratioPercent(counts[key], judged).toFixed(1)}%`).join(", ")}${canDrill ? ". 누르면 혐오·모욕 댓글의 세부 유형을 봅니다" : ""}`}
          onToggle={canDrill ? () => setByType(true) : undefined}
        />
        <div className="hs-overview-text">
          <p className="hs-sentence">
            댓글 {formatNumber(judged)}개 가운데{" "}
            <NumberButton verdict="group" count={counts.group} pick={pick} onClick={choose("group")} />는 {split ? "집단 혐오" : "혐오표현"}
            {split && <>, <NumberButton verdict="insult" count={counts.insult} pick={pick} onClick={choose("insult")} />는 모욕·욕설</>}로 판정했습니다.{" "}
            <NumberButton verdict="none" count={counts.none} pick={pick} onClick={choose("none")} />는 혐오가 아닙니다.
          </p>
          <p className="hs-home-note">
            숫자를 누르면 그 댓글만 남습니다.{canDrill ? " 도넛을 누르면 혐오·모욕 댓글의 세부 유형이 나옵니다." : ""}
            {summary.failed > 0 && (failedLengths.length > 0
              ? ` ${formatNumber(Math.min(...failedLengths))}자${failedLengths.length > 1 ? " 이상" : ""}인 댓글 ${formatNumber(summary.failed)}개는 판정에 실패해 뺐습니다.`
              : ` 댓글 ${formatNumber(summary.failed)}개는 판정에 실패해 뺐습니다.`)}
          </p>
        </div>
      </div>
      {lines && lines.lines.length > 0 && <Strip lines={lines} pick={pick} />}
    </section>
  );
}

function NumberButton({ verdict, count, pick, onClick }: { verdict: Exclude<Pick, null>; count: number; pick: Pick; onClick: () => void }) {
  return (
    <button type="button" className="hs-number" data-verdict={verdict} aria-pressed={pick === verdict} onClick={onClick}>
      {formatNumber(count)}개
    </button>
  );
}

type DonutSegment = { key: string; value: number; tone: string; dim?: boolean };

/** A ring of segments. With onToggle the whole ring is a button that switches views. */
function Donut({ segments, total, center, label, onToggle }: { segments: DonutSegment[]; total: number; center: readonly [number, string]; label: string; onToggle?: () => void }) {
  let offset = 0;
  const gap = segments.length > 1 ? 0.3 : 0;
  const ring = (
    <>
      <svg viewBox="0 0 200 200" role="img" aria-label={label}>
        <g transform="rotate(-90 100 100)">
          {segments.map((segment) => {
            const share = total ? (segment.value / total) * 100 : 0;
            const arc = Math.max(0, share - gap);
            const circle = <circle key={segment.key} className="hs-donut-arc" data-tone={segment.tone} data-dim={segment.dim ? true : undefined} cx="100" cy="100" r="84" pathLength={100} strokeDasharray={`${arc} ${100 - arc}`} strokeDashoffset={-offset} />;
            offset += share;
            return circle;
          })}
        </g>
      </svg>
      <span className="hs-donut-center" aria-hidden="true">
        <strong>{center[0].toFixed(1)}%</strong>
        <span>{center[1]}</span>
      </span>
    </>
  );
  return onToggle ? (
    <button type="button" className="hs-donut hs-donut--button" onClick={onToggle} aria-label={label}>{ring}</button>
  ) : (
    <div className="hs-donut">{ring}</div>
  );
}

const TYPE_TONES = ["t1", "t2", "t3", "t4", "t5"] as const;

/** Category counts among flagged comments: the top five, then the rest as one "기타" slice. */
function typeSegments(distribution: Record<string, number>) {
  const ranked = Object.entries(distribution).filter(([name, count]) => name !== "unclassified" && count > 0).sort((a, b) => b[1] - a[1]);
  const top: { key: string; label: string; count: number; tone: string; categories: string[] }[] = ranked.slice(0, TYPE_TONES.length).map(([name, count], index) => ({ key: name, label: categoryLabel(name), count, tone: TYPE_TONES[index], categories: [name] }));
  const rest = ranked.slice(TYPE_TONES.length);
  if (rest.length > 0) {
    top.push({ key: "rest", label: `기타 ${rest.length}개 유형`, count: rest.reduce((sum, [, count]) => sum + count, 0), tone: "rest", categories: rest.map(([name]) => name) });
  }
  return top;
}

function Strip({ lines, pick }: { lines: CommentLines; pick: Pick }) {
  const n = lines.lines.length;
  const width = 1120;
  const step = width / n;
  const maxChars = 200;
  const dates = lines.lines.map((line) => line[0]).filter((value): value is string => Boolean(value));
  const first = dates[0] ? new Date(dates[0]) : null;
  const last = dates.length ? new Date(dates[dates.length - 1]) : null;
  const short = (date: Date | null, withYear: boolean) => (date ? new Intl.DateTimeFormat("ko-KR", withYear ? { year: "numeric", month: "numeric", day: "numeric" } : { month: "numeric", day: "numeric" }).format(date) : "");
  return (
    <figure className="hs-strip">
      <svg viewBox={`0 0 ${width} 130`} preserveAspectRatio="none" role="img" aria-label={`댓글 ${formatNumber(n)}개를 달린 순서대로 세운 막대`}>
        {lines.lines.map(([, length, verdict], index) => {
          const height = Math.max(2, (Math.min(length, maxChars) / maxChars) * 130);
          const x = (index + 0.5) * step;
          return <path key={index} className={`hs-strip-bar is-${verdict}`} data-dim={pick && pick !== verdict ? true : undefined} d={`M${x} 130V${130 - height}`} strokeWidth={Math.max(0.5, step * 0.7)} />;
        })}
      </svg>
      <figcaption>
        <span>{short(first, true)}</span>
        <span>달린 순서대로 세운 댓글 {formatNumber(n)}개. 높이는 글자 수</span>
        <span>{short(last, (first?.getFullYear() ?? 0) !== (last?.getFullYear() ?? 0))}</span>
      </figcaption>
    </figure>
  );
}

/* ---------- Comments and their grounds ---------- */

function CommentsSection({ reportId, report, pick, filter, reveal, onClear }: { reportId: string; report: Report; pick: Pick; filter: ActiveFilter; reveal: boolean; onClear: () => void }) {
  const [items, setItems] = useState<ReportComment[]>([]);
  const [page, setPage] = useState<ReportCommentPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [range, setRange] = useState<[number, number]>([1, 4]);
  const [atEnd, setAtEnd] = useState(false);
  const listRef = useRef<HTMLDivElement>(null);
  const filters: CommentFilters = filter?.kind === "category" ? { category: filter.value }
    : filter?.kind === "author" ? { authorChannelId: filter.value }
    : pick === "group" ? { scope: "group" } : pick === "insult" ? { scope: "individual" } : {};
  const key = `${pick}|${filter?.kind}|${filter?.value}|${reveal}`;

  useEffect(() => {
    let active = true;
    setItems([]);
    setPage(null);
    setError(null);
    setRange([1, 4]);
    setAtEnd(false);
    if (listRef.current) listRef.current.scrollTop = 0;
    if (pick === "none" && !filter) { setLoading(false); return () => { active = false; }; }
    setLoading(true);
    void getHateComments(reportId, 0, filters, PAGE, reveal)
      .then((next) => { if (active) { setItems(next.items); setPage(next); } })
      .catch((cause) => { if (active) setError(errorMessage(cause)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reportId, key]);

  const loadMore = useCallback(async () => {
    if (loading || page?.next_cursor == null || !page.has_more) return;
    setLoading(true);
    try {
      const next = await getHateComments(reportId, page.next_cursor, filters, PAGE, reveal);
      setItems((current) => [...current, ...next.items]);
      setPage(next);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loading, page, reportId, key]);

  const measure = useCallback(() => {
    const list = listRef.current;
    if (!list) return;
    const box = list.getBoundingClientRect();
    const seen = [...list.querySelectorAll("article")]
      .map((article, index) => [index + 1, article.getBoundingClientRect()] as const)
      .filter(([, rect]) => rect.bottom > box.top + 40 && rect.top < box.bottom - 40);
    if (seen.length) setRange([seen[0][0], seen[seen.length - 1][0]]);
    const end = list.scrollTop + list.clientHeight >= list.scrollHeight - 4;
    setAtEnd(end && !page?.has_more);
    if (list.scrollTop + list.clientHeight >= list.scrollHeight - list.clientHeight) void loadMore();
  }, [loadMore, page]);

  useEffect(() => { measure(); }, [items, measure]);

  function next() {
    const list = listRef.current;
    if (!list) return;
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    list.scrollTo({ top: atEnd ? 0 : list.scrollTop + list.clientHeight, behavior: still ? "auto" : "smooth" });
  }

  const total = page?.total ?? (pick === "group" ? report.comment_analysis_summary.group_hate_count : pick === "insult" ? report.comment_analysis_summary.insult_count : report.comment_analysis_summary.hate_speech_count) ?? 0;
  const label = filter?.kind === "author" ? `${filter.label}의 댓글만 보는 중`
    : filter?.kind === "category" ? `${categoryLabel(filter.value)}만 보는 중`
    : pick ? `${VERDICT_LABELS[pick]}만 보는 중`
    : `${formatNumber(total)}개, 좋아요 많은 순`;

  return (
    <section className="hs-report-section" id="comments" aria-labelledby="comments-title">
      <div className="hs-report-rule">
        <h2 id="comments-title">댓글과 근거</h2>
        <div className="hs-report-filter">
          <span>{label}</span>
          {(pick || filter) && <button type="button" className="hs-textlink" onClick={onClear}>모두 보기</button>}
        </div>
      </div>
      {error && <Banner status="error" title="댓글을 불러오지 못했습니다" description={error} />}
      {pick === "none" && !filter ? (
        <p className="hs-report-empty">혐오 아님으로 판정한 댓글은 이 목록에 싣지 않습니다.</p>
      ) : (
        <>
          <div ref={listRef} className="hs-entries" tabIndex={0} role="region" aria-label="댓글 목록" aria-busy={loading} onScroll={measure}>
            {items.map((comment) => <HateCommentCard comment={comment} key={comment.comment_snapshot_id} />)}
            {loading && items.length === 0 && <EntrySkeleton label="댓글을 불러오는 중입니다" />}
            {!loading && !error && items.length === 0 && <p className="hs-report-empty">{filter ? "조건에 맞는 댓글이 없습니다." : "혐오표현으로 판정된 댓글이 없습니다."}</p>}
          </div>
          {items.length > 0 && (
            <div className="hs-entries-foot">
              <span>{formatNumber(range[0])}~{formatNumber(range[1])}번째 / {formatNumber(total)}개</span>
              <button type="button" className="hs-textlink" onClick={next}>{atEnd ? "처음으로" : range[1] - range[0] === 3 ? "다음 4개" : "더 보기"}</button>
            </div>
          )}
        </>
      )}
    </section>
  );
}

/* ---------- Types and cited sources ---------- */

function TypesAndSources({ report, lines, onCategory }: { report: Report; lines: CommentLines | null; onCategory: (category: string) => void }) {
  const categories = Object.entries(report.comment_analysis_summary.category_distribution).filter(([name]) => name !== "unclassified").sort((a, b) => b[1] - a[1]);
  if (categories.length === 0 && !lines?.citations.length) return null;
  return (
    <section className="hs-report-section hs-report-columns">
      <div>
        <h2>많이 나온 유형</h2>
        <ul className="hs-leaders">
          {categories.map(([name, count]) => (
            <li key={name}>
              <button type="button" onClick={() => onCategory(name)} aria-label={`${categoryLabel(name)} 댓글 ${formatNumber(count)}개 보기`}>
                <span>{categoryLabel(name)}</span><i aria-hidden /><strong>{formatNumber(count)}</strong>
              </button>
            </li>
          ))}
        </ul>
        <p className="hs-home-note">한 댓글에 유형이 여럿 붙기도 해 합계가 {formatNumber(report.comment_analysis_summary.hate_speech_count)}보다 큽니다. 유형을 누르면 그 댓글만 봅니다.</p>
      </div>
      {lines && lines.citations.length > 0 && (
        <div>
          <h2>많이 인용한 기준</h2>
          <ul className="hs-leaders">
            {lines.citations.map((item) => (
              <li key={item.title}><span>{item.title}</span><i aria-hidden /><strong>{formatNumber(item.count)}</strong></li>
            ))}
          </ul>
          <p className="hs-home-note">판정 근거로 인용한 댓글 수입니다. 상위 {lines.citations.length}개만 실었습니다.</p>
        </div>
      )}
    </section>
  );
}

/* ---------- Transcript ---------- */

function ScriptSection({ reportId, report }: { reportId: string; report: Report }) {
  const [items, setItems] = useState<ReportScriptSegment[]>([]);
  const [page, setPage] = useState<ReportScriptSegmentPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setItems([]);
    setLoading(true);
    setError(null);
    void getScriptSegments(reportId)
      .then((next) => { if (active) { setItems(next.items); setPage(next); } })
      .catch((cause) => { if (active) setError(errorMessage(cause)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [reportId]);

  async function loadMore() {
    if (page?.next_cursor == null) return;
    setLoading(true);
    try {
      const next = await getScriptSegments(reportId, page.next_cursor);
      setItems((current) => [...current, ...next.items]);
      setPage(next);
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setLoading(false);
    }
  }

  if (!loading && !error && items.length === 0) return null;
  const flagged = items.filter((item) => item.analysis.is_hate_speech);
  const total = Math.max(1, ...items.map((item) => item.end_seconds));
  const summary = report.script_analysis_summary;

  return (
    <section className="hs-report-section" aria-labelledby="script-title">
      <h2 id="script-title">{flagged.length > 0 ? `영상 속 ${flagged.length === 2 ? "두" : formatNumber(flagged.length)} 장면` : "영상 속 발언"}</h2>
      {error && <Banner status="error" title="자막 판정을 불러오지 못했습니다" description={error} />}
      {loading && items.length === 0 ? <EntrySkeleton label="자막 판정을 불러오는 중입니다" rows={2} /> : (
        <>
          <svg className="hs-script-strip" viewBox="0 0 1000 24" preserveAspectRatio="none" role="img" aria-label={`자막 ${formatNumber(items.length)}구간 중 ${formatNumber(flagged.length)}구간이 혐오표현`}>
            {items.map((item) => {
              const x = (item.start_seconds / total) * 1000;
              const w = Math.max(1.5, ((item.end_seconds - item.start_seconds) / total) * 1000 - 1.5);
              return <rect key={item.segment_id} className={item.analysis.is_hate_speech ? "is-flagged" : undefined} x={x} y={0} width={w} height={24} />;
            })}
          </svg>
          {flagged.length > 0 ? (
            <ol className="hs-scenes">
              {flagged.map((item) => (
                <li key={item.segment_id}>
                  <strong>{formatPlaybackTime(item.start_seconds)}</strong>
                  <span>{readableReasoning(item.analysis.reasoning) || item.text}</span>
                </li>
              ))}
            </ol>
          ) : <p className="hs-report-empty">자막에서 혐오표현으로 판정한 구간이 없습니다.</p>}
          <p className="hs-home-note">막대 하나가 자막 한 구간이며, 모두 {formatNumber(summary.succeeded || items.length)}구간입니다.</p>
          <details className="hs-more">
            <summary>자막 전체 보기</summary>
            <ol className="hs-script-list">
              {items.map((segment) => <ScriptRow segment={segment} key={segment.segment_id} />)}
            </ol>
            {page?.has_more && <button type="button" className="hs-textlink" onClick={() => void loadMore()} disabled={loading}>자막 더 보기</button>}
          </details>
        </>
      )}
    </section>
  );
}

function ScriptRow({ segment }: { segment: ReportScriptSegment }) {
  const flagged = segment.analysis.is_hate_speech === true;
  return (
    <li className="hs-script-row" data-flagged={flagged || undefined}>
      <span className="hs-home-note">{formatPlaybackTime(segment.start_seconds)}–{formatPlaybackTime(segment.end_seconds)}</span>
      <div>
        <p>{segment.text}</p>
        {flagged && <p className="hs-home-note">{(segment.analysis.categories ?? []).map(categoryLabel).join(", ") || "혐오표현"}{segment.analysis.reasoning ? ` — ${readableReasoning(segment.analysis.reasoning)}` : ""}</p>}
        {segment.analysis.status === "failed" && <p className="hs-home-note">판정 실패</p>}
      </div>
    </li>
  );
}

/* ---------- Replies ---------- */

function NetworkSection({ reportId, reveal, onShowAuthor }: { reportId: string; reveal: boolean; onShowAuthor: (authorKey: string, label: string) => void }) {
  const [network, setNetwork] = useState<CommentNetwork | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setNetwork(null);
    setError(null);
    void getReportNetwork(reportId, reveal).then((value) => { if (active) setNetwork(value); }).catch((cause) => { if (active) setError(errorMessage(cause)); });
    return () => { active = false; };
  }, [reportId, reveal]);

  return (
    <section className="hs-report-section" aria-labelledby="network-title">
      <h2 id="network-title">답글이 몰린 곳</h2>
      {error ? <Banner status="error" title="답글 관계를 표시할 수 없습니다" description={error} />
        : !network ? <SkeletonBlock label="답글 관계를 불러오는 중입니다" className="hs-skeleton-graph"><Skeleton radius={0} height={360} /></SkeletonBlock>
        : (
          <Suspense fallback={<SkeletonBlock label="그래프를 준비하는 중입니다" className="hs-skeleton-graph"><Skeleton radius={0} height={360} /></SkeletonBlock>}>
            <CommentNetworkGraph network={network} onShowAuthor={onShowAuthor} />
          </Suspense>
        )}
    </section>
  );
}
