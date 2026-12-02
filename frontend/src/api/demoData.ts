import type {
  OverviewStats,
  RunDetail,
  RunListItem,
  RepositorySummary,
  FindingSummary,
  PhaseStatus,
  LLMCallSummary,
  TrustScoreDimension,
  ConfidenceInterval,
  RerunResponse,
  GitHubInstallation,
  InstallationRepository,
  SyncRepositoriesRequest,
  SyncRepositoriesResponse,
} from '@/types/api';

const DEMO_REPOS = [
  'github.com/org/frontend-app',
  'github.com/org/backend-api',
  'github.com/org/mobile-client',
  'github.com/org/data-pipeline',
  'github.com/org/auth-service',
];

const DEMO_STATUSES = [
  'COMPLETED',
  'COMPLETED',
  'COMPLETED',
  'COMPLETED',
  'PARTIAL_COMPLETED',
  'FAILED',
  'IN_PROGRESS',
  'QUEUED',
];

const DEMO_FINDINGS: FindingSummary[] = [
  {
    id: '1',
    cwe_ids: ['CWE-79'],
    category: 'SECURITY',
    severity: 'CRITICAL',
    confidence_tier: 'VERIFIED',
    status: 'OPEN',
    file_path: 'src/components/SearchInput.tsx',
    line_start: 42,
    line_end: 48,
    title: 'Reflected XSS in Search Input',
    description: 'User-controlled input directly rendered without sanitization in search results component',
    snippet: 'return <div dangerouslySetInnerHTML={{__html: query}} />',
    llm_verdict: 'TRUE_POSITIVE',
    llm_confidence: 0.97,
    llm_rationale: 'Direct rendering of unsanitized user input via dangerouslySetInnerHTML creates XSS vulnerability. Confirmed exploitability via sandbox probe.',
    score_impact: -15.0,
  },
  {
    id: '2',
    cwe_ids: ['CWE-89'],
    category: 'SECURITY',
    severity: 'HIGH',
    confidence_tier: 'VERIFIED',
    status: 'OPEN',
    file_path: 'src/api/users.ts',
    line_start: 112,
    line_end: 118,
    title: 'SQL Injection in User Lookup',
    description: 'String concatenation used to build SQL query with user-supplied ID parameter',
    snippet: `const query = \`SELECT * FROM users WHERE id = \${userId}\`;`,
    llm_verdict: 'TRUE_POSITIVE',
    llm_confidence: 0.94,
    llm_rationale: 'Direct string interpolation in SQL query allows injection. Sandbox confirmed data exfiltration possible.',
    score_impact: -12.0,
  },
  {
    id: '3',
    cwe_ids: ['CWE-327'],
    category: 'CRYPTO',
    severity: 'MEDIUM',
    confidence_tier: 'HIGH',
    status: 'OPEN',
    file_path: 'src/utils/crypto.ts',
    line_start: 28,
    line_end: 35,
    title: 'Weak Cryptographic Hash (MD5)',
    description: 'MD5 used for password hashing instead of bcrypt or Argon2',
    snippet: 'return crypto.createHash("md5").update(password).digest("hex");',
    llm_verdict: 'TRUE_POSITIVE',
    llm_confidence: 0.89,
    llm_rationale: 'MD5 is cryptographically broken and unsuitable for password hashing. No sandbox probe needed - known vulnerability.',
    score_impact: -8.0,
  },
  {
    id: '4',
    cwe_ids: ['CWE-798'],
    category: 'SECURITY',
    severity: 'HIGH',
    confidence_tier: 'MEDIUM',
    status: 'FALSE_POSITIVE',
    file_path: 'src/config/constants.ts',
    line_start: 15,
    line_end: 15,
    title: 'Hardcoded API Key',
    description: 'Possible hardcoded secret detected in constants file',
    snippet: 'export const API_KEY = "sk_test_1234567890abcdef";',
    llm_verdict: 'FALSE_POSITIVE',
    llm_confidence: 0.82,
    llm_rationale: 'This is a test/staging key with no production access. Sandbox probe confirmed no real credentials exposed.',
    score_impact: 0,
  },
  {
    id: '5',
    cwe_ids: ['CWE-22'],
    category: 'SECURITY',
    severity: 'MEDIUM',
    confidence_tier: 'HIGH',
    status: 'OPEN',
    file_path: 'src/api/files.ts',
    line_start: 67,
    line_end: 73,
    title: 'Path Traversal in File Download',
    description: 'User-supplied filename used without validation in file path construction',
    snippet: `const filePath = path.join(__dirname, 'uploads', userFilename);`,
    llm_verdict: 'TRUE_POSITIVE',
    llm_confidence: 0.91,
    llm_rationale: 'Path traversal allows reading arbitrary files. Sandbox confirmed /etc/passwd readable.',
    score_impact: -10.0,
  },
  {
    id: '6',
    cwe_ids: ['CWE-611'],
    category: 'SECURITY',
    severity: 'HIGH',
    confidence_tier: 'VERIFIED',
    status: 'OPEN',
    file_path: 'src/parsers/xml.ts',
    line_start: 22,
    line_end: 28,
    title: 'XXE in XML Parser',
    description: 'XML parser configured with external entity processing enabled',
    snippet: 'const parser = new DOMParser(); parser.parseFromString(xml, "text/xml");',
    llm_verdict: 'TRUE_POSITIVE',
    llm_confidence: 0.95,
    llm_rationale: 'XXE allows file read and SSRF. Sandbox confirmed internal service enumeration possible.',
    score_impact: -11.0,
  },
];

