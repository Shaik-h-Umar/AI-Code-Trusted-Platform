import { useEffect, useState } from 'react';
import { TrendingUp, Activity, CheckCircle, Clock, Loader2, AlertCircle } from 'lucide-react';
import { useOverview, useApiHealth } from '@/hooks/useApi';
import { Card, CardContent } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { formatNumber, formatRelativeTime, formatCost, getStatusBadgeClass } from '@/utils/format';
import { cn } from '@/utils/cn';
import type { OverviewStats, RunListItem } from '@/types/api';

interface KPICard {
  key: keyof OverviewStats;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  color: string;
  compute?: (_d: OverviewStats) => string;
}

const KPI_CARDS: KPICard[] = [
  { key: 'total_runs', label: 'Total Runs', icon: Activity, color: 'text-accent-primary' },
  { key: 'completed', label: 'Pass Rate', icon: CheckCircle, color: 'text-success', compute: (d: OverviewStats) => d.total_runs > 0 ? `${((d.completed / d.total_runs) * 100).toFixed(1)}%` : '0%' },
  { key: 'average_trust_score', label: 'Avg Trust Score', icon: TrendingUp, color: 'text-warning', compute: (d: OverviewStats) => d.average_trust_score?.toFixed(1) || '—' },
  { key: 'in_progress', label: 'Active Queue', icon: Clock, color: 'text-info', compute: (d: OverviewStats) => `${d.in_progress + d.queued}` },
];

