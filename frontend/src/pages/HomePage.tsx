import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link, useNavigate } from "react-router-dom";

import { createJob, getAnalysisTiers, getMethodology, getPublicReports, previewJob } from "../api";
import { errorMessage } from "../labels";
import { useSession } from "../session";
import type { AnalysisPreview, AnalysisTier, AuthSession, Methodology, PublicReportSummary } from "../types";
import { formatNumber } from "../utils";

/*
 * Search main, after design-handoff/hatescope-redesign/design/alt/Search4-24lines.dc.html.
 * The lines and the quoted comment come from the public sample report (세대갈등, report eae3ff5b);
 * the figures under the quote come from /api/methodology so they follow the running RAG.
 */

export function HomePage() {
  const [methodology, setMethodology] = useState<Methodology | null>(null);
  const [sample, setSample] = useState<PublicReportSummary | null>(null);
  // The check before starting spans the page under the lead, not the form column.
  const [previewSlot, setPreviewSlot] = useState<HTMLElement | null>(null);

  useEffect(() => {
    let active = true;
    getMethodology().then((value) => { if (active) setMethodology(value); }).catch(() => undefined);
    getPublicReports().then((page) => { if (active) setSample(page.items[0] ?? null); }).catch(() => undefined);
    return () => { active = false; };
  }, []);

  return (
    <div className="hs-home">
      <section className="hs-home-lead" aria-labelledby="home-title">
        <div className="hs-home-intro">
          <h1 id="home-title" className="hs-home-title">유튜브 댓글,<br />한 줄씩 읽고<br />근거를 답니다</h1>
          <AnalysisForm previewSlot={previewSlot} />
        </div>
        <CommentLines />
        <div ref={setPreviewSlot} className="hs-home-preview" />
      </section>
      <SampleLine methodology={methodology} />
      <section className="hs-home-close">
        <Link className="hs-home-more" to={sample ? `/reports/${sample.report_id}` : "/samples"}>
          {sample ? <>나머지 {formatNumber(Math.max(0, sample.comments_collected - 1))}줄은<br />샘플 보고서에 있습니다</> : <>판정 결과는<br />샘플 보고서에 있습니다</>}
        </Link>
        <p className="hs-home-note">
          사람이 아니라 표현을 판정합니다. {accuracyText(methodology)}실제 댓글에서는 다를 수 있습니다. AI 판정은 법적 판단이 아닙니다.
        </p>
      </section>
    </div>
  );
}

function accuracyText(methodology: Methodology | null): string {
  const accuracy = methodology?.tiers.find((tier) => tier.benchmark_accuracy !== null)?.benchmark_accuracy;
  return accuracy == null ? "" : `공개 데이터 970건으로 잰 정확도는 ${(Math.round(accuracy * 1000) / 10).toFixed(1)}%이고, `;
}

/** True when this account analyses on the free trial rather than its own key. */
function onTrial(session: AuthSession | null | undefined) {
  return Boolean(session && !session.api_keys_registered.anthropic && session.trial?.enabled);
}

