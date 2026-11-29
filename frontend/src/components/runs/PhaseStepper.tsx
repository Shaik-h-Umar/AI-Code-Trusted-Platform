import { Check, AlertCircle, Loader2, Clock } from 'lucide-react';
import { cn } from '@/utils/cn';
import { getPhaseBadgeClass } from '@/utils/format';
import { formatDuration } from '@/utils/format';
import { Badge } from '@/components/ui/Badge';
import type { PhaseStatus } from '@/types/api';

const PHASE_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  CLONING: () => <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" /></svg>,
  TRIAGING: () => <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2" /></svg>,
  STATIC_SCANNING: () => <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" /></svg>,
  GENERATING_TESTS: () => <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M10 20l4-16m4 4l4 4-4 4M6 16l-4-4 4-4" /></svg>,
  MUTATION_TESTING: () => <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M13 10V3L4 14h7v7l9-11h-7z" /></svg>,
  SANDBOX_EXECUTING: () => <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><rect x="2" y="3" width="20" height="14" rx="2" ry="2" /><path d="M8 21h8" /><path d="M12 17v4" /></svg>,
  SCORING: () => <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z" /></svg>,
  REPORTING: () => <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 17v-2m3 2v-4m3 4v-6m2 10H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" /></svg>,
};

const PHASE_LABELS: Record<string, string> = {
  CLONING: 'Clone',
  TRIAGING: 'Triage',
  STATIC_SCANNING: 'Static',
  GENERATING_TESTS: 'GenTest',
  MUTATION_TESTING: 'Mutate',
  SANDBOX_EXECUTING: 'Sandbox',
  SCORING: 'Score',
  REPORTING: 'Report',
};

interface PhaseStepperProps {
  phases: PhaseStatus[];
}

export function PhaseStepper({ phases }: PhaseStepperProps) {
  const phaseOrder = [
    'CLONING',
    'TRIAGING',
    'STATIC_SCANNING',
    'GENERATING_TESTS',
    'MUTATION_TESTING',
    'SANDBOX_EXECUTING',
    'SCORING',
    'REPORTING',
  ];

  const getPhaseStatus = (name: string): PhaseStatus | undefined =>
    phases.find(p => p.name === name);

  const getStepState = (name: string): 'completed' | 'active' | 'pending' | 'failed' => {
    const phase = getPhaseStatus(name);
    if (!phase) return 'pending';
    if (phase.status === 'COMPLETED') return 'completed';
    if (phase.status === 'IN_PROGRESS') return 'active';
    if (phase.status === 'FAILED') return 'failed';
    return 'pending';
  };

  return (
    <div className="w-full overflow-x-auto">
      <div className="flex items-center gap-0 min-w-max" style={{ minWidth: '100%' }}>
        {phaseOrder.map((phaseName, index) => {
          const state = getStepState(phaseName);
          const phase = getPhaseStatus(phaseName);
          const Icon = PHASE_ICONS[phaseName];
          const label = PHASE_LABELS[phaseName];
          const isLast = index === phaseOrder.length - 1;

          return (
            <div key={phaseName} className="flex flex-col items-center gap-1.5 relative flex-shrink-0" style={{ width: isLast ? 'auto' : 'calc(100% / 8)' }}>
              {/* Connector line */}
              {!isLast && (
                <div
                  className={cn(
                    'absolute top-5 left-[calc(50%+6px)] w-full h-0.5 z-0',
                    state === 'completed' ? 'bg-success' : state === 'active' ? 'bg-primary' : 'bg-border-primary'
                  )}
                  style={{ width: 'calc(100% - 12px)' }}
                />
              )}

              <div className="relative z-10 flex flex-col items-center gap-1.5">
                {/* Phase node */}
                <div className={cn(
                  'w-10 h-10 rounded-lg flex items-center justify-center transition-all duration-[var(--duration-normal)]',
                  state === 'completed' && 'bg-success text-white',
                  state === 'active' && 'bg-primary text-white animate-pulse ring-2 ring-primary ring-offset-2 ring-offset-bg-primary',
                  state === 'failed' && 'bg-error text-white',
                  state === 'pending' && 'bg-bg-tertiary text-text-muted border border-border-primary'
                )}>
                  {state === 'completed' && <Check className="w-5 h-5" />}
                  {state === 'active' && <Loader2 className="w-5 h-5 animate-spin" />}
                  {state === 'failed' && <AlertCircle className="w-5 h-5" />}
                  {state === 'pending' && Icon && <Icon />}
                </div>

                {/* Phase label */}
                <span className="text-[10px] font-medium text-text-primary whitespace-nowrap text-center px-1">
                  {label}
                </span>

                {/* Badge + Duration */}
                <div className="flex flex-col items-center gap-1">
                  <Badge variant={getPhaseBadgeClass(phase?.status || 'PENDING')} className="text-[10px]">
                    {phase?.status || 'PENDING'}
                  </Badge>
                  {phase && (phase.started_at || phase.duration_ms) && (
                    <div className="flex items-center gap-1 text-[10px] text-text-muted">
                      <Clock className="w-3 h-3" />
                      <span>{phase.duration_ms ? formatDuration(phase.duration_ms) : '—'}</span>
                    </div>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}