const DEMO_PHASES: PhaseStatus[] = [
  { name: 'CLONING', status: 'COMPLETED', started_at: '2024-01-15T10:00:00Z', finished_at: '2024-01-15T10:00:15Z', duration_ms: 15000, error: null },
  { name: 'TRIAGING', status: 'COMPLETED', started_at: '2024-01-15T10:00:15Z', finished_at: '2024-01-15T10:01:30Z', duration_ms: 75000, error: null },
  { name: 'STATIC_SCANNING', status: 'COMPLETED', started_at: '2024-01-15T10:01:30Z', finished_at: '2024-01-15T10:04:00Z', duration_ms: 150000, error: null },
  { name: 'GENERATING_TESTS', status: 'COMPLETED', started_at: '2024-01-15T10:04:00Z', finished_at: '2024-01-15T10:06:30Z', duration_ms: 150000, error: null },
  { name: 'MUTATION_TESTING', status: 'COMPLETED', started_at: '2024-01-15T10:06:30Z', finished_at: '2024-01-15T10:12:00Z', duration_ms: 330000, error: null },
  { name: 'SANDBOX_EXECUTING', status: 'COMPLETED', started_at: '2024-01-15T10:12:00Z', finished_at: '2024-01-15T10:15:30Z', duration_ms: 210000, error: null },
  { name: 'SCORING', status: 'COMPLETED', started_at: '2024-01-15T10:15:30Z', finished_at: '2024-01-15T10:15:45Z', duration_ms: 15000, error: null },
  { name: 'REPORTING', status: 'COMPLETED', started_at: '2024-01-15T10:15:45Z', finished_at: '2024-01-15T10:16:00Z', duration_ms: 15000, error: null },
];

const DEMO_LLM_BREAKDOWN: LLMCallSummary[] = [
  { purpose: 'TRIAGE', provider: 'openai', model: 'gpt-4', calls: 12, input_tokens: 45000, output_tokens: 8500, cost_usd: 0.089, avg_latency_ms: 2100 },
  { purpose: 'TEST_GENERATION', provider: 'openai', model: 'gpt-4', calls: 28, input_tokens: 180000, output_tokens: 42000, cost_usd: 0.412, avg_latency_ms: 3400 },
  { purpose: 'VERIFICATION', provider: 'anthropic', model: 'claude-3-5-sonnet', calls: 6, input_tokens: 25000, output_tokens: 5500, cost_usd: 0.067, avg_latency_ms: 1800 },
  { purpose: 'SCORING', provider: 'openai', model: 'gpt-4', calls: 2, input_tokens: 8000, output_tokens: 1200, cost_usd: 0.015, avg_latency_ms: 950 },
];