function AnalysisForm({ previewSlot }: { previewSlot: HTMLElement | null }) {
  const navigate = useNavigate();
  const { session, signIn, refresh } = useSession();
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState<"preview" | "start" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<AnalysisPreview | null>(null);
  const [tiers, setTiers] = useState<AnalysisTier[]>([]);
  const [tier, setTier] = useState<string | undefined>(undefined);
  const [overview, setOverview] = useState(true);
  const [resumeAfterLogin, setResumeAfterLogin] = useState(false);
  const trial = onTrial(session);
  const needsKey = Boolean(session && !session.api_keys_registered.anthropic && !session.trial?.enabled);

  useEffect(() => {
    void getAnalysisTiers()
      .then((list) => { setTiers(list.items); setTier(list.default); })
      .catch(() => setTiers([]));
  }, []);

  async function check() {
    setBusy("preview");
    setError(null);
    try {
      setPreview(await previewJob(input.trim()));
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(null);
    }
  }

  async function start() {
    setBusy("start");
    setError(null);
    try {
      const job = await createJob(input.trim(), tier, overview);
      void refresh();
      navigate(`/jobs/${job.job_id}`);
    } catch (cause) {
      setError(errorMessage(cause));
      setBusy(null);
    }
  }

  // Signing in happens in a popup; once the session arrives, carry on with the URL already typed.
  useEffect(() => {
    if (!resumeAfterLogin || !session) return;
    setResumeAfterLogin(false);
    void check();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session, resumeAfterLogin]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!input.trim()) {
      setError("유튜브 영상 주소나 영상 ID를 입력해주세요.");
      return;
    }
    if (session === null) {
      setResumeAfterLogin(true);
      signIn();
      return;
    }
    if (needsKey) return;
    void check();
  }

  return (
    <form className="hs-analyze" onSubmit={submit} noValidate>
      {needsKey && (
        <Banner
          status="warning"
          title="분석하려면 Anthropic API 키가 필요합니다"
          description="댓글 판정에 쓰는 Claude 사용 요금은 등록한 키로 청구됩니다. 검색용 처리 비용은 서비스가 부담합니다."
          endContent={<Button size="sm" label="키 등록하기" href="/settings" />}
        />
      )}
      <label htmlFor="video-url" className="hs-analyze-label">영상 주소</label>
      <div className="hs-analyze-field" data-invalid={error ? true : undefined}>
        <input
          id="video-url"
          type="url"
          inputMode="url"
          autoComplete="off"
          placeholder="https://youtu.be/…"
          value={input}
          onChange={(event) => { setInput(event.target.value); setPreview(null); if (error) setError(null); }}
          disabled={busy !== null}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? "video-url-error" : undefined}
        />
        <button type="submit" className="hs-analyze-go" disabled={busy !== null || needsKey || session === undefined}>
          {busy === "preview" ? "확인 중…" : "분석하기"}
        </button>
      </div>
      {error && <p id="video-url-error" className="hs-analyze-error" role="alert">{error}</p>}
      {preview && (() => {
        const card = <PreviewCard preview={preview} tier={tiers.find((item) => item.key === tier)} starting={busy === "start"} onStart={() => void start()} onCancel={() => setPreview(null)} />;
        return previewSlot ? createPortal(card, previewSlot) : card;
      })()}
      {!preview && session === null && (
        <p className="hs-home-note"><strong className="hs-analyze-price">Google 로그인만 하면 무료로 2번 분석할 수 있습니다.</strong> 키 등록은 필요 없습니다.</p>
      )}
      {!preview && trial && session?.trial && <TrialNote trial={session.trial} />}
      {!preview && session && !trial && !needsKey && tiers.length > 0 && (
        <TierPicker tiers={tiers} value={tier} onChange={setTier} overview={overview} onOverviewChange={setOverview} disabled={busy !== null} />
      )}
    </form>
  );
}

function TrialNote({ trial }: { trial: NonNullable<AuthSession["trial"]> }) {
  if (trial.remaining > 0 && trial.budget_open) {
    return (
      <p className="hs-home-note">
        <strong className="hs-analyze-price">무료 분석 {trial.remaining}회 남음.</strong> 인기 댓글 {formatNumber(trial.max_comments)}개까지 읽고 AI 총평도 씁니다.
      </p>
    );
  }
  return (
    <p className="hs-home-note">
      {trial.remaining > 0 ? "이번 달 무료 분석이 마감됐습니다." : "무료 분석을 모두 썼습니다."} <Link to="/settings">Anthropic API 키를 등록</Link>하면 계속 분석할 수 있습니다.
    </p>
  );
}

