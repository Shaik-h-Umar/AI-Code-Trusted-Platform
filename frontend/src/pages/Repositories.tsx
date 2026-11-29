import { useRepositories } from '@/hooks/useApi';
import { Card } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { Table, TableHeader, TableBody, TableRow, TableHead, TableCell } from '@/components/ui/Table';
import { formatNumber } from '@/utils/format';
import { GitBranch, Shield, AlertCircle } from 'lucide-react';
import { Link } from 'react-router-dom';
import { cn } from '@/utils/cn';

export function Repositories() {
  const { data, loading, error } = useRepositories();

  return (
    <div className="space-y-6 animate-in">
      <div>
        <h1 className="text-2xl font-bold text-text-primary">Repositories</h1>
        <p className="text-text-secondary mt-1">Enrolled repositories with gate configuration and run statistics</p>
      </div>

      <Card>
        {loading ? (
          <div className="flex items-center justify-center h-48">
            <div className="w-8 h-8 animate-spin rounded-full border-2 border-accent-primary border-t-transparent" />
          </div>
        ) : error ? (
          <div className="text-center py-8 text-error">
            <AlertCircle className="w-12 h-12 mx-auto mb-4" />
            <p>Failed to load repositories: {error.message}</p>
          </div>
        ) : data?.length === 0 ? (
          <div className="text-center py-12 text-text-muted">
            <GitBranch className="w-12 h-12 mx-auto mb-4 opacity-30" />
            <p className="text-lg font-medium">No repositories enrolled</p>
            <p className="text-sm mt-1">Connect a GitHub organization to start verifying PRs</p>
          </div>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-8">#</TableHead>
                <TableHead>Repository</TableHead>
                <TableHead className="w-36">Gate Threshold</TableHead>
                <TableHead className="w-40">Enforcement Mode</TableHead>
                <TableHead className="w-32">Status</TableHead>
                <TableHead className="w-36">Total Runs</TableHead>
                <TableHead className="w-40">Avg Trust Score</TableHead>
                <TableHead className="w-12"></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data!.map((repo, index) => (
                <TableRow key={repo.id}>
                  <TableCell className="text-text-muted font-mono">{index + 1}</TableCell>
                  <TableCell>
                    <div className="flex items-center gap-3">
                      <div className="p-2 rounded-lg bg-accent-primary/10">
                        <GitBranch className="w-5 h-5 text-accent-primary" />
                      </div>
                      <div>
                        <p className="font-medium text-text-primary">{repo.full_name}</p>
                        <p className="text-xs text-text-muted font-mono">{repo.id.slice(0, 8)}...</p>
                      </div>
                    </div>
                  </TableCell>
                  <TableCell>
                    <Badge variant={repo.gate_threshold >= 80 ? 'success' : repo.gate_threshold >= 60 ? 'warning' : 'info'}>
                      {repo.gate_threshold}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    <Badge variant={repo.gate_mode === 'POINT' ? 'info' : 'warning'}>
                      {repo.gate_mode === 'POINT' ? 'Advisory' : 'Blocking'}
                    </Badge>
                  </TableCell>
                  <TableCell>
                    <Badge variant={repo.is_enabled ? 'success' : 'neutral'}>
                      {repo.is_enabled ? 'Enabled' : 'Disabled'}
                    </Badge>
                  </TableCell>
                  <TableCell className="font-mono text-text-secondary">{formatNumber(repo.total_runs)}</TableCell>
                  <TableCell>
                    {repo.average_trust_score !== null ? (
                      <span className={cn(
                        'font-mono font-semibold',
                        repo.average_trust_score >= 80 ? 'text-success' : repo.average_trust_score >= 60 ? 'text-warning' : 'text-error'
                      )}>
                        {repo.average_trust_score.toFixed(1)}
                      </span>
                    ) : (
                      <span className="text-text-muted">—</span>
                    )}
                  </TableCell>
                  <TableCell>
                    <Link to={`/runs?repository=${encodeURIComponent(repo.full_name)}`} className="text-accent-primary hover:underline text-sm">
                      View
                    </Link>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>

      <Card>
        <div className="mb-4">
          <h3 className="text-lg font-semibold text-text-primary">Gate Configuration Guide</h3>
          <p className="text-sm text-text-secondary">Understanding enforcement modes and thresholds</p>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div className="p-4 bg-bg-tertiary rounded-lg border border-border-primary">
            <div className="flex items-center gap-3 mb-3">
              <div className="p-2 rounded-lg bg-info/10"><Shield className="w-5 h-5 text-info" /></div>
              <h4 className="font-medium text-text-primary">Advisory Mode (POINT)</h4>
            </div>
            <ul className="text-sm text-text-secondary space-y-1">
              <li>• Reports trust score but doesn't block merges</li>
              <li>• PR checks show pass/fail based on threshold</li>
              <li>• Teams can merge regardless of score</li>
              <li>• Recommended for initial rollout</li>
            </ul>
          </div>
          <div className="p-4 bg-bg-tertiary rounded-lg border border-border-primary">
            <div className="flex items-center gap-3 mb-3">
              <div className="p-2 rounded-lg bg-warning/10"><AlertCircle className="w-5 h-5 text-warning" /></div>
              <h4 className="font-medium text-text-primary">Blocking Mode (LOWER_BOUND)</h4>
            </div>
            <ul className="text-sm text-text-secondary space-y-1">
              <li>• Prevents merge if trust score below threshold</li>
              <li>• Required status check on protected branches</li>
              <li>• Only maintainers can override</li>
              <li>• Enforces quality gates in production</li>
            </ul>
          </div>
        </div>
      </Card>
    </div>
  );
}