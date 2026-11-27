import { Link } from 'react-router-dom';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { formatRelativeTime, formatDuration, truncateSha, getStatusBadgeClass } from '@/utils/format';
import { Badge } from '@/components/ui/Badge';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from '@/components/ui/Table';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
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
  const statusOptions = [
    { value: '', label: 'All Status' },
    { value: 'QUEUED', label: 'Queued' },
    { value: 'CLONING', label: 'Cloning' },
    { value: 'TRIAGING', label: 'Triaging' },
    { value: 'STATIC_SCANNING', label: 'Static Scanning' },
    { value: 'GENERATING_TESTS', label: 'Generating Tests' },
    { value: 'MUTATION_TESTING', label: 'Mutation Testing' },
    { value: 'SANDBOX_EXECUTING', label: 'Sandbox Executing' },
    { value: 'SCORING', label: 'Scoring' },
    { value: 'REPORTING', label: 'Reporting' },
    { value: 'COMPLETED', label: 'Completed' },
    { value: 'PARTIAL_COMPLETED', label: 'Partial' },
    { value: 'FAILED', label: 'Failed' },
    { value: 'TIMED_OUT', label: 'Timed Out' },
    { value: 'CANCELLED', label: 'Cancelled' },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row gap-4 items-start sm:items-center justify-between">
        <div className="flex flex-col sm:flex-row gap-3 w-full sm:w-auto">
          <Input
            placeholder="Search PR, branch, commit..."
            className="w-full sm:w-64"
            aria-label="Search runs"
          />
          <Select
            options={statusOptions}
            placeholder="Filter by status"
            className="w-full sm:w-40"
            aria-label="Filter by status"
          />
        </div>
        <div className="text-sm text-text-secondary">
          Showing {runs.length} of {total} runs
        </div>
      </div>

      <Table>
        <TableHeader>
          <TableRow>
            <TableHead className="w-8">#</TableHead>
            <TableHead className="min-w-[200px]">Repository</TableHead>
            <TableHead className="w-32">PR / Branch</TableHead>
            <TableHead className="w-40">Commit</TableHead>
            <TableHead className="w-36">Status</TableHead>
            <TableHead className="w-36">Trust Score</TableHead>
            <TableHead className="w-40">Phase</TableHead>
            <TableHead className="w-40">Started</TableHead>
            <TableHead className="w-40">Duration</TableHead>
            <TableHead className="w-12"></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {loading ? (
            <TableRow>
              <TableCell colSpan={10} className="text-center py-8 text-text-muted">
                Loading runs...
              </TableCell>
            </TableRow>
          ) : runs.length === 0 ? (
            <TableRow>
              <TableCell colSpan={10} className="text-center py-8 text-text-muted">
                No runs found
              </TableCell>
            </TableRow>
          ) : (
            runs.map((run, index) => (
              <TableRow key={run.id}>
                <TableCell className="text-text-muted font-mono">
                  {(page - 1) * pageSize + index + 1}
                </TableCell>
                <TableCell>
                  <Link to={`/runs/${run.id}`} className="font-medium text-text-primary hover:text-accent-primary transition-colors">
                    {run.repository}
                  </Link>
                </TableCell>
                <TableCell>
                  <div className="flex flex-col gap-0.5">
                    <Link
                      to={`/runs/${run.id}`}
                      className="font-mono text-sm text-text-primary hover:text-accent-primary"
                    >
                      #{run.pr_number}
                    </Link>
                    <span className="text-xs text-text-muted font-mono">{run.branch}</span>
                  </div>
                </TableCell>
                <TableCell>
                  <code className="font-mono text-xs text-text-secondary">{truncateSha(run.commit_sha)}</code>
                </TableCell>
                <TableCell>
                  <Badge variant={getStatusBadgeClass(run.status) as any}>
                    {run.status.replace(/_/g, ' ')}
                  </Badge>
                </TableCell>
                <TableCell>
                  {run.trust_score !== null ? (
                    <div className="flex items-center gap-2">
                      <span className={cn(
                        'font-mono font-semibold',
                        run.trust_score >= 80 ? 'text-success' : run.trust_score >= 60 ? 'text-warning' : 'text-error'
                      )}>
                        {run.trust_score}
                      </span>
                      {run.confidence_interval && (
                        <span className="text-xs text-text-muted font-mono">
                          ±{run.confidence_interval.margin}
                        </span>
                      )}
                    </div>
                  ) : (
                    <span className="text-text-muted">—</span>
                  )}
                </TableCell>
                <TableCell>
                  <Badge variant="info" className="text-xs">
                    {run.current_phase?.replace(/_/g, ' ') || '—'}
                  </Badge>
                </TableCell>
                <TableCell className="text-text-secondary font-mono text-xs">
                  {formatRelativeTime(run.queued_at)}
                </TableCell>
                <TableCell className="text-text-secondary font-mono text-xs">
                  {run.finished_at && run.started_at
                    ? formatDuration(new Date(run.finished_at).getTime() - new Date(run.started_at).getTime())
                    : '—'}
                </TableCell>
                <TableCell>
                  <Link to={`/runs/${run.id}`} className="text-accent-primary hover:underline text-sm">
                    View
                  </Link>
                </TableCell>
              </TableRow>
            ))
          )}
        </TableBody>
      </Table>

      <div className="flex items-center justify-between">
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
            className="w-24"
          />
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => onPageChange(page - 1)}
            disabled={page === 1}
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
          >
            <ChevronRight className="w-4 h-4" />
          </Button>
        </div>
      </div>
    </div>
  );
}