/** The check before starting: which video, how many comments, how long, and who pays. */
function PreviewCard({ preview, tier, starting, onStart, onCancel }: { preview: AnalysisPreview; tier?: AnalysisTier; starting: boolean; onStart: () => void; onCancel: () => void }) {
  const { video, planned_comments: planned } = preview;
  const ref = useRef<HTMLElement>(null);
  useEffect(() => { ref.current?.scrollIntoView?.({ block: "nearest", behavior: "smooth" }); }, [preview]);
  const capped = preview.funding === "trial" && video.comment_count != null && planned != null && video.comment_count > planned;
  const price = preview.funding === "own_key" && tier?.usd_per_1000_comments != null && planned ? `약 $${((planned / 1000) * tier.usd_per_1000_comments).toFixed(2)}` : null;
  return (
    <section ref={ref} className="hs-preview" aria-label="분석 전 확인">
      {video.thumbnail_url && <img src={video.thumbnail_url} alt="" className="hs-preview-thumb" />}
      <div className="hs-preview-body">
        <p className="hs-preview-title">{video.title ?? video.id}</p>
        {video.channel_title && <p className="hs-home-note">{video.channel_title}</p>}
        <ul className="hs-preview-facts">
          <li>
            {video.comment_count == null
              ? "댓글 수를 알 수 없습니다. 모을 수 있는 만큼 분석합니다."
              : capped
                ? `댓글 ${formatNumber(video.comment_count)}개 중 인기 댓글 ${formatNumber(planned ?? 0)}개를 분석합니다.`
                : `댓글 ${formatNumber(video.comment_count)}개를 분석합니다.`}
          </li>
          {preview.estimated_minutes != null && (
            <li>약 {formatNumber(preview.estimated_minutes)}분 걸립니다{preview.queue_ahead > 0 ? ` · 앞에 ${formatNumber(preview.queue_ahead)}건 대기 중` : ""}. 창을 닫아도 분석은 계속됩니다.</li>
          )}
          {preview.funding === "trial" && preview.trial && !preview.blocked && (
            <li><strong>무료 분석 1회</strong>를 씁니다. (남은 횟수 {preview.trial.remaining}회)</li>
          )}
          {preview.funding === "own_key" && <li>등록한 Anthropic 키로 청구됩니다{price ? ` · ${price}` : ""}.</li>}
        </ul>
      </div>
      <div className="hs-preview-side">
        {preview.blocked ? (
          <div className="hs-preview-actions">
            <p className="hs-analyze-error" role="alert">{preview.blocked.message}</p>
            {preview.blocked.code !== "TRIAL_BUSY" && <Button size="sm" label="키 등록하기" href="/settings" />}
            <button type="button" className="hs-textlink" onClick={onCancel}>닫기</button>
          </div>
        ) : (
          <div className="hs-preview-actions">
            <Button label={starting ? "시작하는 중…" : "분석 시작"} variant="primary" onClick={onStart} isDisabled={starting} />
            <button type="button" className="hs-textlink" onClick={onCancel} disabled={starting}>취소</button>
          </div>
        )}
      </div>
    </section>
  );
}

/** The two tiers that differ only by the Jev prefilter, if the server offers such a pair. */
function jevPair(tiers: AnalysisTier[]): { on: AnalysisTier; off: AnalysisTier } | null {
  const on = tiers.filter((tier) => tier.jev_prefilter);
  const off = tiers.filter((tier) => !tier.jev_prefilter);
  if (tiers.length !== 2 || on.length !== 1 || off.length !== 1 || on[0].model !== off[0].model) return null;
  return { on: on[0], off: off[0] };
}

const cost = (tier: AnalysisTier | undefined) => (tier?.usd_per_1000_comments == null ? null : `$${tier.usd_per_1000_comments.toFixed(2)}`);
const COST_NOTE = "비용은 등록한 Anthropic 키로 청구되는 추정치이며, 댓글 길이에 따라 달라집니다.";

