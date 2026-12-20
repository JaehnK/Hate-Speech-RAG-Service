export type JobStatus = "pending" | "running" | "succeeded" | "partial_success" | "failed";

export interface JobStep {
  step_key: string;
  status: string;
  attempt_count: number;
  started_at: string | null;
  finished_at: string | null;
  metrics: Record<string, unknown>;
  item_progress: {
    total: number;
    completed: number;
    succeeded: number;
    failed: number;
    percent: number;
  } | null;
  error: { code: string | null; message: string | null } | null;
}

export interface Job {
  job_id: string;
  youtube_video_id: string;
  status: JobStatus;
  progress: { percent: number; current_step: string | null };
  steps: JobStep[];
  summary: Record<string, number>;
  links: { report_api: string | null; report_page: string | null };
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface AnalysisTier {
  key: string;
  label: string;
  summary: string;
  model: string;
  model_label: string;
  jev_prefilter: boolean;
  benchmark_accuracy: number | null;
  benchmark_f1: number | null;
  usd_per_1000_comments: number | null;
}

export interface AnalysisTierList {
  default: string;
  items: AnalysisTier[];
}

export interface CreatedJob {
  funding?: Funding | null;
  job_id: string;
  youtube_video_id: string;
  status: JobStatus;
  status_url: string;
  created_at: string;
}

export interface AnalysisSummary {
  total: number;
  succeeded: number;
  failed: number;
  missing: number;
  hate_speech_count: number;
  /** Present on reports built since prompt v0.7: group-targeted hate vs. insults at individuals. */
  group_hate_count?: number;
  insult_count?: number;
  category_distribution: Record<string, number>;
}

export interface Report {
  report_id: string;
  analysis_run_id: string;
  status: string;
  title: string;
  created_at: string;
  youtube_video_id: string;
  video: {
    title: string | null;
    channel_title: string | null;
    published_at: string | null;
    view_count: number | null;
    comment_count: number | null;
    thumbnail_url: string | null;
  };
  collection_summary: {
    comments_collected: number;
    replies_collected: number;
    transcript_available: boolean;
  };
  comment_analysis_summary: AnalysisSummary;
  script_analysis_summary: AnalysisSummary;
  network_summary: Record<string, unknown>;
  representative_comments: Array<{
    youtube_comment_id: string;
    text: string;
    like_count: number;
    categories: string[];
    reasoning: string | null;
  }>;
  failure_summary: Array<{
    step_key: string;
    status: string;
    error_code: string | null;
    message: string | null;
  }>;
  links: Record<string, string>;
  /** Public samples show authors under stable pseudonyms (app/reporting/pseudonym.py). */
  is_public_sample?: boolean;
  /** Link sharing: anyone with the URL can read it, authors pseudonymized for everyone but the owner. */
  is_shared?: boolean;
  /** The reader owns the report (may download it and change sharing). */
  can_manage?: boolean;
  /** True when this response carries real authors (owner asked for them). */
  authors_revealed?: boolean;
}

/** The report's overview, written once by Claude in the "social media PhD" persona. */
export type ReportOverview =
  | { status: "ready"; headline: string; findings: { title: string; body: string }[]; caveat: string; model?: string; created_at?: string }
  | { status: "unavailable" };

export interface CommentNetworkNode {
  node_key: string;
  node_type: string;
  label: string | null;
  comment_count: number;
  hate_speech_count: number;
  hate_speech_ratio: number;
  metrics: Record<string, unknown>;
}

export interface CommentNetworkEdge {
  source_node_key: string;
  target_node_key: string;
  edge_type: string;
  weight: number;
  is_hate_speech: boolean | null;
}

export interface CommentNetwork {
  network_id: string;
  status: string;
  graph_type: string;
  directed: boolean;
  summary: Record<string, unknown>;
  nodes: CommentNetworkNode[];
  edges: CommentNetworkEdge[];
}

export interface ReportComment {
  comment_snapshot_id: string;
  youtube_comment_id: string;
  is_reply: boolean;
  parent_youtube_comment_id: string | null;
  author_display_name: string | null;
  author_channel_id: string | null;
  text_original: string | null;
  like_count: number | null;
  published_at: string | null;
  analysis: {
    status: string;
    is_hate_speech: boolean | null;
    categories: string[];
    target_scope?: "group" | "individual" | "none";
    target_group: string | null;
    hate_type: string | null;
    reasoning: string | null;
    rag_context_status: string | null;
    similar_cases_used: Array<{
      doc_id?: string;
      source_dataset?: string;
      mapped_categories?: string[];
      score?: number;
    }>;
    definition_docs_used: Array<{
      doc_id?: string;
      source_id?: string;
      retrieval_tags?: string[];
      title?: string;
      short_title?: string;
      section?: string;
      source_url?: string;
      source_type?: string;
      source_label?: string;
    }>;
  };
}

export interface ReportCommentPage {
  items: ReportComment[];
  total: number;
  next_cursor: number | null;
  has_more: boolean;
}

export interface ReportScriptSegment {
  segment_id: string;
  segment_index: number;
  start_seconds: number;
  end_seconds: number;
  text: string;
  analysis: {
    status: string;
    is_hate_speech: boolean | null;
    categories: string[] | null;
    target_group: string | null;
    hate_type: string | null;
    reasoning: string | null;
  };
}

export interface ReportScriptSegmentPage {
  items: ReportScriptSegment[];
  total: number;
  next_cursor: number | null;
  has_more: boolean;
}

export interface ExportStatus {
  export_id: string;
  report_id: string;
  format: "html" | "xlsx";
  status: string;
  download_url: string | null;
}

export interface AuthSession {
  user_id: string;
  email: string;
  display_name: string | null;
  avatar_url: string | null;
  api_keys_registered: { anthropic: boolean };
  trial?: TrialStatus;
}

/** Free analyses on the server's key; see app/trial.py. */
export interface TrialStatus {
  enabled: boolean;
  per_user: number;
  used: number;
  remaining: number;
  max_comments: number;
  budget_open: boolean;
  active_job_id: string | null;
}

export type Funding = "trial" | "own_key" | "server";

export interface AnalysisPreview {
  video: { id: string; title: string | null; channel_title: string | null; thumbnail_url: string | null; comment_count: number | null };
  funding: Funding;
  planned_comments: number | null;
  estimated_minutes: number | null;
  queue_ahead: number;
  trial: TrialStatus | null;
  blocked: { code: string; message: string } | null;
}

export interface ApiKeySummary {
  provider: "anthropic" | "upstage"; // "upstage" only for keys saved before 2026-11-09
  key_fingerprint: string;
  is_valid: boolean;
  last_validated_at: string | null;
}

export interface PublicReportSummary {
  report_id: string;
  youtube_video_id: string | null;
  status: string;
  created_at: string;
  title: string;
  channel_title: string | null;
  thumbnail_url: string | null;
  comments_collected: number;
  transcript_available: boolean;
  hate_speech_ratio: number;
  top_categories: string[];
}

export interface Page<T> {
  items: T[];
  total: number;
  next_cursor: number | null;
  has_more: boolean;
}

export interface Methodology {
  prompt_version: string;
  prompt: string;
  pinned_cards: { doc_id: string; text: string }[];
  retrieval: {
    taxonomy_k: number;
    example_k: number;
    authoritative_slots: { source_type: string; label: string; count: number; guided_by_examples: boolean }[];
  };
  taxonomy?: {
    version: string;
    categories: { code: string; name: string; definition: string; include: string[]; exclude: string[] }[];
  };
  corpus?: {
    taxonomy_items: number;
    normative_chunks: number | null;
    normative_sources: number | null;
    examples: number;
    example_source: string;
  };
  models: {
    classifier: string[];
    embedding: string;
    prefilter: { model: string; threshold: number } | null;
  };
  tiers: AnalysisTier[];
}
