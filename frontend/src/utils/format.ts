export function formatDate(dateString: string | null | undefined): string {
  if (!dateString) return '—';
  const date = new Date(dateString);
  return date.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatRelativeTime(dateString: string | null | undefined): string {
  if (!dateString) return '—';
  const date = new Date(dateString);
  const now = new Date();
  const diffMs = now.getTime() - date.getTime();
  const diffSecs = Math.floor(diffMs / 1000);
  const diffMins = Math.floor(diffSecs / 60);
  const diffHours = Math.floor(diffMins / 60);
  const diffDays = Math.floor(diffHours / 24);

  if (diffSecs < 60) return 'just now';
  if (diffMins < 60) return `${diffMins}m ago`;
  if (diffHours < 24) return `${diffHours}h ago`;
  if (diffDays < 7) return `${diffDays}d ago`;
  return formatDate(dateString);
}

export function formatDuration(ms: number | null | undefined): string {
  if (!ms) return '—';
  if (ms < 1000) return `${ms}ms`;
  const secs = Math.floor(ms / 1000);
  if (secs < 60) return `${secs}s`;
  const mins = Math.floor(secs / 60);
  const remSecs = secs % 60;
  if (mins < 60) return `${mins}m ${remSecs}s`;
  const hours = Math.floor(mins / 60);
  const remMins = mins % 60;
  return `${hours}h ${remMins}m`;
}

export function formatCost(cost: number): string {
  if (cost < 0.01) return `$${cost.toFixed(4)}`;
  if (cost < 1) return `$${cost.toFixed(2)}`;
  return `$${cost.toFixed(2)}`;
}

export function formatNumber(num: number): string {
  if (num >= 1_000_000) return `${(num / 1_000_000).toFixed(1)}M`;
  if (num >= 1_000) return `${(num / 1_000).toFixed(1)}K`;
  return num.toString();
}

export function truncateSha(sha: string, length = 12): string {
  if (sha.length <= length) return sha;
  return `${sha.slice(0, length)}...`;
}

export type BadgeVariant = 'default' | 'success' | 'warning' | 'error' | 'critical' | 'info' | 'neutral';

export function getStatusBadgeClass(status: string): BadgeVariant {
  const statusMap: Record<string, BadgeVariant> = {
    QUEUED: 'info',
    CLONING: 'info',
    TRIAGING: 'info',
    STATIC_SCANNING: 'info',
    GENERATING_TESTS: 'info',
    MUTATION_TESTING: 'info',
    SANDBOX_EXECUTING: 'info',
    SCORING: 'info',
    REPORTING: 'info',
    COMPLETED: 'success',
    PARTIAL_COMPLETED: 'warning',
    FAILED: 'error',
    TIMED_OUT: 'error',
    CANCELLED: 'neutral',
  };
  return statusMap[status] || 'neutral';
}

export function getSeverityBadgeClass(severity: string): BadgeVariant {
  const severityMap: Record<string, BadgeVariant> = {
    CRITICAL: 'critical',
    HIGH: 'error',
    MEDIUM: 'warning',
    LOW: 'info',
    INFO: 'neutral',
  };
  return severityMap[severity] || 'neutral';
}

export function getVerdictBadgeClass(verdict: string | null): BadgeVariant {
  if (!verdict) return 'neutral';
  const verdictMap: Record<string, BadgeVariant> = {
    TRUE_POSITIVE: 'error',
    FALSE_POSITIVE: 'success',
    UNCERTAIN: 'warning',
  };
  return verdictMap[verdict] || 'neutral';
}

export type PhaseBadgeVariant = 'phase-badge-pending' | 'phase-badge-active' | 'phase-badge-completed' | 'phase-badge-failed' | 'phase-badge-skipped';

export function getPhaseBadgeClass(status: string): BadgeVariant {
  const phaseMap: Record<string, BadgeVariant> = {
    PENDING: 'neutral',
    IN_PROGRESS: 'info',
    COMPLETED: 'success',
    FAILED: 'error',
    SKIPPED: 'warning',
  };
  return phaseMap[status] || 'neutral';
}