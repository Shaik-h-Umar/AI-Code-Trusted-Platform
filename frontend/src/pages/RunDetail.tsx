import { useParams, useNavigate } from 'react-router-dom';
import { useRun, useRerun } from '@/hooks/useApi';
import { PhaseStepper } from '@/components/runs/PhaseStepper';
import { TrustScoreCard } from '@/components/runs/TrustScoreCard';
import { FindingsPanel } from '@/components/findings/FindingsPanel';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Badge';
import { formatRelativeTime, formatDuration, formatCost, getStatusBadgeClass, truncateSha } from '@/utils/format';
import { cn } from '@/utils/cn';
import { ArrowLeft, AlertTriangle, XCircle, Loader2, Info } from 'lucide-react';
import type { RunDetail } from '@/types/api';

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
        <Loader2 className="w-8 h-8 animate-spin text-accent-primary" />
      </div>
    );
  }

  if (error || !run) {
    return (
      <div className="card text-center">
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
    <div className="space-y-6 animate-in">
      <div className="flex items-center gap-4">
        <Button variant="ghost" size="sm" onClick={() => navigate('/runs')}>
          <ArrowLeft className="w-4 h-4 mr-1" />
          Back
        </Button>
        <div className="flex-1">
          <div className="flex items-center gap-3 flex-wrap">
            <h1 className="text-2xl font-bold text-text-primary">Run Details</h1>
            <Badge variant={getStatusBadgeClass(run.status) as any}>
              {run.status.replace(/_/g, ' ')}
            </Badge>
            {run.conclusion && (
              <Badge variant={run.conclusion === 'SUCCESS' ? 'success' : 'error'}>
                Gate: {run.conclusion}
              </Badge>
            )}
            {run.trigger_type && (
              <Badge variant="info" className="text-xs">
                {run.trigger_type.replace(/_/g, ' ')}
              </Badge>
            )}
          </div>
          <p className="text-text-secondary mt-1">{run.repository} · PR #{run.pr_number} · {run.branch}</p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="secondary" onClick={() => navigator.clipboard.writeText(run.id)}>
            Copy Run ID
          </Button>
          {canRerun && (
            <Button
              variant="primary"
              onClick={handleRerun}
              disabled={rerunLoading}
              loading={rerunLoading}
            >
              <Loader2 className="w-4 h-4" />
              Re-run Verification
            </Button>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Pipeline Phases</CardTitle>
            </CardHeader>
            <CardContent>
              <PhaseStepper phases={run.phase_statuses} />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Trust Score Breakdown</CardTitle>
            </CardHeader>
            <CardContent>
              <TrustScoreCard
                trustScore={run.trust_score}
                confidenceInterval={run.confidence_interval}
                dimensions={run.dimension_scores}
              />
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Triaged Security Findings</CardTitle>
            </CardHeader>
            <CardContent>
              <FindingsPanel findings={run.findings} />
            </CardContent>
          </Card>

          {run.llm_breakdown.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle>LLM Usage Breakdown</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-border-primary">
                        <th className="px-4 py-3 text-left font-medium text-text-secondary">Purpose</th>
                        <th className="px-4 py-3 text-left font-medium text-text-secondary">Provider / Model</th>
                        <th className="px-4 py-3 text-right font-medium text-text-secondary">Calls</th>
                        <th className="px-4 py-3 text-right font-medium text-text-secondary">Tokens (In/Out)</th>
                        <th className="px-4 py-3 text-right font-medium text-text-secondary">Cost</th>
                        <th className="px-4 py-3 text-right font-medium text-text-secondary">Avg Latency</th>
                      </tr>
                    </thead>
                    <tbody>
                      {run.llm_breakdown.map((item, i) => (
                        <tr key={i} className="border-b border-border-primary">
                          <td className="px-4 py-3">{item.purpose}</td>
                          <td className="px-4 py-3 font-mono text-text-secondary">{item.provider} / {item.model}</td>
                          <td className="px-4 py-3 text-right font-mono">{item.calls}</td>
                          <td className="px-4 py-3 text-right font-mono text-text-secondary">{item.input_tokens.toLocaleString()} / {item.output_tokens.toLocaleString()}</td>
                          <td className="px-4 py-3 text-right font-mono font-medium">{formatCost(item.cost_usd)}</td>
                          <td className="px-4 py-3 text-right font-mono text-text-secondary">{item.avg_latency_ms ? `${item.avg_latency_ms}ms` : '—'}</td>
                        </tr>
                      ))}
                      <tr className="bg-bg-tertiary/50 font-medium">
                        <td className="px-4 py-3">Total</td>
                        <td className="px-4 py-3"></td>
                        <td className="px-4 py-3 text-right font-mono">{run.total_llm_calls}</td>
                        <td className="px-4 py-3 text-right"></td>
                        <td className="px-4 py-3 text-right font-mono font-medium">{formatCost(run.total_llm_cost_usd)}</td>
                        <td className="px-4 py-3 text-right"></td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </CardContent>
            </Card>
          )}
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Run Metadata</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <MetadataRow label="Run ID" value={run.id} copyable />
              <MetadataRow label="Repository" value={run.repository} />
              <MetadataRow label="PR" value={`#${run.pr_number} - ${run.pr_title}`} />
              <MetadataRow label="Branch" value={run.branch} />
              <MetadataRow label="Commit" value={truncateSha(run.commit_sha, 40)} copyable />
              <MetadataRow label="Base SHA" value={truncateSha(run.base_sha, 40)} copyable />
              <MetadataRow label="Trigger" value={run.trigger_type.replace(/_/g, ' ')} />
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
            </CardContent>
          </Card>

          {run.error_detail && (
            <Card className="border-error/30">
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-error">
                  <AlertTriangle className="w-5 h-5" />
                  Error Details
                </CardTitle>
              </CardHeader>
              <CardContent>
                <pre className="bg-bg-tertiary border border-border-secondary rounded-lg p-3 text-sm text-text-secondary overflow-x-auto">
                  {run.error_detail}
                </pre>
              </CardContent>
            </Card>
          )}

          <Card>
            <CardHeader>
              <CardTitle>Finding Summary</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              <FindingStat label="Verified" value={run.verified_count} color="text-error" icon={AlertTriangle} />
              <FindingStat label="High" value={run.high_count} color="text-error" icon={AlertTriangle} />
              <FindingStat label="Medium" value={run.medium_count} color="text-warning" icon={AlertTriangle} />
              <FindingStat label="Low" value={run.low_count} color="text-info" icon={Info} />
              <div className="pt-2 border-t border-border-primary">
                <FindingStat label="Total Findings" value={run.findings.length} color="text-text-primary" icon={Info} />
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}

function MetadataRow({ label, value, copyable }: { label: string; value: string; copyable?: boolean }) {
  return (
    <div className="flex items-center justify-between py-2 border-b border-border-primary/50 last:border-0">
      <span className="text-sm text-text-secondary">{label}</span>
      <div className="flex items-center gap-2">
        <code className="font-mono text-sm text-text-primary bg-bg-tertiary px-2 py-1 rounded break-all max-w-[200px]">
          {value}
        </code>
        {copyable && (
          <button
            onClick={() => navigator.clipboard.writeText(value)}
            className="p-1 text-text-muted hover:text-text-primary transition-colors"
            title="Copy"
          >
            <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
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
    <div className="flex items-center gap-3">
      <div className={cn('p-2 rounded-lg', `${color}/10`)}><Icon className={cn('w-4 h-4', color)} /></div>
      <div>
        <p className="text-xs text-text-secondary">{label}</p>
        <p className={cn('font-semibold text-sm', color)}>{value}</p>
      </div>
    </div>
  );
}