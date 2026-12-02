import { useRepositories } from '@/hooks/useApi';
import { Card } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { Table } from '@/components/ui/Table';
import { Button } from '@/components/ui/Button';
import { formatNumber } from '@/utils/format';
import { GitBranch, Shield, AlertCircle, ChevronRight, Plus, Github } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { cn } from '@/utils/cn';
import { useAuth } from '@/contexts/AuthContext';

export function Repositories() {
  const { data, loading, error } = useRepositories();
  const { isAuthenticated, login } = useAuth();
  const navigate = useNavigate();

  const handleConnectRepos = () => {
    if (!isAuthenticated) {
      login('live');
    } else {
      navigate('/repositories/connect');
    }
  };

  return (
    <div className="space-y-4 animate-in">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-text-primary">Repositories</h1>
          <p className="text-text-secondary text-sm mt-0.5">Enrolled repositories with gate configuration and run statistics</p>
        </div>
        <Button variant="primary" size="sm" onClick={handleConnectRepos} className="h-8 flex items-center gap-2">
          <Github className="w-4 h-4" />
          <Plus className="w-4 h-4" />
          Connect GitHub Repositories
        </Button>
      </div>

      <Card className="p-0 overflow-hidden">
        {loading ? (
          <div className="flex items-center justify-center h-48">
            <div className="w-8 h-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          </div>
        ) : error ? (
          <div className="p-6 text-center text-error">
            <AlertCircle className="w-12 h-12 mx-auto mb-4" />
            <p>Failed to load repositories: {error.message}</p>
          </div>
        ) : data?.length === 0 ? (
          <div className="p-8 text-center text-text-muted">
            <GitBranch className="w-12 h-12 mx-auto mb-4 opacity-30" />
            <p className="text-lg font-medium">No repositories enrolled</p>
            <p className="text-sm mt-1 mb-6">Connect a GitHub organization to start verifying PRs</p>
            <Button variant="primary" size="lg" onClick={handleConnectRepos} className="flex items-center gap-2 mx-auto">
              <Github className="w-5 h-5" />
              <Plus className="w-5 h-5" />
              Connect GitHub Repositories
            </Button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <thead>
                <tr className="border-b border-border-primary">
                  <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-8">#</th>
                  <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider min-w-[280px]">Repository</th>
                  <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-40">Gate Threshold</th>
                  <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-40">Enforcement</th>
                  <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-32">Status</th>
                  <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-36">Total Runs</th>
                  <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-48">Pass Rate / Avg Score</th>
                  <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-40">Last Run</th>
                  <th className="px-3 py-2 text-left font-medium text-text-secondary text-xs uppercase tracking-wider w-12"></th>
                </tr>
              </thead>
              <tbody>
                {data!.map((repo, index) => (
                  <tr key={repo.id} className="border-b border-border-primary hover:bg-bg-tertiary transition-colors">
                    <td className="px-3 py-2 font-mono text-text-muted text-xs">{index + 1}</td>
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-2">
                        <div className="w-8 h-8 rounded-md bg-primary/15 flex items-center justify-center flex-shrink-0">
                          <GitBranch className="w-4 h-4 text-primary" />
                        </div>
                        <div className="min-w-0">
                          <p className="font-medium text-text-primary truncate">{repo.full_name}</p>
                          <p className="text-[10px] text-text-muted font-mono truncate">{repo.id.slice(0, 8)}...</p>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-2">
                        <Badge variant={repo.gate_threshold >= 80 ? 'success' : repo.gate_threshold >= 60 ? 'warning' : 'info'} className="text-xs">
                          {repo.gate_threshold}
                        </Badge>
                        <div className="progress-bar flex-1 max-w-[100px]">
                          <div className="progress-fill"
                            style={{
                              width: `${repo.gate_threshold}%`,
                              background: repo.gate_threshold >= 80 ? 'var(--color-success)' : repo.gate_threshold >= 60 ? 'var(--color-warning)' : 'var(--color-primary)'
                            }}
                          />
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-2">
                      <Badge variant={repo.gate_mode === 'POINT' ? 'info' : 'warning'} className="text-xs">
                        {repo.gate_mode === 'POINT' ? 'Advisory' : 'Blocking'}
                      </Badge>
                    </td>
                    <td className="px-3 py-2">
                      <Badge variant={repo.is_enabled ? 'success' : 'neutral'} className="text-xs">
                        {repo.is_enabled ? 'Enabled' : 'Disabled'}
                      </Badge>
                    </td>
                    <td className="px-3 py-2 font-mono text-text-secondary text-xs">{formatNumber(repo.total_runs)}</td>
                    <td className="px-3 py-2">
                      {repo.average_trust_score !== null && repo.total_runs > 0 ? (
                        <div className="flex items-center gap-2">
                          <span className={cn(
                            'font-mono font-semibold text-xs',
                            repo.average_trust_score >= 80 ? 'text-success' : repo.average_trust_score >= 60 ? 'text-warning' : 'text-error'
                          )}>
                            {repo.average_trust_score.toFixed(1)}
                          </span>
                          <div className="progress-bar flex-1 max-w-[80px]">
                            <div className="progress-fill"
                              style={{
                                width: `${repo.average_trust_score}%`,
                                background: repo.average_trust_score >= 80 ? 'var(--color-success)' : repo.average_trust_score >= 60 ? 'var(--color-warning)' : 'var(--color-error)'
                              }}
                            />
                          </div>
                        </div>
                      ) : (
                        <span className="text-text-muted text-xs">—</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-text-secondary text-xs">
                      —
                    </td>
                    <td className="px-3 py-2">
                      <Link to={`/runs?repository=${encodeURIComponent(repo.full_name)}`} className="text-primary hover:underline text-xs flex items-center gap-1">
                        Inspect Runs
                        <ChevronRight className="w-3.5 h-3.5" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        )}
      </Card>

      {/* Gate Configuration Guide */}
      <Card>
        <div className="p-3 border-b border-border-primary">
          <h3 className="font-semibold text-text-primary">Gate Configuration Guide</h3>
        </div>
        <div className="p-3">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="p-3 bg-bg-tertiary rounded-md border border-border-primary">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-7 h-7 rounded-md bg-info/15 flex items-center justify-center">
                  <Shield className="w-4 h-4 text-info" />
                </div>
                <h4 className="font-medium text-text-primary">Advisory Mode (POINT)</h4>
              </div>
              <ul className="text-sm text-text-secondary space-y-1">
                <li>• Reports trust score but doesn't block merges</li>
                <li>• PR checks show pass/fail based on threshold</li>
                <li>• Teams can merge regardless of score</li>
                <li>• Recommended for initial rollout</li>
              </ul>
            </div>
            <div className="p-3 bg-bg-tertiary rounded-md border border-border-primary">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-7 h-7 rounded-md bg-warning/15 flex items-center justify-center">
                  <AlertCircle className="w-4 h-4 text-warning" />
                </div>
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
        </div>
      </Card>
    </div>
  );
}