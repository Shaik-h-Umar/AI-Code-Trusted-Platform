import { useState, useEffect, useCallback } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useRuns } from '@/hooks/useApi';
import { RunTable } from '@/components/runs/RunTable';
import { Card } from '@/components/ui/Card';
import { cn } from '@/utils/cn';
import type { ListRunsParams } from '@/types/api';

export function Runs() {
  const [searchParams, setSearchParams] = useSearchParams();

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

  const statusFilters = [
    { value: '', label: 'All' },
    { value: 'COMPLETED', label: 'Completed' },
    { value: 'IN_PROGRESS', label: 'In Progress' },
    { value: 'QUEUED', label: 'Queued' },
    { value: 'FAILED', label: 'Failed' },
    { value: 'PARTIAL_COMPLETED', label: 'Partial' },
    { value: 'TIMED_OUT', label: 'Timed Out' },
    { value: 'CANCELLED', label: 'Cancelled' },
  ];

  return (
    <div className="space-y-4 animate-in">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-text-primary">Verification Runs</h1>
          <p className="text-text-secondary text-sm mt-0.5">Browse and filter all PR verification runs</p>
        </div>
        <div className="flex items-center gap-2 text-sm text-text-secondary">
          {data ? `Showing ${data.items.length} of ${data.total}` : 'Loading...'}
        </div>
      </div>

      <Card className="p-3">
        {/* Filter Toolbar */}
        <div className="flex flex-col sm:flex-row gap-3 mb-3">
          <div className="flex-1 min-w-0">
            <input
              type="text"
              placeholder="Search PR, branch, commit, repo..."
              className="input"
              value={params.search || ''}
              onChange={(e) => handleSearchChange(e.target.value)}
              aria-label="Search runs"
            />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1 bg-bg-tertiary rounded-md p-0.5 border border-border-primary" role="group" aria-label="Status filters">
              {statusFilters.map(filter => (
                <button
                  key={filter.value}
                  type="button"
                  onClick={() => handleStatusChange(filter.value)}
                  className={cn(
                    'px-2.5 py-1 rounded-sm text-xs font-medium transition-colors duration-[var(--duration-fast)]',
                    params.status === filter.value
                      ? 'bg-primary text-white'
                      : 'text-text-secondary hover:text-text-primary hover:bg-bg-hover'
                  )}
                >
                  {filter.label}
                </button>
              ))}
            </div>
            {params.repository && (
              <div className="flex items-center gap-1.5 px-2 py-1 rounded-md bg-primary-muted border border-primary/30">
                <span className="text-xs font-medium text-primary">Repo:</span>
                <span className="text-xs text-text-secondary font-mono">{params.repository}</span>
                <button
                  onClick={() => handleRepositoryChange('')}
                  className="p-0.5 text-text-muted hover:text-text-primary"
                  aria-label="Clear repository filter"
                >
                  <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>
            )}
          </div>
        </div>

        <RunTable
          runs={data?.items || []}
          total={data?.total || 0}
          page={params.page ?? 1}
          pageSize={params.page_size ?? 20}
          onPageChange={handlePageChange}
          onPageSizeChange={handlePageSizeChange}
          loading={loading}
        />
      </Card>

      {error && (
        <div className="card p-4 text-center text-error">
          <p>Failed to load runs: {error.message}</p>
        </div>
      )}
    </div>
  );
}