const DEMO_DIMENSIONS: TrustScoreDimension[] = [
  { dimension: 'E', score: 88, state: 'EVALUATED', coverage: 92.5 },
  { dimension: 'M', score: 82, state: 'EVALUATED', coverage: 87.0 },
  { dimension: 'S', score: 75, state: 'EVALUATED', coverage: 78.5 },
  { dimension: 'C', score: 90, state: 'EVALUATED', coverage: 94.0 },
  { dimension: 'D', score: 85, state: 'EVALUATED', coverage: 81.0 },
];

const DEMO_CONFIDENCE: ConfidenceInterval = { lower: 78, upper: 92, margin: 7 };

function generateDemoRuns(count: number): RunListItem[] {
  return Array.from({ length: count }, (_, i) => {
    const repo = DEMO_REPOS[i % DEMO_REPOS.length];
    const status = DEMO_STATUSES[i % DEMO_STATUSES.length];
    const isCompleted = status === 'COMPLETED' || status === 'PARTIAL_COMPLETED';
    const baseDate = new Date('2024-01-15T10:00:00Z');
    baseDate.setDate(baseDate.getDate() - i);

    return {
      id: `demo-run-${i + 1}`,
      repository: repo,
      pr_number: 100 + i,
      branch: `feature/pr-${100 + i}`,
      commit_sha: `abc123def${i.toString().padStart(3, '0')}`,
      status,
      current_phase: status === 'IN_PROGRESS' ? 'MUTATION_TESTING' : status === 'QUEUED' ? 'QUEUED' : 'COMPLETED',
      trust_score: isCompleted ? 72 + (i * 3) % 25 : null,
      confidence_interval: isCompleted ? { ...DEMO_CONFIDENCE, lower: 70 + (i % 10), upper: 85 + (i % 15) } : null,
      queued_at: baseDate.toISOString(),
      started_at: status !== 'QUEUED' ? new Date(baseDate.getTime() + 30000).toISOString() : null,
      finished_at: isCompleted ? new Date(baseDate.getTime() + 900000).toISOString() : null,
    };
  });
}

export const demoOverview: OverviewStats = {
  total_runs: 142,
  completed: 98,
  failed: 12,
  in_progress: 3,
  queued: 5,
  average_trust_score: 81.4,
  total_llm_cost_usd: 247.83,
  worker_health: 'healthy',
  queue_depth: 8,
};

export const demoRuns: RunListItem[] = generateDemoRuns(20);

export const demoRepositories: RepositorySummary[] = DEMO_REPOS.map((repo, i) => ({
  id: `repo-${i + 1}`,
  full_name: repo,
  is_enabled: true,
  gate_threshold: 80,
  gate_mode: i % 2 === 0 ? 'POINT' : 'LOWER_BOUND',
  total_runs: 25 + i * 3,
  average_trust_score: 75 + i * 2,
}));

export function getDemoRunDetail(runId: string): RunDetail {
  const index = parseInt(runId.split('-').pop() || '1', 10) - 1;
  const run = demoRuns[index] || demoRuns[0];
  const isCompleted = run.status === 'COMPLETED' || run.status === 'PARTIAL_COMPLETED';

  return {
    ...run,
    base_sha: run.commit_sha.slice(0, 8) + '00000000',
    pr_title: `Feature: Add user authentication flow #${run.pr_number}`,
    status_reason: run.status === 'FAILED' ? 'Sandbox execution timeout' : null,
    failed_phase: run.status === 'FAILED' ? 'SANDBOX_EXECUTING' : null,
    error_code: run.status === 'FAILED' ? 'SANDBOX_TIMEOUT' : null,
    error_detail: run.status === 'FAILED' ? 'Sandbox execution exceeded 10 minute limit during mutation testing' : null,
    trigger_type: 'WEBHOOK_OPENED',
    attempt: 1,
    max_attempts: 3,
    trust_score: isCompleted ? run.trust_score : null,
    confidence_interval: isCompleted ? run.confidence_interval : null,
    dimension_scores: DEMO_DIMENSIONS,
    duration_ms: isCompleted ? 540000 : null,
    engine_version: '1.2.0',
    rubric_version: '2.1',
    scoring_version: '1.0',
    sandbox_image_digest: 'sha256:abc123...',
    phase_statuses: DEMO_PHASES,
    findings: DEMO_FINDINGS,
    llm_breakdown: DEMO_LLM_BREAKDOWN,
    total_llm_calls: 48,
    total_llm_cost_usd: 0.583,
    verified_count: 4,
    high_count: 2,
    medium_count: 3,
    low_count: 1,
    gate_threshold: 80,
    gate_value: isCompleted ? run.trust_score : null,
    conclusion: isCompleted && (run.trust_score || 0) >= 80 ? 'SUCCESS' : isCompleted ? 'FAILURE' : null,
  };
}