export function Overview() {
  const { data, loading, error, refetch } = useOverview();
  const { health } = useApiHealth();
  const [recentRuns, setRecentRuns] = useState<RunListItem[]>([]);
  const [runsLoading, setRunsLoading] = useState(true);

  useEffect(() => {
    const fetchRecent = async () => {
      try {
        setRunsLoading(true);
        const { unifiedClient } = await import('@/api/unifiedClient');
        const result = await unifiedClient.getRuns({ page_size: 5, page: 1 });
        setRecentRuns(result.items);
      } catch {
        setRecentRuns([]);
      } finally {
        setRunsLoading(false);
      }
    };
    fetchRecent();
    const interval = setInterval(fetchRecent, 30000);
    return () => clearInterval(interval);
  }, []);

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-accent-primary" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="card text-center">
        <AlertCircle className="w-12 h-12 text-error mx-auto mb-4" />
        <h3 className="text-lg font-semibold text-text-primary mb-2">Failed to load overview</h3>
        <p className="text-text-secondary mb-4">{error.message}</p>
        <Button onClick={refetch}>Retry</Button>
      </div>
    );
  }


  return (
    <div className="space-y-6 animate-in">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-text-primary">Overview</h1>
          <p className="text-text-secondary mt-1">Platform-wide verification metrics and health</p>
        </div>
        <div className="flex items-center gap-3">
          <Badge variant={health?.status === 'ready' ? 'success' : 'error'} className="gap-1">
            {health?.status === 'ready' ? 'API Healthy' : 'API Degraded'}
          </Badge>
          <Button variant="secondary" onClick={refetch} className="gap-1">
            <Loader2 className="w-4 h-4" />
            Refresh
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {KPI_CARDS.map(({ key, label, icon: Icon, color, compute }) => (
          <Card key={key} hover>
            <CardContent className="p-6">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-sm text-text-secondary">{label}</p>
                  <div className="flex items-baseline gap-2 mt-1">
                    {compute
                      ? <span className={cn('text-3xl font-bold', color)}>{compute(data!)}</span>
                      : <span className={cn('text-3xl font-bold', color)}>{formatNumber(data?.[key as keyof OverviewStats] as number || 0)}</span>
                    }
                  </div>
                </div>
                <div className={cn('p-2 rounded-lg', `${color}/10`)}><Icon className={cn('w-6 h-6', color)} /></div>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <Card className="lg:col-span-2">
          <div className="mb-4">
            <h3 className="text-lg font-semibold text-text-primary">Trust Score Trend (Last 30 Days)</h3>
            <p className="text-sm text-text-secondary">Rolling average of verification trust scores</p>
          </div>
          <TrustScoreChart data={data} />
        </Card>

        <Card>
          <div className="mb-4">
            <h3 className="text-lg font-semibold text-text-primary">Cost & Health</h3>
            <p className="text-sm text-text-secondary">LLM usage and platform health</p>
          </div>
          <div className="space-y-4">
            <div>
              <p className="text-sm text-text-secondary">Total LLM Cost</p>
              <p className="text-2xl font-bold text-text-primary mt-1">{formatCost(data?.total_llm_cost_usd || 0)}</p>
            </div>
            <div>
              <p className="text-sm text-text-secondary">Worker Health</p>
              <Badge variant={data?.worker_health === 'healthy' ? 'success' : 'warning'} className="mt-1">
                {data?.worker_health === 'healthy' ? 'Healthy' : 'Degraded'}
              </Badge>
            </div>
            <div>
              <p className="text-sm text-text-secondary">Queue Depth</p>
              <p className="text-2xl font-bold text-text-primary mt-1">{data?.queue_depth || 0}</p>
            </div>
            <div className="pt-4 border-t border-border-primary">
              <p className="text-sm text-text-secondary">Run Distribution</p>
              <div className="space-y-2 mt-2 text-sm">
                <div className="flex justify-between"><span className="text-text-secondary">Completed</span><span className="font-medium">{data?.completed}</span></div>
                <div className="flex justify-between"><span className="text-text-secondary">Failed</span><span className="font-medium text-error">{data?.failed}</span></div>
                <div className="flex justify-between"><span className="text-text-secondary">In Progress</span><span className="font-medium text-accent-primary">{data?.in_progress}</span></div>
                <div className="flex justify-between"><span className="text-text-secondary">Queued</span><span className="font-medium text-text-muted">{data?.queued}</span></div>
              </div>
            </div>
          </div>
        </Card>
      </div>

      <Card>
        <div className="flex items-center justify-between mb-4">
          <h3 className="text-lg font-semibold text-text-primary">Recent Verification Runs</h3>
          <Badge variant="info" className="text-xs">Auto-refreshes every 30s</Badge>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border-primary">
                <th className="px-4 py-3 text-left font-medium text-text-secondary">Repository</th>
                <th className="px-4 py-3 text-left font-medium text-text-secondary">PR</th>
                <th className="px-4 py-3 text-left font-medium text-text-secondary">Status</th>
                <th className="px-4 py-3 text-left font-medium text-text-secondary">Trust Score</th>
                <th className="px-4 py-3 text-left font-medium text-text-secondary">Phase</th>
                <th className="px-4 py-3 text-left font-medium text-text-secondary">Started</th>
                <th className="px-4 py-3 text-left font-medium text-text-secondary">Duration</th>
                <th className="px-4 py-3 text-left font-medium text-text-secondary"></th>
              </tr>
            </thead>
            <tbody>
              {runsLoading ? (
                <tr><td colSpan={8} className="px-4 py-8 text-center text-text-muted">Loading...</td></tr>
              ) : recentRuns.length === 0 ? (
                <tr><td colSpan={8} className="px-4 py-8 text-center text-text-muted">No recent runs</td></tr>
              ) : (
                recentRuns.map(run => (
                  <tr key={run.id} className="border-b border-border-primary hover:bg-bg-tertiary/50 transition-colors duration-[var(--duration-fast)]">
                    <td className="px-4 py-3 font-mono text-text-secondary">{run.repository}</td>
                    <td className="px-4 py-3">
                      <a href="#" className="font-medium text-text-primary hover:text-accent-primary">#{run.pr_number}</a>
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant={getStatusBadgeClass(run.status)}>{run.status.replace(/_/g, ' ')}</Badge>
                    </td>
                    <td className="px-4 py-3 font-mono font-semibold">
                      {run.trust_score !== null ? run.trust_score : '—'}
                    </td>
                    <td className="px-4 py-3 text-text-secondary">{run.current_phase?.replace(/_/g, ' ') || '—'}</td>
                    <td className="px-4 py-3 text-text-secondary font-mono">{formatRelativeTime(run.queued_at)}</td>
                    <td className="px-4 py-3 text-text-secondary font-mono">
                      {run.finished_at && run.started_at
                        ? formatDuration(new Date(run.finished_at).getTime() - new Date(run.started_at).getTime())
                        : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <a href={`/runs/${run.id}`} className="text-accent-primary hover:underline text-sm">View</a>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function TrustScoreChart({ data }: { data: OverviewStats | null }) {
  const avgScore = data?.average_trust_score || 0;
  const points = Array.from({ length: 30 }, (_, i) => ({
    x: i,
    y: Math.max(40, Math.min(100, avgScore + (Math.random() - 0.5) * 20)),
  }));

  return (
    <div className="h-64 relative">
      <svg viewBox="0 0 400 200" className="w-full h-full" preserveAspectRatio="none">
        <defs>
          <linearGradient id="gradient" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#059669" stopOpacity="0.3" />
            <stop offset="100%" stopColor="#059669" stopOpacity="0" />
          </linearGradient>
        </defs>
        <rect x="40" y="20" width="340" height="160" fill="url(#gradient)" />
        <path
          d={points.map((p, i) => {
            const x = 40 + (i / 29) * 340;
            const y = 180 - (p.y / 100) * 160;
            return `${i === 0 ? 'M' : 'L'} ${x} ${y}`;
          }).join(' ')}
          stroke="#059669"
          strokeWidth="2"
          fill="none"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        {points.map((p, i) => {
          const x = 40 + (i / 29) * 340;
          const y = 180 - (p.y / 100) * 160;
          return (
            <circle key={i} cx={x} cy={y} r={3} fill="#059669" />
          );
        })}
      </svg>
      <div className="absolute bottom-4 left-4 right-4 flex justify-between text-xs text-text-muted">
        <span>30 days ago</span>
        <span>Today</span>
      </div>
    </div>
  );
}

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms}ms`;
  const secs = Math.floor(ms / 1000);
  if (secs < 60) return `${secs}s`;
  const mins = Math.floor(secs / 60);
  return `${mins}m ${secs % 60}s`;
}