import type { AnalysisPreview, AnalysisTierList, ApiKeySummary, Methodology, AuthSession, CommentNetwork, CreatedJob, ExportStatus, Job, Page, PublicReportSummary, Report, ReportCommentPage, ReportOverview, ReportScriptSegmentPage } from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init?.method && init.method !== "GET" ? { "X-Requested-With": "hatespeechraw" } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const message = payload?.error?.message ?? payload?.detail ?? `요청에 실패했습니다. (${response.status})`;
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export async function getAuthSession(): Promise<AuthSession | null> {
  try {
    return await request<AuthSession>("/api/auth/session");
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 401) return null;
    throw cause;
  }
}

/** Counts this page load once a day on the server, without a cookie. Never throws. */
export function recordVisit(path: string, source: string | null): void {
  request<void>("/api/visits", { method: "POST", body: JSON.stringify({ path, source }) }).catch(() => undefined);
}

export function logout(): Promise<void> {
  return request<void>("/api/auth/logout", { method: "POST" });
}

export function getApiKeys(): Promise<{ items: ApiKeySummary[] }> {
  return request("/api/me/api-keys");
}

export function putApiKey(provider: "anthropic", apiKey: string): Promise<ApiKeySummary> {
  return request(`/api/me/api-keys/${provider}`, { method: "PUT", body: JSON.stringify({ api_key: apiKey }) });
}

export function deleteApiKey(provider: "anthropic" | "upstage"): Promise<void> {
  return request<void>(`/api/me/api-keys/${provider}`, { method: "DELETE" });
}

export function getPublicReports(): Promise<Page<PublicReportSummary>> {
  return request("/api/reports/public?limit=12");
}

export function getMyJobs(): Promise<Page<Job>> {
  return request("/api/me/jobs?limit=200");
}

export function getAnalysisTiers(): Promise<AnalysisTierList> {
  return request("/api/analysis-jobs/tiers");
}

export function getMethodology(): Promise<Methodology> {
  return request("/api/methodology");
}

export function previewJob(inputValue: string): Promise<AnalysisPreview> {
  return request(`/api/analysis-jobs/preview?input_value=${encodeURIComponent(inputValue)}`);
}

export function sendFeedback(message: string, reportId?: string): Promise<{ id: string }> {
  const body = { message, page: window.location.pathname, ...(reportId ? { report_id: reportId } : {}) };
  return request("/api/me/feedback", { method: "POST", body: JSON.stringify(body) });
}

export function createJob(inputValue: string, analysisTier?: string, overview = true): Promise<CreatedJob> {
  const body = { input_value: inputValue, overview, ...(analysisTier ? { analysis_tier: analysisTier } : {}) };
  return request("/api/analysis-jobs", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function getJob(jobId: string): Promise<Job> {
  return request(`/api/analysis-jobs/${encodeURIComponent(jobId)}`);
}

/** `reveal` asks for real authors; the server honours it for the report owner only. */
const revealQuery = (reveal: boolean) => (reveal ? "?reveal=true" : "");

export function getReport(reportId: string, reveal = false): Promise<Report> {
  return request(`/api/reports/${encodeURIComponent(reportId)}${revealQuery(reveal)}`);
}

export function getReportNetwork(reportId: string, reveal = false): Promise<CommentNetwork> {
  return request(`/api/reports/${encodeURIComponent(reportId)}/network${revealQuery(reveal)}`);
}

export interface CommentFilters {
  category?: string;
  authorChannelId?: string;
  scope?: "group" | "individual";
}

export interface CommentLines {
  /** [date (ISO) or null, characters, verdict], in posting order. */
  lines: [string | null, number, "group" | "insult" | "none" | "failed"][];
  citations: { title: string; count: number }[];
}

/** The first request for a report may take half a minute: Claude writes the overview then. */
export function getReportOverview(reportId: string): Promise<ReportOverview> {
  return request(`/api/reports/${encodeURIComponent(reportId)}/overview`);
}

export function getCommentLines(reportId: string): Promise<CommentLines> {
  return request(`/api/reports/${encodeURIComponent(reportId)}/comment-lines`);
}

export function getHateComments(reportId: string, cursor = 0, filters: CommentFilters = {}, limit = 200, reveal = false): Promise<ReportCommentPage> {
  const query = new URLSearchParams({
    status: "succeeded",
    sort: "like_count",
    limit: String(limit),
    cursor: String(cursor),
  });
  // An author's view lists all of their comments: the author table also shows authors with no
  // hate comments, and a hate-only list would come back empty for them.
  if (!filters.authorChannelId) query.set("is_hate_speech", "true");
  if (filters.category) query.set("category", filters.category);
  if (filters.authorChannelId) query.set("author_channel_id", filters.authorChannelId);
  if (filters.scope) query.set("scope", filters.scope);
  if (reveal) query.set("reveal", "true");
  return request(`/api/reports/${encodeURIComponent(reportId)}/comments?${query}`);
}

export function getScriptSegments(reportId: string, cursor = 0): Promise<ReportScriptSegmentPage> {
  const query = new URLSearchParams({ limit: "200", cursor: String(cursor) });
  return request(`/api/reports/${encodeURIComponent(reportId)}/script-segments?${query}`);
}

export function deleteReport(reportId: string): Promise<{ report_id: string; deleted: boolean }> {
  return request(`/api/reports/${encodeURIComponent(reportId)}`, { method: "DELETE" });
}

export function setReportSharing(reportId: string, isShared: boolean): Promise<{ report_id: string; is_shared: boolean }> {
  return request(`/api/reports/${encodeURIComponent(reportId)}/sharing`, {
    method: "PUT",
    body: JSON.stringify({ is_shared: isShared }),
  });
}

export function createExport(reportId: string, format: "html" | "xlsx", reveal = false): Promise<ExportStatus> {
  return request(`/api/reports/${encodeURIComponent(reportId)}/exports`, {
    method: "POST",
    body: JSON.stringify({ format, reveal }),
  });
}

export function getExport(exportId: string): Promise<ExportStatus> {
  return request(`/api/exports/${encodeURIComponent(exportId)}`);
}
