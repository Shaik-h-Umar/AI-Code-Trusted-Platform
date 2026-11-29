import { Link } from 'react-router-dom';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { formatRelativeTime, formatDuration, truncateSha, getStatusBadgeClass } from '@/utils/format';
import { Badge } from '@/components/ui/Badge';
import { Table } from '@/components/ui/Table';
import { Button } from '@/components/ui/Button';
import { Select } from '@/components/ui/Select';
import { cn } from '@/utils/cn';
import type { RunListItem } from '@/types/api';

interface RunTableProps {
  runs: RunListItem[];
  total: number;
  page: number;
  pageSize: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (size: number) => void;
  loading?: boolean;
}

export function RunTable({
  runs,
  total,
  page,
  pageSize,
  onPageChange,
  onPageSizeChange,
  loading,
}: RunTableProps) {
  return (
    <div className="space-y-3">
      <div className="overflow-x-auto">
        <Table>
          <thead>
            <tr className="border-b border-border-primary">
              <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-8">#</th>
              <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider min-w-[300px]">Pull Request</th>
              <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-40">Repository</th>
              <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-36">Commit</th>
              <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-36">Status</th>
              <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-40">Trust Score</th>
              <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-48">Phase</th>
              <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-40">Started</th>
              <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-36">Duration</th>
              <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-12"></th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={10} className="px-3 py-8 text-center text-text-muted">Loading runs...</td>
              </tr>
            ) : runs.length === 0 ? (
              <tr>
                <td colSpan={10} className="px-3 py-8 text-center text-text-muted">No runs found</td>
              </tr>
            ) : (
              runs.map((run, index) => (
                <tr key={run.id} className="border-b border-border-primary hover:bg-bg-tertiary transition-colors">
                  <td className="px-3 py-2 font-mono text-text-muted text-xs">{(page - 1) * pageSize + index + 1}</td>
                  <td className="px-3 py-2">
                    <div className="flex flex-col gap-0.5 min-w-0">
                      <Link to={`/runs/${run.id}`} className="font-medium text-text-primary hover:text-primary truncate">
                        #{run.pr_number}
                      </Link>
                      <span className="text-xs text-text-muted font-mono truncate">{run.branch}</span>
                    </div>
                  </td>
                  <td className="px-3 py-2 font-mono text-text-secondary text-xs">{run.repository}</td>
                  <td className="px-3 py-2">
                    <code className="font-mono text-xs text-text-secondary">{truncateSha(run.commit_sha)}</code>
                  </td>
                  <td className="px-3 py-2">
                    <Badge variant={getStatusBadgeClass(run.status)} className="text-xs">
                      {run.status.replace(/_/g, ' ')}
                    </Badge>
                  </td>
                  <td className="px-3 py-2">
                    {run.trust_score !== null ? (
                      <div className="flex items-center gap-2">
                        <span className={cn(
                          'font-mono font-semibold text-xs tabular-nums',
                          run.trust_score >= 80 ? 'text-success' : run.trust_score >= 60 ? 'text-warning' : 'text-error'
                        )}>
                          {run.trust_score}
                        </span>
                        {run.confidence_interval && (
                          <span className="text-[10px] text-text-muted font-mono">±{run.confidence_interval.margin}</span>
                        )}
                        <div className="progress-bar flex-1 max-w-[80px]">
                          <div className="progress-fill"
                            style={{
                              width: `${run.trust_score}%`,
                              background: run.trust_score >= 80 ? 'var(--color-success)' : run.trust_score >= 60 ? 'var(--color-warning)' : 'var(--color-error)'
                            }}
                          />
                        </div>
                      </div>
                    ) : (
                      <span className="text-text-muted text-xs">—</span>
                    )}
                  </td>
                  <td className="px-3 py-2">
                    <Badge variant="info" className="text-xs">
                      {run.current_phase?.replace(/_/g, ' ') || '—'}
                    </Badge>
                  </td>
                  <td className="px-3 py-2 text-text-secondary font-mono text-xs">{formatRelativeTime(run.queued_at)}</td>
                  <td className="px-3 py-2 text-text-secondary font-mono text-xs">
                    {run.finished_at && run.started_at
                      ? formatDuration(new Date(run.finished_at).getTime() - new Date(run.started_at).getTime())
                      : '—'}
                  </td>
                  <td className="px-3 py-2">
                    <Link to={`/runs/${run.id}`} className="text-primary hover:underline text-xs">View</Link>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </Table>
      </div>

      <div className="flex items-center justify-between pt-2 border-t border-border-primary">
        <div className="flex items-center gap-2">
          <span className="text-sm text-text-secondary">Rows per page:</span>
          <Select
            options={[
              { value: '10', label: '10' },
              { value: '20', label: '20' },
              { value: '50', label: '50' },
              { value: '100', label: '100' },
            ]}
            defaultValue={pageSize.toString()}
            onChange={e => onPageSizeChange(parseInt(e.target.value))}
            className="w-24 h-8"
          />
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => onPageChange(page - 1)}
            disabled={page === 1}
            className="h-8 w-8 p-0"
          >
            <ChevronLeft className="w-4 h-4" />
          </Button>
          <span className="text-sm text-text-secondary px-2">
            Page {page} of {Math.ceil(total / pageSize) || 1}
          </span>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => onPageChange(page + 1)}
            disabled={page >= Math.ceil(total / pageSize)}
            className="h-8 w-8 p-0"
          >
            <ChevronRight className="w-4 h-4" />
          </Button>
        </div>
      </div>
    </div>
  );
}