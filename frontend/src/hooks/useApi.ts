import { useState, useEffect, useCallback } from 'react';
import { unifiedClient, subscribeToModeChange, getDataMode } from '@/api/unifiedClient';
import type { DataMode } from '@/api/unifiedClient';
import type { ListRunsParams } from '@/types/api';
import type { RunDetail, OverviewStats, PaginatedRuns, RepositorySummary, GitHubInstallation, InstallationRepository, SyncRepositoriesRequest, SyncRepositoriesResponse } from '@/types/api';

export function useDataMode(): DataMode {
  const [mode, setMode] = useState<DataMode>(getDataMode());
  useEffect(() => {
    subscribeToModeChange(() => setMode(getDataMode()));
    const handleModeChange = () => setMode(getDataMode());
    window.addEventListener('data-mode-changed', handleModeChange);
    return () => window.removeEventListener('data-mode-changed', handleModeChange);
  }, []);
  return mode;
}

export function useApiHealth(interval = 30000) {
  const [health, setHealth] = useState<{ status: string; checks: Record<string, unknown> } | null>(null);
  const [loading, setLoading] = useState(true);

  const check = useCallback(async () => {
    try {
      const h = await unifiedClient.getHealth();
      setHealth(h);
    } catch {
      setHealth({ status: 'not ready', checks: {} });
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    check();
    const id = setInterval(check, interval);
    return () => { clearInterval(id); };
  }, [check, interval]);

  return { health, loading, refetch: check };
}

export function useOverview() {
  const [data, setData] = useState<OverviewStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);

  const fetch = useCallback(async () => {
    try {
      setLoading(true);
      const d = await unifiedClient.getOverview();
      setData(d);
      setError(null);
    } catch (e) {
      setError(e as Error);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetch(); }, [fetch]);

  // Refetch when data mode changes
  useEffect(() => {
    const handleModeChange = () => fetch();
    window.addEventListener('data-mode-changed', handleModeChange);
    return () => window.removeEventListener('data-mode-changed', handleModeChange);
  }, [fetch]);

  return { data, loading, error, refetch: fetch };
}

export function useRuns(params: ListRunsParams = {}) {
  const [data, setData] = useState<PaginatedRuns | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);

  const fetch = useCallback(async () => {
    try {
      setLoading(true);
      const d = await unifiedClient.getRuns(params);
      setData(d);
      setError(null);
    } catch (e) {
      setError(e as Error);
    } finally {
      setLoading(false);
    }
  }, [params]);

  useEffect(() => { fetch(); }, [fetch]);

  // Refetch when data mode changes
  useEffect(() => {
    const handleModeChange = () => fetch();
    window.addEventListener('data-mode-changed', handleModeChange);
    return () => window.removeEventListener('data-mode-changed', handleModeChange);
  }, [fetch]);

  return { data, loading, error, refetch: fetch };
}

export function useRun(runId: string | null) {
  const [data, setData] = useState<RunDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);

  const fetch = useCallback(async () => {
    if (!runId) return;
    try {
      setLoading(true);
      const d = await unifiedClient.getRun(runId);
      setData(d);
      setError(null);
    } catch (e) {
      setError(e as Error);
    } finally {
      setLoading(false);
    }
  }, [runId]);

  useEffect(() => { fetch(); }, [fetch]);

  // Refetch when data mode changes
  useEffect(() => {
    const handleModeChange = () => fetch();
    window.addEventListener('data-mode-changed', handleModeChange);
    return () => window.removeEventListener('data-mode-changed', handleModeChange);
  }, [fetch]);

  return { data, loading, error, refetch: fetch };
}

export function useRepositories() {
  const [data, setData] = useState<RepositorySummary[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);

  const fetch = useCallback(async () => {
    try {
      setLoading(true);
      const d = await unifiedClient.getRepositories();
      setData(d);
      setError(null);
    } catch (e) {
      setError(e as Error);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetch(); }, [fetch]);

  // Refetch when data mode changes
  useEffect(() => {
    const handleModeChange = () => fetch();
    window.addEventListener('data-mode-changed', handleModeChange);
    return () => window.removeEventListener('data-mode-changed', handleModeChange);
  }, [fetch]);

  return { data, loading, error, refetch: fetch };
}

export function useRerun() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  const rerun = useCallback(async (runId: string) => {
    try {
      setLoading(true);
      setError(null);
      return await unifiedClient.rerunRun(runId);
    } catch (e) {
      setError(e as Error);
      throw e;
    } finally {
      setLoading(false);
    }
  }, []);

  return { rerun, loading, error };
}

export function useGitHubInstallations() {
  const [data, setData] = useState<GitHubInstallation[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);

  const fetch = useCallback(async () => {
    try {
      setLoading(true);
      const d = await unifiedClient.getGitHubInstallations();
      setData(d);
      setError(null);
    } catch (e) {
      setError(e as Error);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { fetch(); }, [fetch]);

  // Refetch when data mode changes
  useEffect(() => {
    const handleModeChange = () => fetch();
    window.addEventListener('data-mode-changed', handleModeChange);
    return () => window.removeEventListener('data-mode-changed', handleModeChange);
  }, [fetch]);

  return { data, loading, error, refetch: fetch };
}

export function useInstallationRepositories(installationId: string | null) {
  const [data, setData] = useState<InstallationRepository[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);

  const fetch = useCallback(async () => {
    if (!installationId) {
      setData([]);
      setLoading(false);
      return;
    }
    try {
      setLoading(true);
      const d = await unifiedClient.getInstallationRepositories(installationId);
      setData(d);
      setError(null);
    } catch (e) {
      setError(e as Error);
    } finally {
      setLoading(false);
    }
  }, [installationId]);

  useEffect(() => { fetch(); }, [fetch]);

  // Refetch when data mode changes
  useEffect(() => {
    const handleModeChange = () => fetch();
    window.addEventListener('data-mode-changed', handleModeChange);
    return () => window.removeEventListener('data-mode-changed', handleModeChange);
  }, [fetch]);

  return { data, loading, error, refetch: fetch };
}

export function useSyncRepositories() {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  const sync = useCallback(async (installationId: string, request: SyncRepositoriesRequest): Promise<SyncRepositoriesResponse | null> => {
    try {
      setLoading(true);
      setError(null);
      return await unifiedClient.syncInstallationRepositories(installationId, request);
    } catch (e) {
      setError(e as Error);
      throw e;
    } finally {
      setLoading(false);
    }
  }, []);

  return { sync, loading, error };
}