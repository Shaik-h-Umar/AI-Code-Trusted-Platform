import { cn } from '@/utils/cn';
import { Badge } from '@/components/ui/Badge';
import type { TrustScoreDimension, ConfidenceInterval } from '@/types/api';

const DIMENSION_LABELS: Record<string, string> = {
  E: 'Static Analysis',
  M: 'Dynamic Tests',
  S: 'Mutation Testing',
  C: 'Sandbox Probes',
  D: 'Dependencies',
};

const DIMENSION_COLORS: Record<string, string> = {
  E: 'bg-blue-500',
  M: 'bg-green-500',
  S: 'bg-purple-500',
  C: 'bg-orange-500',
  D: 'bg-cyan-500',
};

interface TrustScoreCardProps {
  trustScore: number | null;
  confidenceInterval: ConfidenceInterval | null;
  dimensions: TrustScoreDimension[];
}

export function TrustScoreCard({ trustScore, confidenceInterval, dimensions }: TrustScoreCardProps) {
  const score = trustScore ?? 0;
  const scoreColor = score >= 80 ? 'text-success' : score >= 60 ? 'text-warning' : 'text-error';

  return (
    <div className="card">
      <div className="flex items-start justify-between mb-6">
        <div>
          <h3 className="text-lg font-semibold text-text-primary">Trust Score</h3>
          <p className="text-sm text-text-secondary mt-1">Overall verification confidence</p>
        </div>
        <div className="text-right">
          <div className={cn('text-5xl font-bold', scoreColor)}>{score}</div>
          <div className="text-xs text-text-muted mt-1">/ 100</div>
        </div>
      </div>

      {confidenceInterval && confidenceInterval.lower !== null && confidenceInterval.upper !== null && (
        <div className="mb-6 p-4 bg-bg-tertiary rounded-lg">
          <div className="flex items-center justify-between text-sm">
            <span className="text-text-secondary">Confidence Interval</span>
            <span className="font-mono font-medium text-text-primary">
              {confidenceInterval.lower} – {confidenceInterval.upper} (±{confidenceInterval.margin})
            </span>
          </div>
          <div className="mt-2 h-2 bg-border-primary rounded-full overflow-hidden">
            <div
              className="h-full bg-accent-primary transition-all duration-500"
              style={{
                left: `${((confidenceInterval.lower || 0) / 100) * 100}%`,
                width: `${(((confidenceInterval.upper || 100) - (confidenceInterval.lower || 0)) / 100) * 100}%`,
              }}
            />
          </div>
        </div>
      )}

      <div className="space-y-3">
        {dimensions.map(dim => {
          const score = dim.score ?? 0;
          const coverage = dim.coverage ?? 0;
          const colorClass = DIMENSION_COLORS[dim.dimension] || 'bg-accent-primary';

          return (
            <div key={dim.dimension} className="space-y-2">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <div className={cn('w-2 h-2 rounded', colorClass)} />
                  <span className="text-sm font-medium text-text-primary">{DIMENSION_LABELS[dim.dimension]}</span>
                  {dim.state && <Badge variant="neutral" className="text-xs">{dim.state}</Badge>}
                </div>
                <span className={cn('font-mono font-semibold text-sm', score >= 80 ? 'text-success' : score >= 60 ? 'text-warning' : 'text-error')}>
                  {score > 0 ? score : '—'}
                </span>
              </div>
              <div className="h-2 bg-border-primary rounded-full overflow-hidden">
                <div
                  className="h-full transition-all duration-500"
                  style={{
                    width: `${coverage}%`,
                    background: `linear-gradient(90deg, ${colorClass.replace('500', '400')}, ${colorClass})`,
                  }}
                />
              </div>
              <div className="flex justify-between text-xs text-text-muted">
                <span>Coverage: {coverage.toFixed(1)}%</span>
                <span>Weight: {dim.dimension === 'E' ? '30%' : dim.dimension === 'M' ? '25%' : dim.dimension === 'S' ? '20%' : dim.dimension === 'C' ? '15%' : '10%'}</span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}