export interface TrustScoreDimension {
  dimension: 'E' | 'M' | 'S' | 'C' | 'D';
  score: number | null;
  state: string | null;
  coverage: number | null;
}

export interface ConfidenceInterval {
  lower: number | null;
  upper: number | null;
  margin: number | null;
}

export interface PhaseStatus {
  name: string;
  status: 'PENDING' | 'IN_PROGRESS' | 'COMPLETED' | 'FAILED';
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  error: string | null;
}

export interface LLMCallSummary {
  purpose: string;
  provider: string;
  model: string;
  calls: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  avg_latency_ms: number | null;
}

export interface FindingSummary {
  id: string;
  cwe_ids: string[];
  category: string;
  severity: 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | 'INFO';
  confidence_tier: 'LOW' | 'MEDIUM' | 'HIGH' | 'VERIFIED';
  status: 'OPEN' | 'SUPPRESSED_LLM' | 'FALSE_POSITIVE' | 'ACCEPTED_RISK' | 'RESOLVED' | 'NOT_REPRODUCED';
  file_path: string;
  line_start: number;
  line_end: number;
  title: string;
  description: string;
  snippet: string | null;
  llm_verdict: 'TRUE_POSITIVE' | 'FALSE_POSITIVE' | 'UNCERTAIN' | null;
  llm_confidence: number | null;
  llm_rationale: string | null;
  score_impact: number;
}

export interface RunListItem {
  id: string;
  repository: string;
  pr_number: number;
  branch: string;
  commit_sha: string;
  status: string;
  current_phase: string | null;
  trust_score: number | null;
  confidence_interval: ConfidenceInterval | null;
  queued_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface PaginatedRuns {
  items: RunListItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface OverviewStats {
  total_runs: number;
  completed: number;
  failed: number;
  in_progress: number;
  queued: number;
  average_trust_score: number | null;
  total_llm_cost_usd: number;
  worker_health: 'healthy' | 'degraded';
  queue_depth: number;
}

export interface RepositorySummary {
  id: string;
  full_name: string;
  is_enabled: boolean;
  gate_threshold: number;
  gate_mode: 'POINT' | 'LOWER_BOUND';
  total_runs: number;
  average_trust_score: number | null;
}

export interface RunDetail {
  id: string;
  repository: string;
  pr_number: number;
  pr_title: string;
  branch: string;
  commit_sha: string;
  base_sha: string;
  status: string;
  status_reason: string | null;
  current_phase: string | null;
  failed_phase: string | null;
  error_code: string | null;
  error_detail: string | null;
  trigger_type: string;
  attempt: number;
  max_attempts: number;
  trust_score: number | null;
  confidence_interval: ConfidenceInterval | null;
  dimension_scores: TrustScoreDimension[];
  queued_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  engine_version: string;
  rubric_version: string;
  scoring_version: string;
  sandbox_image_digest: string | null;
  phase_statuses: PhaseStatus[];
  findings: FindingSummary[];
  llm_breakdown: LLMCallSummary[];
  total_llm_calls: number;
  total_llm_cost_usd: number;
  verified_count: number;
  high_count: number;
  medium_count: number;
  low_count: number;
  gate_threshold: number | null;
  gate_value: number | null;
  conclusion: string | null;
}

export interface RerunResponse {
  success: boolean;
  run_id: string;
  new_status: string;
  message: string;
}

export interface HealthStatus {
  status: 'ready' | 'not ready';
  checks: Record<string, { status: 'ok' | 'fail'; detail?: string }>;
}

export interface ListRunsParams {
  page?: number;
  page_size?: number;
  status?: string;
  repository?: string;
  search?: string;
}

export interface GitHubInstallation {
  id: string;
  github_installation_id: number;
  target_type: string;
  repository_selection: string;
  account_login: string;
  account_avatar_url: string | null;
  suspended_at: string | null;
}

export interface InstallationRepository {
  id: string;
  github_repo_id: number;
  full_name: string;
  is_private: boolean;
  default_branch: string;
  primary_language: string | null;
  is_enabled: boolean;
  trust_threshold: number;
  gate_mode: 'POINT' | 'LOWER_BOUND';
}

export interface SyncRepositoriesRequest {
  repository_ids: string[];
}

export interface SyncRepositoriesResponse {
  synced: number;
  skipped: number;
  repositories: InstallationRepository[];
}

export const PHASE_ORDER = [
  'CLONING',
  'TRIAGING',
  'STATIC_SCANNING',
  'GENERATING_TESTS',
  'MUTATION_TESTING',
  'SANDBOX_EXECUTING',
  'SCORING',
  'REPORTING',
] as const;

export type PhaseName = (typeof PHASE_ORDER)[number];

export const SEVERITY_ORDER = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO'] as const;
export type Severity = (typeof SEVERITY_ORDER)[number];

export const VERDICT_ORDER = ['TRUE_POSITIVE', 'FALSE_POSITIVE', 'UNCERTAIN'] as const;
export type Verdict = (typeof VERDICT_ORDER)[number];

export const STATUS_COLORS: Record<string, string> = {
  QUEUED: 'badge-info',
  CLONING: 'badge-info',
  TRIAGING: 'badge-info',
  STATIC_SCANNING: 'badge-info',
  GENERATING_TESTS: 'badge-info',
  MUTATION_TESTING: 'badge-info',
  SANDBOX_EXECUTING: 'badge-info',
  SCORING: 'badge-info',
  REPORTING: 'badge-info',
  COMPLETED: 'badge-success',
  PARTIAL_COMPLETED: 'badge-warning',
  FAILED: 'badge-error',
  TIMED_OUT: 'badge-error',
  CANCELLED: 'badge-neutral',
};