export async function demoRerunRun(_runId: string): Promise<RerunResponse> {
  await new Promise(resolve => setTimeout(resolve, 500));
  return {
    success: true,
    run_id: `demo-run-${Date.now()}`,
    new_status: 'QUEUED',
    message: `Run re-enqueued as run #${Math.floor(Math.random() * 100) + 5}`,
  };
}

export const demoGitHubInstallations: GitHubInstallation[] = [
  {
    id: 'inst-1',
    github_installation_id: 12345678,
    target_type: 'ORGANIZATION',
    repository_selection: 'SELECTED',
    account_login: 'my-org',
    account_avatar_url: 'https://avatars.githubusercontent.com/u/12345678?v=4',
    suspended_at: null,
  },
  {
    id: 'inst-2',
    github_installation_id: 87654321,
    target_type: 'USER',
    repository_selection: 'ALL',
    account_login: 'my-user',
    account_avatar_url: 'https://avatars.githubusercontent.com/u/87654321?v=4',
    suspended_at: null,
  },
];

export const demoInstallationRepositories: InstallationRepository[] = [
  {
    id: 'repo-1',
    github_repo_id: 11111111,
    full_name: 'my-org/frontend-app',
    is_private: true,
    default_branch: 'main',
    primary_language: 'TypeScript',
    is_enabled: false,
    trust_threshold: 80,
    gate_mode: 'POINT',
  },
  {
    id: 'repo-2',
    github_repo_id: 22222222,
    full_name: 'my-org/backend-api',
    is_private: true,
    default_branch: 'main',
    primary_language: 'Go',
    is_enabled: false,
    trust_threshold: 80,
    gate_mode: 'POINT',
  },
  {
    id: 'repo-3',
    github_repo_id: 33333333,
    full_name: 'my-org/mobile-client',
    is_private: true,
    default_branch: 'main',
    primary_language: 'Swift',
    is_enabled: false,
    trust_threshold: 80,
    gate_mode: 'LOWER_BOUND',
  },
  {
    id: 'repo-4',
    github_repo_id: 44444444,
    full_name: 'my-org/data-pipeline',
    is_private: true,
    default_branch: 'main',
    primary_language: 'Python',
    is_enabled: false,
    trust_threshold: 80,
    gate_mode: 'POINT',
  },
  {
    id: 'repo-5',
    github_repo_id: 55555555,
    full_name: 'my-user/personal-project',
    is_private: false,
    default_branch: 'main',
    primary_language: 'JavaScript',
    is_enabled: false,
    trust_threshold: 80,
    gate_mode: 'POINT',
  },
];

export async function demoSyncRepositories(
  _installationId: string,
  request: SyncRepositoriesRequest
): Promise<SyncRepositoriesResponse> {
  await new Promise(resolve => setTimeout(resolve, 1000));
  const syncedRepos = demoInstallationRepositories
    .filter(r => request.repository_ids.includes(r.id))
    .map(r => ({ ...r, is_enabled: true }));
  return {
    synced: syncedRepos.length,
    skipped: request.repository_ids.length - syncedRepos.length,
    repositories: syncedRepos,
  };
}