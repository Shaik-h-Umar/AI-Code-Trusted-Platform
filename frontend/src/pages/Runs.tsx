import { useState } from 'react';
import { useRuns } from '@/hooks/useApi';
import { RunTable } from '@/components/runs/RunTable';
import { Card } from '@/components/ui/Card';
import type { ListRunsParams } from '@/types/api';

export function Runs() {
  const [params, setParams] = useState<ListRunsParams>({
    page: 1,
    page_size: 20,
  });

  const { data, loading, error } = useRuns(params);

  const handlePageChange = (page: number) => {
    setParams(p => ({ ...p, page }));
  };

  const handlePageSizeChange = (page_size: number) => {
    setParams(p => ({ ...p, page_size, page: 1 }));
  };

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