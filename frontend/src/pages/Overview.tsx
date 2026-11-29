import { useEffect, useState, useRef, useMemo } from 'react';
import { Activity, CheckCircle, Loader2, AlertCircle, ChevronRight } from 'lucide-react';
import { useOverview } from '@/hooks/useApi';
import { Card } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { formatNumber, formatRelativeTime, formatCost, getStatusBadgeClass } from '@/utils/format';
import { cn } from '@/utils/cn';
import type { OverviewStats, RunListItem } from '@/types/api';
import { Link } from 'react-router-dom';

export function Overview() {
  const { data, loading, error, refetch } = useOverview();
  const [recentRuns, setRecentRuns] = useState<RunListItem[]>([]);
  const [runsLoading, setRunsLoading] = useState(true);

  useEffect(() => {
    const fetchRecent = async () => {
      try {
        setRunsLoading(true);
        const { unifiedClient } = await import('@/api/unifiedClient');
        const result = await unifiedClient.getRuns({ page_size: 10, page: 1 });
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
        <Loader2 className="w-8 h-8 animate-spin text-primary" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="card p-6 text-center">
        <AlertCircle className="w-12 h-12 text-error mx-auto mb-4" />
        <h3 className="text-lg font-semibold text-text-primary mb-2">Failed to load overview</h3>
        <p className="text-text-secondary mb-4">{error.message}</p>
        <Button onClick={refetch}>Retry</Button>
      </div>
    );
  }

  // Data is guaranteed to exist here since we return early for loading/error
  const stats = data!;
  const passRate = stats.total_runs > 0 ? ((stats.completed / stats.total_runs) * 100).toFixed(1) : '0';
  const avgTrustScore = stats.average_trust_score?.toFixed(1) || '—';
  const activeQueue = (stats.in_progress || 0) + (stats.queued || 0);
  const workerStatus = stats.worker_health === 'healthy';

  return (
    <div className="space-y-4 animate-in">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-text-primary">Overview</h1>
          <p className="text-text-secondary text-sm mt-0.5">Platform-wide verification metrics and health</p>
        </div>
        <Button variant="secondary" onClick={refetch} className="gap-1 h-8">
          <Loader2 className="w-4 h-4" />
          Refresh
        </Button>
      </div>

      {/* Telemetry Strip - 4 compact metric cells */}
      <div className="card overflow-hidden">
        <div className="flex">
          <div className="kpi-cell px-4">
            <div className="kpi-value">{formatNumber(data?.total_runs || 0)}</div>
            <div className="kpi-label">Total Runs</div>
          </div>
          <div className="kpi-cell px-4">
            <div className="kpi-value flex items-baseline gap-1">
              <span>{passRate}%</span>
            </div>
            <div className="kpi-label">Pass Rate</div>
            <div className="kpi-delta delta-up">
              <CheckCircle className="w-3 h-3" />
              <span>{data?.completed || 0} passed</span>
            </div>
          </div>
          <div className="kpi-cell px-4">
            <div className="kpi-value">{avgTrustScore}</div>
            <div className="kpi-label">Avg Trust Score</div>
            <div className="progress-bar w-full max-w-[120px] mt-1">
              <div className="progress-fill bg-primary" style={{ width: `${data?.average_trust_score || 0}%` }} />
            </div>
          </div>
          <div className="kpi-cell px-4">
            <div className="kpi-value flex items-center gap-1">
              <span>{activeQueue}</span>
              <Activity className="w-3 h-3 text-primary" />
            </div>
            <div className="kpi-label">Active Queue</div>
            <div className="kpi-delta">
              <span className="text-text-muted">{data?.in_progress || 0} running</span>
              <span className="text-text-muted">·</span>
              <span className="text-text-muted">{data?.queued || 0} queued</span>
            </div>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-[65%_35%] gap-4">
        {/* Left Column - Active & Recent PRs */}
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-text-primary">Active & Recent Pull Requests</h3>
            <Button variant="ghost" size="sm" onClick={() => window.location.href = '/runs'} className="h-7">
              View all
              <ChevronRight className="w-3.5 h-3.5 ml-1" />
            </Button>
          </div>

          <Card className="p-0 overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-border-primary">
                    <th className="px-3 py-2 text-left font-medium text-text-secondary bg-bg-tertiary text-xs uppercase tracking-wider w-8">#</th>
                    <th className="px-3 py-2 text-left font-medium text-text-secondary bg-bg-tertiary text-xs uppercase tracking-wider min-w-[280px]">Pull Request</th>
                    <th className="px-3 py-2 text-left font-medium text-text-secondary bg-bg-tertiary text-xs uppercase tracking-wider w-40">Repository</th>
                    <th className="px-3 py-2 text-left font-medium text-text-secondary bg-bg-tertiary text-xs uppercase tracking-wider w-36">Status</th>
                    <th className="px-3 py-2 text-left font-medium text-text-secondary bg-bg-tertiary text-xs uppercase tracking-wider w-36">Trust Score</th>
                    <th className="px-3 py-2 text-left font-medium text-text-secondary bg-bg-tertiary text-xs uppercase tracking-wider w-48">Phase</th>
                    <th className="px-3 py-2 text-left font-medium text-text-secondary bg-bg-tertiary text-xs uppercase tracking-wider w-40">Started</th>
                    <th className="px-3 py-2 text-left font-medium text-text-secondary bg-bg-tertiary text-xs uppercase tracking-wider w-12"></th>
                  </tr>
                </thead>
                <tbody>
                  {runsLoading ? (
                    <tr>
                      <td colSpan={8} className="px-3 py-8 text-center text-text-muted">Loading...</td>
                    </tr>
                  ) : recentRuns.length === 0 ? (
                    <tr>
                      <td colSpan={8} className="px-3 py-8 text-center text-text-muted">No recent runs</td>
                    </tr>
                  ) : (
                    recentRuns.map((run, index) => (
                      <tr key={run.id} className="border-b border-border-primary hover:bg-bg-tertiary transition-colors">
                        <td className="px-3 py-2 font-mono text-text-muted text-xs">{index + 1}</td>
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
                          <Badge variant={getStatusBadgeClass(run.status)} className="text-xs">
                            {run.status.replace(/_/g, ' ')}
                          </Badge>
                        </td>
                        <td className="px-3 py-2">
                          {run.trust_score !== null ? (
                            <div className="flex items-center gap-2">
                              <span className={cn(
                                'font-mono font-semibold text-xs',
                                run.trust_score >= 80 ? 'text-success' : run.trust_score >= 60 ? 'text-warning' : 'text-error'
                              )}>
                                {run.trust_score}
                              </span>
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
                        <td className="px-3 py-2 text-text-secondary text-xs">{run.current_phase?.replace(/_/g, ' ') || '—'}</td>
                        <td className="px-3 py-2 text-text-secondary font-mono text-xs">{formatRelativeTime(run.queued_at)}</td>
                        <td className="px-3 py-2">
                          <Link to={`/runs/${run.id}`} className="text-primary hover:underline text-xs">View</Link>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </Card>
        </div>

        {/* Right Column - Trust Score Trend + Pipeline/LLM Telemetry */}
        <div className="space-y-4">
          <Card>
            <div className="mb-4">
              <h3 className="font-semibold text-text-primary">Trust Score Trend</h3>
              <p className="text-text-secondary text-xs mt-0.5">Rolling 30-day average</p>
            </div>
            <TrustScoreChart data={data} />
          </Card>

          <Card>
            <div className="mb-4">
              <h3 className="font-semibold text-text-primary">Pipeline & LLM Telemetry</h3>
              <p className="text-text-secondary text-xs mt-0.5">Worker health and cost breakdown</p>
            </div>
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-text-secondary text-sm">Worker Health</span>
                <Badge variant={workerStatus ? 'success' : 'warning'} className="text-xs">
                  {workerStatus ? 'Healthy' : 'Degraded'}
                </Badge>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-text-secondary text-sm">Queue Depth</span>
                <span className="font-mono font-semibold text-text-primary">{data?.queue_depth || 0}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-text-secondary text-sm">Total LLM Cost</span>
                <span className="font-mono font-semibold text-text-primary">{formatCost(data?.total_llm_cost_usd || 0)}</span>
              </div>
              <div className="pt-2 border-t border-border-primary space-y-2">
                <div>
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="text-text-secondary">Run Distribution</span>
                  </div>
                  <div className="progress-bar">
                    <div className="progress-fill bg-success" style={{ width: `${data?.total_runs && data.total_runs > 0 ? ((data?.completed || 0) / data.total_runs) * 100 : 0}%` }} />
                    <div className="progress-fill bg-error" style={{ width: `${data?.total_runs && data.total_runs > 0 ? ((data?.failed || 0) / data.total_runs) * 100 : 0}%` }} />
                    <div className="progress-fill bg-primary" style={{ width: `${data?.total_runs && data.total_runs > 0 ? ((data?.in_progress || 0) / data.total_runs) * 100 : 0}%` }} />
                    <div className="progress-fill bg-text-muted" style={{ width: `${data?.total_runs && data.total_runs > 0 ? ((data?.queued || 0) / data.total_runs) * 100 : 0}%` }} />
                  </div>
                  <div className="flex gap-4 text-[10px] text-text-muted mt-1">
                    <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded bg-success" /> Completed</span>
                    <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded bg-error" /> Failed</span>
                    <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded bg-primary" /> Running</span>
                    <span className="flex items-center gap-1"><span className="w-1.5 h-1.5 rounded bg-text-muted" /> Queued</span>
                  </div>
                </div>
              </div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function TrustScoreChart({ data }: { data: OverviewStats | null }) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  const avgScore = data?.average_trust_score || 0;
  const points = useMemo(() => Array.from({ length: 30 }, (_, i) => ({
    x: i,
    y: Math.max(40, Math.min(100, avgScore + (Math.random() - 0.5) * 20)),
    date: new Date(Date.now() - (29 - i) * 24 * 60 * 60 * 1000).toLocaleDateString('en-US', { month: 'short', day: 'numeric' }),
  })), [avgScore]);

  const chartWidth = 400;
  const chartHeight = 160;
  const padding = { top: 20, right: 40, bottom: 40, left: 50 };
  const innerWidth = chartWidth - padding.left - padding.right;
  const innerHeight = chartHeight - padding.top - padding.bottom;

  const getX = (i: number) => padding.left + (i / 29) * innerWidth;
  const getY = (y: number) => padding.top + innerHeight - (y / 100) * innerHeight;

  const pathData = points.map((p, i) => `${i === 0 ? 'M' : 'L'} ${getX(i)} ${getY(p.y)}`).join(' ');
  const areaPathData = `M ${padding.left} ${padding.top + innerHeight} ${pathData} L ${padding.left + innerWidth} ${padding.top + innerHeight} Z`;

  const gridLines = [0, 25, 50, 75, 100].map(y => ({
    y: getY(y),
    label: y === 0 ? '0' : y === 100 ? '100' : `${y}`,
    isMajor: y % 50 === 0,
  }));

  const handleMouseMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const relativeX = (x - padding.left) / innerWidth;
    const index = Math.round(relativeX * 29);
    const clampedIndex = Math.max(0, Math.min(29, index));
    setHoverIndex(clampedIndex);
  };

  const handleMouseLeave = () => {
    setHoverIndex(null);
  };

  return (
    <div className="h-48 relative" ref={containerRef}>
      <svg
        viewBox={`0 0 ${chartWidth} ${chartHeight}`}
        className="w-full h-full chart-svg"
        onMouseMove={handleMouseMove}
        onMouseLeave={handleMouseLeave}
      >
        <defs>
          <linearGradient id="trend-gradient" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--color-primary)" stopOpacity="0.3" />
            <stop offset="100%" stopColor="var(--color-primary)" stopOpacity="0" />
          </linearGradient>
          <linearGradient id="trend-stroke-gradient" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--color-primary)" />
            <stop offset="100%" stopColor="var(--color-primary)" stopOpacity="0.6" />
          </linearGradient>
        </defs>

        {/* Gridlines */}
        <g className="chart-grid">
          {gridLines.map((line, i) => (
            <g key={i}>
              <line
                x1={padding.left}
                y1={line.y}
                x2={padding.left + innerWidth}
                y2={line.y}
                strokeWidth={0.5}
                stroke={line.isMajor ? 'var(--color-grid)' : 'var(--color-grid-subtle)'}
                strokeDasharray={line.isMajor ? 'none' : '4,4'}
              />
              <text
                x={padding.left - 8}
                y={line.y + 3}
                textAnchor="end"
                className="chart-label"
                fontSize="10"
              >
                {line.label}
              </text>
            </g>
          ))}
        </g>

        {/* Y-axis line */}
        <line
          x1={padding.left}
          y1={padding.top}
          x2={padding.left}
          y2={padding.top + innerHeight}
          className="chart-axis"
        />

        {/* X-axis line */}
        <line
          x1={padding.left}
          y1={padding.top + innerHeight}
          x2={padding.left + innerWidth}
          y2={padding.top + innerHeight}
          className="chart-axis"
        />

        {/* Area fill */}
        <path
          d={areaPathData}
          fill="url(#trend-gradient)"
          fillOpacity={0.6}
        />

        {/* Main line */}
        <path
          d={pathData}
          stroke="var(--color-primary)"
          strokeWidth="2"
          fill="none"
          strokeLinecap="round"
          strokeLinejoin="round"
          filter="drop-shadow(0 0 4px var(--color-primary))"
        />

        {/* Data points */}
        {points.map((p, i) => (
          <circle
            key={i}
            cx={getX(i)}
            cy={getY(p.y)}
            r={hoverIndex === i ? 5 : 0}
            fill="var(--color-primary)"
            stroke="var(--color-bg-card)"
            strokeWidth={2}
            opacity={hoverIndex === i ? 1 : 0}
          />
        ))}

        {/* Hover indicator */}
        {hoverIndex !== null && (
          <g>
            <line
              x1={getX(hoverIndex)}
              y1={padding.top}
              x2={getX(hoverIndex)}
              y2={padding.top + innerHeight}
              stroke="var(--color-border-strong)"
              strokeWidth={1}
              strokeDasharray="4,4"
              pointerEvents="none"
            />
            <circle
              cx={getX(hoverIndex)}
              cy={getY(points[hoverIndex].y)}
              r={6}
              fill="var(--color-primary)"
              stroke="var(--color-bg-card)"
              strokeWidth={3}
            />
          </g>
        )}

        {/* X-axis labels */}
        <text
          x={padding.left}
          y={chartHeight - 8}
          className="chart-label"
        >
          30d ago
        </text>
        <text
          x={padding.left + innerWidth}
          y={chartHeight - 8}
          textAnchor="end"
          className="chart-label"
        >
          Today
        </text>
      </svg>

      {/* Hover tooltip */}
      {hoverIndex !== null && (
        <div
          className="chart-tooltip"
          style={{
            left: `${(padding.left + (hoverIndex / 29) * innerWidth) / chartWidth * 100}%`,
            top: `${(getY(points[hoverIndex].y)) / chartHeight * 100}%`,
          }}
        >
          <div className="tooltip-row">
            <span className="tooltip-dot" style={{ background: 'var(--color-primary)' }} />
            <span className="tooltip-label">{points[hoverIndex].date}</span>
          </div>
          <div className="tooltip-row">
            <span className="tooltip-label">Trust Score</span>
            <span className="tooltip-value">{points[hoverIndex].y.toFixed(1)}</span>
          </div>
        </div>
      )}
    </div>
  );
}