/** The options stay in view: one Jev switch for a prefilter pair (radios otherwise), the overview switch, then the cost. */
export function TierPicker({ tiers, value, onChange, overview, onOverviewChange, disabled }: {
  tiers: AnalysisTier[];
  value?: string;
  onChange: (key: string) => void;
  overview?: boolean;
  onOverviewChange?: (on: boolean) => void;
  disabled: boolean;
}) {
  const selected = tiers.find((tier) => tier.key === value) ?? tiers[0];
  const pair = jevPair(tiers);
  return (
    <fieldset className="hs-analyze-cost" disabled={disabled}>
      <legend className="hs-visually-hidden">분석 방식</legend>
      {pair ? <JevChoice pair={pair} value={value} onChange={onChange} /> : (
        tiers.map((tier) => (
          <label key={tier.key} className="hs-analyze-option">
            <input type="radio" name="analysis-tier" value={tier.key} checked={tier.key === value} onChange={() => onChange(tier.key)} />
            <span>
              <strong>{tier.label}</strong> · {tier.model_label}
              {cost(tier) && <> · 댓글 1,000개당 약 {cost(tier)}</>}
              {tier.benchmark_accuracy !== null && <> · 정확도 {Math.round(tier.benchmark_accuracy * 100)}%</>}
            </span>
          </label>
        ))
      )}
      {onOverviewChange && (
        <Switch checked={overview ?? true} onChange={onOverviewChange} label="AI 총평 쓰기" hint="보고서마다 한 번 추가 청구" />
      )}
      <p className="hs-home-note">
        {cost(selected) && <><strong className="hs-analyze-price">댓글 1,000개에 약 {cost(selected)}</strong>. </>}
        {COST_NOTE}
      </p>
    </fieldset>
  );
}

function Switch({ checked, onChange, label, hint }: { checked: boolean; onChange: (on: boolean) => void; label: string; hint?: string }) {
  return (
    <label className="hs-analyze-option hs-switch">
      <input type="checkbox" role="switch" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span className="hs-switch-track" aria-hidden="true" />
      <span>{label}{hint && <span className="hs-switch-hint"> · {hint}</span>}</span>
    </label>
  );
}

function JevChoice({ pair, value, onChange }: { pair: { on: AnalysisTier; off: AnalysisTier }; value?: string; onChange: (key: string) => void }) {
  const onCost = pair.on.usd_per_1000_comments;
  const offCost = pair.off.usd_per_1000_comments;
  const saving = onCost !== null && offCost ? Math.round((1 - onCost / offCost) * 100) : 0;
  const same = pair.on.benchmark_accuracy !== null && pair.on.benchmark_accuracy === pair.off.benchmark_accuracy;
  const hint = [saving > 0 ? `${saving}% 저렴` : null, same ? "정확도 같음" : null].filter(Boolean).join(", ");
  return (
    <Switch checked={value === pair.on.key} onChange={(on) => onChange(on ? pair.on.key : pair.off.key)} label="가벼운 모델(Jev)로 먼저 거르기" hint={hint || undefined} />
  );
}

/* ---------- 24 comment lines ---------- */

type Verdict = "group" | "insult" | "none";

// 24 of the sample report's 2,343 judged comments, in posting order, picked to keep the report's
// split (group hate 43%, insults 11%, the rest none): verdict and length (characters, drawn up to 80).
const LINES: ReadonlyArray<readonly [Verdict, number]> = [
  ["none", 460], ["group", 224.2], ["none", 224.2], ["group", 293.2], ["none", 143.8], ["group", 224.2],
  ["insult", 17.2], ["none", 161], ["group", 460], ["none", 92], ["group", 143.8], ["none", 379.5],
  ["insult", 373.8], ["group", 212.8], ["none", 460], ["group", 299], ["group", 460], ["none", 230],
  ["group", 172.5], ["none", 460], ["none", 149.5], ["insult", 322], ["group", 460], ["none", 40.2],
];
const STEP_MS = 160;
const HOLD_STEPS = 12; // how long the finished drawing stays before it starts over

