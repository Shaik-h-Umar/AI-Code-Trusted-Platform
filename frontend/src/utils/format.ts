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

export function getStatusBadgeClass(status: string): string {
  const statusMap: Record<string, string> = {
    QUEUED: 'badge-info',
    CLONING: 'badge-info',
    TRIAGING: 'badge-info',
    STATIC_SCANNING: 'badge-info',
    GENERATING_TESTS: 'badge-info',
    MUTATION_TESTING: 'badge-info',
    SANDBOX_EXECUTING: 'badge-info',
    SCORING: 'badge-info',
    REPORTING: 'badge-info',
    COMPLETED: 'badge-success',
    PARTIAL_COMPLETED: 'badge-warning',
    FAILED: 'badge-error',
    TIMED_OUT: 'badge-error',
    CANCELLED: 'badge-neutral',
  };
  return statusMap[status] || 'badge-neutral';
}

export function getSeverityBadgeClass(severity: string): string {
  const severityMap: Record<string, string> = {
    CRITICAL: 'badge-critical',
    HIGH: 'badge-error',
    MEDIUM: 'badge-warning',
    LOW: 'badge-info',
    INFO: 'badge-neutral',
  };
  return severityMap[severity] || 'badge-neutral';
}

export function getVerdictBadgeClass(verdict: string | null): string {
  if (!verdict) return 'badge-neutral';
  const verdictMap: Record<string, string> = {
    TRUE_POSITIVE: 'badge-error',
    FALSE_POSITIVE: 'badge-success',
    UNCERTAIN: 'badge-warning',
  };
  return verdictMap[verdict] || 'badge-neutral';
}

export function getPhaseBadgeClass(status: string): string {
  const phaseMap: Record<string, string> = {
    PENDING: 'phase-badge-pending',
    IN_PROGRESS: 'phase-badge-active',
    COMPLETED: 'phase-badge-completed',
    FAILED: 'phase-badge-failed',
    SKIPPED: 'phase-badge-skipped',
  };
  return phaseMap[status] || 'phase-badge-pending';
}