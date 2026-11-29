import { useParams, useNavigate } from 'react-router-dom';
import { useRun, useRerun } from '@/hooks/useApi';
import { PhaseStepper } from '@/components/runs/PhaseStepper';
import { TrustScoreCard } from '@/components/runs/TrustScoreCard';
import { FindingsPanel } from '@/components/findings/FindingsPanel';
import { Card } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Badge';
import { formatRelativeTime, formatDuration, formatCost, getStatusBadgeClass, truncateSha } from '@/utils/format';
import { cn } from '@/utils/cn';
import { ArrowLeft, AlertTriangle, XCircle, Loader2, Info, GitBranch, Zap, Shield, FileCode } from 'lucide-react';

export function RunDetail() {
  const { runId } = useParams<{ runId: string }>();
  const navigate = useNavigate();
  const { data: run, loading, error, refetch } = useRun(runId || null);
  const { rerun, loading: rerunLoading } = useRerun();

  const handleRerun = async () => {
    if (!runId) return;
    try {
      await rerun(runId);
      refetch();
    } catch (e) {
      console.error('Rerun failed:', e);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-primary" />
      </div>
    );
  }

  if (error || !run) {
    return (
      <div className="card p-6 text-center">
        <XCircle className="w-12 h-12 text-error mx-auto mb-4" />
        <h3 className="text-lg font-semibold text-text-primary mb-2">Run not found</h3>
        <p className="text-text-secondary mb-4">{error?.message || 'Unknown error'}</p>
        <Button onClick={() => navigate('/runs')}>Back to Runs</Button>
      </div>
    );
  }

  const isTerminal = ['COMPLETED', 'PARTIAL_COMPLETED', 'FAILED', 'TIMED_OUT', 'CANCELLED'].includes(run.status);
  const canRerun = isTerminal;

  return (
    <div className="space-y-4 animate-in">
      {/* Header Strip */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Button variant="ghost" size="sm" onClick={() => navigate('/runs')} className="h-8">
            <ArrowLeft className="w-4 h-4 mr-1" />
            Back
          </Button>
          <div>
            <h1 className="text-xl font-semibold text-text-primary">Run Details</h1>
            <p className="text-text-secondary text-sm mt-0.5">
              {run.repository} · PR #{run.pr_number} · {run.branch}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={getStatusBadgeClass(run.status)} className="text-xs">
            {run.status.replace(/_/g, ' ')}
          </Badge>
          {run.conclusion && (
            <Badge variant={run.conclusion === 'SUCCESS' ? 'success' : 'error'} className="text-xs">
              Gate: {run.conclusion}
            </Badge>
          )}
          {run.trigger_type && (
            <Badge variant="info" className="text-xs">
              {run.trigger_type.replace(/_/g, ' ')}
            </Badge>
          )}
          <Button variant="secondary" size="sm" onClick={() => navigator.clipboard.writeText(run.id)} className="h-8">
            Copy Run ID
          </Button>
          {canRerun && (
            <Button
              variant="primary"
              onClick={handleRerun}
              disabled={rerunLoading}
              loading={rerunLoading}
              className="h-8"
            >
              <Loader2 className="w-4 h-4" />
              Re-run Verification
            </Button>
          )}
        </div>
      </div>

      {/* PR Metadata Strip */}
      <div className="card p-3">
        <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-6 gap-3 text-sm">
          <div className="flex items-center gap-2">
            <GitBranch className="w-4 h-4 text-text-muted" />
            <div>
              <span className="text-text-muted text-xs">Repository</span>
              <div className="font-medium text-text-primary truncate">{run.repository}</div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Zap className="w-4 h-4 text-text-muted" />
            <div>
              <span className="text-text-muted text-xs">PR</span>
              <div className="font-medium text-text-primary">#{run.pr_number}</div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <GitBranch className="w-4 h-4 text-text-muted" />
            <div>
              <span className="text-text-muted text-xs">Branch</span>
              <div className="font-mono text-xs text-text-primary">{run.branch}</div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <FileCode className="w-4 h-4 text-text-muted" />
            <div>
              <span className="text-text-muted text-xs">Head SHA</span>
              <div className="font-mono text-xs text-text-primary truncate max-w-[160px]">{truncateSha(run.commit_sha, 40)}</div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Shield className="w-4 h-4 text-text-muted" />
            <div>
              <span className="text-text-muted text-xs">Base SHA</span>
              <div className="font-mono text-xs text-text-primary truncate max-w-[160px]">{truncateSha(run.base_sha, 40)}</div>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className={cn('w-2 h-2 rounded-full', run.conclusion === 'SUCCESS' ? 'bg-success' : run.conclusion === 'FAILURE' ? 'bg-error' : 'bg-text-muted')} />
            <div>
              <span className="text-text-muted text-xs">Gate Verdict</span>
              <div className={cn('font-medium', run.conclusion === 'SUCCESS' ? 'text-success' : run.conclusion === 'FAILURE' ? 'text-error' : 'text-text-secondary')}>
                {run.conclusion || 'Pending'}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Main Content Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-[65%_35%] gap-4">
        {/* Left Column - Pipeline + Trust Score + Findings */}
        <div className="space-y-4">
          {/* Horizontal Pipeline Bar */}
          <Card>
            <div className="p-3 border-b border-border-primary">
              <h3 className="font-semibold text-text-primary">Pipeline Phases</h3>
            </div>
            <div className="p-3">
              <PhaseStepper phases={run.phase_statuses} />
            </div>
          </Card>

          {/* Trust Score + Dimension Breakdown */}
          <Card>
            <div className="p-3 border-b border-border-primary">
              <h3 className="font-semibold text-text-primary">Trust Score Breakdown</h3>
            </div>
            <div className="p-3">
              <TrustScoreCard
                trustScore={run.trust_score}
                confidenceInterval={run.confidence_interval}
                dimensions={run.dimension_scores}
              />
            </div>
          </Card>

          {/* Findings Panel */}
          <Card>
            <div className="p-3 border-b border-border-primary">
              <h3 className="font-semibold text-text-primary">Triaged Security Findings</h3>
            </div>
            <div className="p-3">
              <FindingsPanel findings={run.findings} />
            </div>
          </Card>

          {/* LLM Usage Breakdown */}
          {run.llm_breakdown.length > 0 && (
            <Card>
              <div className="p-3 border-b border-border-primary">
                <h3 className="font-semibold text-text-primary">LLM Usage Breakdown</h3>
              </div>
              <div className="p-3 overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border-primary">
                      <th className="px-2 py-1.5 text-left font-medium text-text-secondary text-xs uppercase tracking-wider">Purpose</th>
                      <th className="px-2 py-1.5 text-left font-medium text-text-secondary text-xs uppercase tracking-wider">Provider / Model</th>
                      <th className="px-2 py-1.5 text-right font-medium text-text-secondary text-xs uppercase tracking-wider">Calls</th>
                      <th className="px-2 py-1.5 text-right font-medium text-text-secondary text-xs uppercase tracking-wider">Tokens (In/Out)</th>
                      <th className="px-2 py-1.5 text-right font-medium text-text-secondary text-xs uppercase tracking-wider">Cost</th>
                      <th className="px-2 py-1.5 text-right font-medium text-text-secondary text-xs uppercase tracking-wider">Avg Latency</th>
                    </tr>
                  </thead>
                  <tbody>
                    {run.llm_breakdown.map((item, i) => (
                      <tr key={i} className="border-b border-border-primary hover:bg-bg-tertiary">
                        <td className="px-2 py-1.5">{item.purpose}</td>
                        <td className="px-2 py-1.5 font-mono text-text-secondary text-xs">{item.provider} / {item.model}</td>
                        <td className="px-2 py-1.5 text-right font-mono text-xs">{item.calls}</td>
                        <td className="px-2 py-1.5 text-right font-mono text-text-secondary text-xs">{item.input_tokens.toLocaleString()} / {item.output_tokens.toLocaleString()}</td>
                        <td className="px-2 py-1.5 text-right font-mono font-medium text-xs">{formatCost(item.cost_usd)}</td>
                        <td className="px-2 py-1.5 text-right font-mono text-text-secondary text-xs">{item.avg_latency_ms ? `${item.avg_latency_ms}ms` : '—'}</td>
                      </tr>
                    ))}
                    <tr className="bg-bg-tertiary/50 font-medium">
                      <td className="px-2 py-1.5">Total</td>
                      <td className="px-2 py-1.5"></td>
                      <td className="px-2 py-1.5 text-right font-mono text-xs">{run.total_llm_calls}</td>
                      <td className="px-2 py-1.5 text-right"></td>
                      <td className="px-2 py-1.5 text-right font-mono font-medium text-xs">{formatCost(run.total_llm_cost_usd)}</td>
                      <td className="px-2 py-1.5 text-right"></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </div>

        {/* Right Column - Metadata + Finding Summary + Error Details */}
        <div className="space-y-4">
          <Card>
            <div className="p-3 border-b border-border-primary">
              <h3 className="font-semibold text-text-primary">Run Metadata</h3>
            </div>
            <div className="p-3 space-y-2">
              <MetadataRow label="Run ID" value={run.id} copyable />
              <MetadataRow label="Attempt" value={`${run.attempt} / ${run.max_attempts}`} />
              <MetadataRow label="Engine Version" value={run.engine_version} />
              <MetadataRow label="Rubric Version" value={run.rubric_version} />
              <MetadataRow label="Scoring Version" value={run.scoring_version} />
              {run.sandbox_image_digest && (
                <MetadataRow label="Sandbox Image" value={truncateSha(run.sandbox_image_digest, 40)} copyable />
              )}
              <MetadataRow label="Queued" value={formatRelativeTime(run.queued_at)} />
              <MetadataRow label="Started" value={run.started_at ? formatRelativeTime(run.started_at) : '—'} />
              <MetadataRow label="Finished" value={run.finished_at ? formatRelativeTime(run.finished_at) : '—'} />
              <MetadataRow label="Duration" value={run.duration_ms ? formatDuration(run.duration_ms) : '—'} />
              {run.gate_threshold && (
                <MetadataRow label="Gate Threshold" value={`${run.gate_threshold}`} />
              )}
              {run.gate_value !== null && (
                <MetadataRow label="Gate Value" value={run.gate_value.toString()} />
              )}
            </div>
          </Card>

          {run.error_detail && (
            <Card className="border-error/30">
              <div className="p-3 border-b border-border-primary">
                <h3 className="font-semibold text-error flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4" />
                  Error Details
                </h3>
              </div>
              <div className="p-3">
                <pre className="bg-bg-tertiary border border-border-primary rounded-md p-3 text-xs text-text-secondary overflow-x-auto max-h-48">
                  {run.error_detail}
                </pre>
              </div>
            </Card>
          )}

          <Card>
            <div className="p-3 border-b border-border-primary">
              <h3 className="font-semibold text-text-primary">Finding Summary</h3>
            </div>
            <div className="p-3 space-y-2">
              <FindingStat label="Verified" value={run.verified_count} color="text-error" icon={AlertTriangle} />
              <FindingStat label="High" value={run.high_count} color="text-error" icon={AlertTriangle} />
              <FindingStat label="Medium" value={run.medium_count} color="text-warning" icon={AlertTriangle} />
              <FindingStat label="Low" value={run.low_count} color="text-info" icon={Info} />
              <div className="pt-2 border-t border-border-primary">
                <FindingStat label="Total Findings" value={run.findings.length} color="text-text-primary" icon={Info} />
              </div>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

function MetadataRow({ label, value, copyable }: { label: string; value: string; copyable?: boolean }) {
  return (
    <div className="flex items-center justify-between py-1.5 border-b border-border-primary/30 last:border-0">
      <span className="text-xs text-text-secondary">{label}</span>
      <div className="flex items-center gap-2">
        <code className="font-mono text-xs text-text-primary bg-bg-tertiary px-2 py-0.5 rounded-md break-all max-w-[180px]">
          {value}
        </code>
        {copyable && (
          <button
            onClick={() => navigator.clipboard.writeText(value)}
            className="p-1 text-text-muted hover:text-text-primary transition-colors duration-[var(--duration-fast)]"
            title="Copy"
          >
            <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 5H6a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2v-1M8 5a2 2 0 002 2h2a2 2 0 002-2M8 5a2 2 0 012-2h2a2 2 0 012 2m0 0h2a2 2 0 012 2v3m2 4H10m0 0l3-3m-3 3l3 3" />
            </svg>
          </button>
        )}
      </div>
    </div>
  );
}

function FindingStat({ label, value, color, icon: Icon }: { label: string; value: number; color: string; icon: React.ComponentType<{ className?: string }> }) {
  return (
    <div className="flex items-center gap-2">
      <div className={cn('p-1.5 rounded-md', `${color}/10`)}><Icon className={cn('w-3.5 h-3.5', color)} /></div>
      <div>
        <p className="text-[10px] text-text-secondary uppercase tracking-wider">{label}</p>
        <p className={cn('font-semibold text-sm', color)}>{value}</p>
      </div>
    </div>
  );
}