/** The lines paint themselves one by one, hold, and start over; a button pauses it. */
function CommentLines() {
  const [tick, setTick] = useState(LINES.length);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    if (!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) setPlaying(true);
  }, []);

  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => setTick((n) => (n + 1) % (LINES.length + HOLD_STEPS)), STEP_MS);
    return () => window.clearInterval(timer);
  }, [playing]);

  const shown = Math.min(tick, LINES.length);
  const groups = LINES.filter(([verdict]) => verdict === "group").length;
  const insults = LINES.filter(([verdict]) => verdict === "insult").length;

  return (
    <figure className="hs-lines">
      <svg viewBox="0 0 460 360" role="img" aria-label={`댓글 ${LINES.length}개를 선으로 그린 그림. ${groups}개는 집단 혐오, ${insults}개는 모욕·욕설`}>
        {LINES.map(([verdict, length], index) => {
          const y = 7.5 + index * 15;
          const painted = verdict === "none" || index < shown;
          return <path key={index} className={`hs-line ${painted ? `is-${verdict}` : "is-pending"}`} d={`M0 ${y}h${length}`} />;
        })}
      </svg>
      <figcaption>
        <div className="hs-lines-controls">
          <button type="button" className="hs-lines-play" onClick={() => setPlaying((value) => !value)}>
            <svg viewBox="8 4 84 95" aria-hidden="true"><path className="hs-mark-ink" d="M8 4H40V80L8 99ZM60 4H92V80H60Z" /><path className="hs-mark-cell" data-on={playing ? undefined : true} d="M44 30H56V54H44Z" /></svg>
            <span>{playing ? "잠시 멈추기" : "다시 움직이기"}</span>
          </button>
          <span className="hs-key"><i className="is-group" />집단 혐오</span>
          <span className="hs-key"><i className="is-insult" />모욕·욕설</span>
        </div>
      </figcaption>
    </figure>
  );
}

/* ---------- One line and its basis ---------- */

function SampleLine({ methodology }: { methodology: Methodology | null }) {
  const corpus = methodology?.corpus;
  const n = (value: number | null | undefined, fallback: string) => (value == null ? fallback : formatNumber(value));
  const basis = [
    { term: "분류 기준", title: "연령 비하", body: `분류 기준 ${n(corpus?.taxonomy_items, "16")}개 항목 중 하나입니다. 나이로 묶은 집단을 근거 없이 한데 깎아내리는 일반화가 여기에 듭니다.` },
    { term: "인용한 기준", title: "국가인권위원회 혐오표현 대항 안내서", body: `국내외 출처 ${n(corpus?.normative_sources, "16")}개를 나눈 ${n(corpus?.normative_chunks, "58")}개 조항에서 찾아 인용했습니다.` },
    { term: "비슷한 사례", title: "K-HATERS 111118번, 142882번", body: `사람이 먼저 판정해 둔 댓글 ${n(corpus?.examples, "172,157")}건 가운데 뜻이 가까운 두 건입니다.` },
  ];
  return (
    <section className="hs-home-line" aria-labelledby="sample-line-title">
      <h2 id="sample-line-title" className="hs-home-line-title">댓글 한 줄에 근거 세 가지를 답니다</h2>
      <div className="hs-home-specimen">
        <figure className="hs-home-sample">
          <figcaption className="hs-home-note">샘플 보고서의 댓글 · 좋아요 201</figcaption>
          <blockquote className="hs-home-quote">지금 4050들은 생각하는게 뭔가 다름.. 생각하는게 나도 불행하니 너도 불행해야해 같은 느낌</blockquote>
          <p className="hs-home-verdict"><i aria-hidden="true" />집단 혐오(연령 비하)로 판정</p>
        </figure>
        <dl className="hs-home-basis" aria-label="이 댓글의 판정 근거">
          {basis.map((item) => (
            <div key={item.term}>
              <dt>{item.term}</dt>
              <dd>
                <strong>{item.title}</strong>
                <span>{item.body}</span>
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  );
}
