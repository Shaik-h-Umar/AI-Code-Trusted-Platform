import { apiClient, checkApiHealth } from './client';
import {
  demoOverview,
  demoRuns,
  demoRepositories,
  getDemoRunDetail,
  demoRerunRun,
  demoGitHubInstallations,
  demoInstallationRepositories,
  demoSyncRepositories,
} from './demoData';
import type {
  OverviewStats,
  PaginatedRuns,
  RunDetail,
  RepositorySummary,
  RerunResponse,
  ListRunsParams,
  HealthStatus,
  GitHubInstallation,
  InstallationRepository,
  SyncRepositoriesRequest,
  SyncRepositoriesResponse,
} from '@/types/api';

export type DataMode = 'live' | 'demo';

let currentMode: DataMode = 'live';
let lastHealthCheck = 0;
const HEALTH_CHECK_INTERVAL = 30000;

const listeners = new Set<() => void>();

function initializeMode(): DataMode {
  if (typeof window !== 'undefined') {
    const stored = localStorage.getItem('dataMode') as DataMode | null;
    if (stored === 'live' || stored === 'demo') {
      currentMode = stored;
    }
  }
  return currentMode;
}

// Initialize on module load
initializeMode();

export function getDataMode(): DataMode {
  return currentMode;
}

export function setDataMode(mode: DataMode) {
  currentMode = mode;
  if (typeof window !== 'undefined') {
    localStorage.setItem('dataMode', mode);
  }
  listeners.forEach(cb => cb());
}

export function subscribeToModeChange(cb: () => void) {
  listeners.add(cb);
  return () => { listeners.delete(cb); };
}

export async function ensureHealthyMode(): Promise<DataMode> {
  const now = Date.now();
  if (now - lastHealthCheck < HEALTH_CHECK_INTERVAL) {
    return currentMode;
  }
  lastHealthCheck = now;

  const healthy = await checkApiHealth();
  if (!healthy && currentMode === 'live') {
    setDataMode('demo');
  } else if (healthy && currentMode === 'demo') {
    setDataMode('live');
  }
  return currentMode;
}

export const unifiedClient = {
  async getOverview(): Promise<OverviewStats> {
    const mode = await ensureHealthyMode();
    if (mode === 'demo') return demoOverview;
    try {
      return await apiClient.getOverview();
    } catch {
      setDataMode('demo');
      return demoOverview;
    }
  },

  async getRuns(params: ListRunsParams = {}): Promise<PaginatedRuns> {
    const mode = await ensureHealthyMode();
    if (mode === 'demo') {
      let items = [...demoRuns];
      if (params.status) items = items.filter(r => r.status === params.status);
      if (params.repository) items = items.filter(r => r.repository.includes(params.repository!));
      if (params.search) {
        const search = params.search.toLowerCase();
        items = items.filter(r =>
          r.repository.toLowerCase().includes(search) ||
          r.branch.toLowerCase().includes(search) ||
          r.commit_sha.toLowerCase().includes(search) ||
          r.pr_number.toString().includes(search)
        );
      }
      const page = params.page || 1;
      const pageSize = params.page_size || 20;
      const start = (page - 1) * pageSize;
      return {
        items: items.slice(start, start + pageSize),
        total: items.length,
        page,
        page_size: pageSize,
        total_pages: Math.ceil(items.length / pageSize),
      };
    }
    try {
      return await apiClient.getRuns(params);
    } catch {
      setDataMode('demo');
      return unifiedClient.getRuns(params);
    }
  },

  async getRun(runId: string): Promise<RunDetail> {
    const mode = await ensureHealthyMode();
    if (mode === 'demo' || runId.startsWith('demo-')) {
      return getDemoRunDetail(runId);
    }
    try {
      return await apiClient.getRun(runId);
    } catch {
      setDataMode('demo');
      return getDemoRunDetail(runId);
    }
  },

  async rerunRun(runId: string): Promise<RerunResponse> {
    const mode = getDataMode();
    if (mode === 'demo' || runId.startsWith('demo-')) {
      return demoRerunRun(runId);
    }
    try {
      return await apiClient.rerunRun(runId);
    } catch {
      setDataMode('demo');
      return demoRerunRun(runId);
    }
  },

  async getRepositories(): Promise<RepositorySummary[]> {
    const mode = await ensureHealthyMode();
    if (mode === 'demo') return demoRepositories;
    try {
      return await apiClient.getRepositories();
    } catch {
      setDataMode('demo');
      return demoRepositories;
    }
  },

  async getHealth(): Promise<HealthStatus> {
    const mode = await ensureHealthyMode();
    if (mode === 'demo') {
      return { status: 'ready', checks: { database: { status: 'ok' }, redis: { status: 'ok' } } };
    }
    try {
      return await apiClient.getHealth();
    } catch {
      return { status: 'not ready', checks: {} };
    }
  },

  async getGitHubInstallations(): Promise<GitHubInstallation[]> {
    const mode = await ensureHealthyMode();
    if (mode === 'demo') return demoGitHubInstallations;
    try {
      return await apiClient.getGitHubInstallations();
    } catch {
      setDataMode('demo');
      return demoGitHubInstallations;
    }
  },

  async getInstallationRepositories(installationId: string): Promise<InstallationRepository[]> {
    const mode = await ensureHealthyMode();
    if (mode === 'demo') return demoInstallationRepositories;
    try {
      return await apiClient.getInstallationRepositories(installationId);
    } catch {
      setDataMode('demo');
      return demoInstallationRepositories;
    }
  },

  async syncInstallationRepositories(
    installationId: string,
    request: SyncRepositoriesRequest
  ): Promise<SyncRepositoriesResponse> {
    const mode = getDataMode();
    if (mode === 'demo') return demoSyncRepositories(installationId, request);
    try {
      return await apiClient.syncInstallationRepositories(installationId, request);
    } catch {
      setDataMode('demo');
      return demoSyncRepositories(installationId, request);
    }
  },
};