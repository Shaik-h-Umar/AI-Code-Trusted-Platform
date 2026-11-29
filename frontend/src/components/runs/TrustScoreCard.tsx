import { cn } from '@/utils/cn';
import { Badge } from '@/components/ui/Badge';
import type { TrustScoreDimension, ConfidenceInterval } from '@/types/api';

const DIMENSION_LABELS: Record<string, string> = {
  E: 'Exploitability',
  M: 'Mutation',
  S: 'Static',
  C: 'Coverage',
  D: 'Dynamic',
};

const DIMENSION_WEIGHTS: Record<string, string> = {
  E: '30%',
  M: '20%',
  S: '25%',
  C: '15%',
  D: '10%',
};

const DIMENSION_COLORS: Record<string, string> = {
  E: 'var(--color-error)',
  M: 'var(--color-warning)',
  S: 'var(--color-primary)',
  C: 'var(--color-success)',
  D: 'var(--color-info)',
};

interface TrustScoreCardProps {
  trustScore: number | null;
  confidenceInterval: ConfidenceInterval | null;
  dimensions: TrustScoreDimension[];
}

export function TrustScoreCard({ trustScore, confidenceInterval, dimensions }: TrustScoreCardProps) {
  const score = trustScore ?? 0;
  const scoreColor = score >= 80 ? 'text-success' : score >= 60 ? 'text-warning' : 'text-error';
  const scoreBg = score >= 80 ? 'var(--color-success)' : score >= 60 ? 'var(--color-warning)' : 'var(--color-error)';

  return (
    <div className="space-y-4">
      {/* Trust Score Gauge */}
      <div className="flex flex-col items-center gap-3 text-center">
        <div className="gauge relative" style={{ width: 120, height: 120 }}>
          <svg viewBox="0 0 120 120" className="w-full h-full transform -rotate-90">
            <circle
              cx="60"
              cy="60"
              r="50"
              fill="none"
              stroke="var(--color-border-primary)"
              strokeWidth="8"
            />
            <circle
              className="gauge-ring"
              cx="60"
              cy="60"
              r="50"
              fill="none"
              stroke={scoreBg}
              strokeWidth="8"
              strokeLinecap="round"
              strokeDasharray={314}
              strokeDashoffset={314 * (1 - score / 100)}
              style={{ filter: 'drop-shadow(0 0 8px ' + scoreBg + ')' }}
            />
          </svg>
          <div className="absolute inset-0 flex flex-col items-center justify-center">
            <span className={cn('text-3xl font-bold tabular-nums', scoreColor)}>{score}</span>
            <span className="text-xs text-text-muted">/ 100</span>
          </div>
        </div>

        <div className="flex items-center justify-center gap-3 text-xs text-text-secondary">
          {confidenceInterval && confidenceInterval.lower !== null && confidenceInterval.upper !== null && (
            <span className="font-mono">CI: {confidenceInterval.lower} – {confidenceInterval.upper} (±{confidenceInterval.margin})</span>
          )}
        </div>
      </div>

      {/* Confidence Interval Bar */}
      {confidenceInterval && confidenceInterval.lower !== null && confidenceInterval.upper !== null && (
        <div className="pt-2">
          <div className="flex items-center justify-between text-xs mb-1">
            <span className="text-text-secondary">Confidence Interval</span>
            <span className="font-mono font-medium text-text-primary">
              {confidenceInterval.lower} – {confidenceInterval.upper} (±{confidenceInterval.margin})
            </span>
          </div>
          <div className="progress-bar">
            <div
              className="progress-fill bg-primary"
              style={{
                left: `${((confidenceInterval.lower || 0) / 100) * 100}%`,
                width: `${(((confidenceInterval.upper || 100) - (confidenceInterval.lower || 0)) / 100) * 100}%`,
              }}
            />
          </div>
        </div>
      )}

      {/* Dimension Bars */}
      <div className="space-y-2.5 pt-2 border-t border-border-primary">
        {dimensions.map(dim => {
          const dimScore = dim.score ?? 0;
          const coverage = dim.coverage ?? 0;
          const color = DIMENSION_COLORS[dim.dimension] || 'var(--color-primary)';

          return (
            <div key={dim.dimension} className="space-y-1.5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <div className="w-2 h-2 rounded" style={{ background: color }} />
                  <span className="text-sm font-medium text-text-primary">{DIMENSION_LABELS[dim.dimension]}</span>
                  {dim.state && <Badge variant="neutral" className="text-[10px]">{dim.state}</Badge>}
                </div>
                <span className={cn('font-mono font-semibold text-xs', dimScore >= 80 ? 'text-success' : dimScore >= 60 ? 'text-warning' : 'text-error')}>
                  {dimScore > 0 ? dimScore : '—'}
                </span>
              </div>
              <div className="progress-bar">
                <div
                  className="progress-fill"
                  style={{
                    width: `${coverage}%`,
                    background: color,
                  }}
                />
              </div>
              <div className="flex justify-between text-[10px] text-text-muted">
                <span>Coverage: {coverage.toFixed(1)}%</span>
                <span>Weight: {DIMENSION_WEIGHTS[dim.dimension] || '—'}</span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}