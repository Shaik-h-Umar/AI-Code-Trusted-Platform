import type {
  OverviewStats,
  PaginatedRuns,
  RunDetail,
  RepositorySummary,
  RerunResponse,
  HealthStatus,
  ListRunsParams,
  GitHubInstallation,
  InstallationRepository,
  SyncRepositoriesRequest,
  SyncRepositoriesResponse,
} from '@/types/api';

const API_BASE = '/api/v1';

async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
    credentials: 'include',
    ...options,
  });

  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: 'Unknown error' }));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }

  return response.json();
}

function getCsrfToken(): string | null {
  const cookies = document.cookie.split(';');
  for (const cookie of cookies) {
    const [name, value] = cookie.trim().split('=');
    if (name === 'ct_csrf') {
      return decodeURIComponent(value);
    }
  }
  return null;
}

export const apiClient = {
  async getOverview(): Promise<OverviewStats> {
    return fetchJson<OverviewStats>(`${API_BASE}/overview`);
  },

  async getRuns(params: ListRunsParams = {}): Promise<PaginatedRuns> {
    const searchParams = new URLSearchParams();
    if (params.page) searchParams.set('page', params.page.toString());
    if (params.page_size) searchParams.set('page_size', params.page_size.toString());
    if (params.status) searchParams.set('status', params.status);
    if (params.repository) searchParams.set('repository', params.repository);
    if (params.search) searchParams.set('search', params.search);

    const query = searchParams.toString();
    return fetchJson<PaginatedRuns>(`${API_BASE}/runs${query ? `?${query}` : ''}`);
  },

  async getRun(runId: string): Promise<RunDetail> {
    return fetchJson<RunDetail>(`${API_BASE}/runs/${runId}`);
  },

  async rerunRun(runId: string): Promise<RerunResponse> {
    return fetchJson<RerunResponse>(`${API_BASE}/runs/${runId}/rerun`, {
      method: 'POST',
    });
  },

  async getRepositories(): Promise<RepositorySummary[]> {
    return fetchJson<RepositorySummary[]>(`${API_BASE}/repositories`);
  },

  async getHealth(): Promise<HealthStatus> {
    return fetchJson<HealthStatus>('/health/readyz');
  },

  async getGitHubInstallations(): Promise<GitHubInstallation[]> {
    return fetchJson<GitHubInstallation[]>(`${API_BASE}/auth/github/installations`);
  },

  async getInstallationRepositories(installationId: string): Promise<InstallationRepository[]> {
    return fetchJson<InstallationRepository[]>(`${API_BASE}/auth/github/installations/${installationId}/repositories`);
  },

  async syncInstallationRepositories(
    installationId: string,
    request: SyncRepositoriesRequest
  ): Promise<SyncRepositoriesResponse> {
    const csrfToken = getCsrfToken();
    return fetchJson<SyncRepositoriesResponse>(
      `${API_BASE}/auth/github/installations/${installationId}/repositories/sync`,
      {
        method: 'POST',
        headers: {
          ...(csrfToken ? { 'X-CSRF-Token': csrfToken } : {}),
        },
        body: JSON.stringify(request),
      }
    );
  },
};

export async function checkApiHealth(): Promise<boolean> {
  try {
    const health = await apiClient.getHealth();
    return health.status === 'ready';
  } catch {
    return false;
  }
}