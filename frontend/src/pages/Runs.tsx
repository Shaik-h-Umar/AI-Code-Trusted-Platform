import { useState, useEffect, useCallback } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useRuns } from '@/hooks/useApi';
import { RunTable } from '@/components/runs/RunTable';
import { Card } from '@/components/ui/Card';
import type { ListRunsParams } from '@/types/api';

export function Runs() {
  const [searchParams, setSearchParams] = useSearchParams();

  // Initialize params from URL
  const initialParams: ListRunsParams = {
    page: parseInt(searchParams.get('page') || '1', 10),
    page_size: parseInt(searchParams.get('page_size') || '20', 10),
    status: searchParams.get('status') || undefined,
    repository: searchParams.get('repository') || undefined,
    search: searchParams.get('search') || undefined,
  };

  const [params, setParams] = useState<ListRunsParams>(initialParams);

  const { data, loading, error } = useRuns(params);

  const handlePageChange = useCallback((page: number) => {
    setParams(p => {
      const newParams = { ...p, page };
      updateURL(newParams);
      return newParams;
    });
  }, []);

  const handlePageSizeChange = useCallback((page_size: number) => {
    setParams(p => {
      const newParams = { ...p, page_size, page: 1 };
      updateURL(newParams);
      return newParams;
    });
  }, []);

  const handleSearchChange = useCallback((search: string) => {
    setParams(p => {
      const newParams = { ...p, search: search || undefined, page: 1 };
      updateURL(newParams);
      return newParams;
    });
  }, []);

  const handleStatusChange = useCallback((status: string) => {
    setParams(p => {
      const newParams = { ...p, status: status || undefined, page: 1 };
      updateURL(newParams);
      return newParams;
    });
  }, []);

  const handleRepositoryChange = useCallback((repository: string) => {
    setParams(p => {
      const newParams = { ...p, repository: repository || undefined, page: 1 };
      updateURL(newParams);
      return newParams;
    });
  }, []);

  const updateURL = (newParams: ListRunsParams) => {
    const newSearchParams = new URLSearchParams();
    if (newParams.page && newParams.page > 1) newSearchParams.set('page', newParams.page.toString());
    if (newParams.page_size && newParams.page_size !== 20) newSearchParams.set('page_size', newParams.page_size.toString());
    if (newParams.status) newSearchParams.set('status', newParams.status);
    if (newParams.repository) newSearchParams.set('repository', newParams.repository);
    if (newParams.search) newSearchParams.set('search', newParams.search);
    setSearchParams(newSearchParams, { replace: true });
  };

  // Sync URL changes (e.g., from browser back/forward) to state
  useEffect(() => {
    const newParams: ListRunsParams = {
      page: parseInt(searchParams.get('page') || '1', 10),
      page_size: parseInt(searchParams.get('page_size') || '20', 10),
      status: searchParams.get('status') || undefined,
      repository: searchParams.get('repository') || undefined,
      search: searchParams.get('search') || undefined,
    };
    setParams(newParams);
  }, [searchParams.toString()]);

  return (
    <div className="space-y-6 animate-in">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-text-primary">Verification Runs</h1>
          <p className="text-text-secondary mt-1">Browse and filter all PR verification runs</p>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-sm text-text-secondary">
            {data ? `Showing ${data.items.length} of ${data.total}` : 'Loading...'}
          </span>
        </div>
      </div>

      <Card>
        <RunTable
          runs={data?.items || []}
          total={data?.total || 0}
          page={params.page ?? 1}
          pageSize={params.page_size ?? 20}
          onPageChange={handlePageChange}
          onPageSizeChange={handlePageSizeChange}
          onSearchChange={handleSearchChange}
          onStatusChange={handleStatusChange}
          onRepositoryChange={handleRepositoryChange}
          searchValue={params.search || ''}
          statusValue={params.status || ''}
          repositoryValue={params.repository || ''}
          loading={loading}
        />
      </Card>

      {error && (
        <div className="card text-center text-error">
          <p>Failed to load runs: {error.message}</p>
        </div>
      )}
    </div>
  );
}