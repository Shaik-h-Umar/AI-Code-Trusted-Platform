import { useState, useMemo } from 'react';
import { Filter, ChevronDown, AlertTriangle, Shield, Search, X, FileCode } from 'lucide-react';
import { cn } from '@/utils/cn';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { Select } from '@/components/ui/Select';
import { getSeverityBadgeClass, getVerdictBadgeClass } from '@/utils/format';
import type { FindingSummary, Severity, Verdict } from '@/types/api';

interface FindingsPanelProps {
  findings: FindingSummary[];
}

const SEVERITY_OPTIONS = [
  { value: '', label: 'All Severities' },
  { value: 'CRITICAL', label: 'Critical' },
  { value: 'HIGH', label: 'High' },
  { value: 'MEDIUM', label: 'Medium' },
  { value: 'LOW', label: 'Low' },
  { value: 'INFO', label: 'Info' },
];

const VERDICT_OPTIONS = [
  { value: '', label: 'All Verdicts' },
  { value: 'TRUE_POSITIVE', label: 'True Positive' },
  { value: 'FALSE_POSITIVE', label: 'False Positive' },
  { value: 'UNCERTAIN', label: 'Uncertain' },
  { value: 'NONE', label: 'No Verdict' },
];

export function FindingsPanel({ findings }: FindingsPanelProps) {
  const [severityFilter, setSeverityFilter] = useState<Severity | ''>('');
  const [verdictFilter, setVerdictFilter] = useState<Verdict | 'NONE' | ''>('');
  const [searchQuery, setSearchQuery] = useState('');
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const filteredFindings = useMemo(() => {
    return findings.filter(f => {
      if (severityFilter && f.severity !== severityFilter) return false;
      if (verdictFilter) {
        if (verdictFilter === 'NONE' && f.llm_verdict) return false;
        if (verdictFilter !== 'NONE' && f.llm_verdict !== verdictFilter) return false;
      }
      if (searchQuery) {
        const query = searchQuery.toLowerCase();
        return (
          f.title.toLowerCase().includes(query) ||
          f.file_path.toLowerCase().includes(query) ||
          f.cwe_ids.some(cwe => cwe.toLowerCase().includes(query)) ||
          (f.llm_rationale || '').toLowerCase().includes(query)
        );
      }
      return true;
    });
  }, [findings, severityFilter, verdictFilter, searchQuery]);

  const severityCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    findings.forEach(f => { counts[f.severity] = (counts[f.severity] || 0) + 1; });
    return counts;
  }, [findings]);

  const toggleExpand = (id: string) => {
    setExpandedId(prev => prev === id ? null : id);
  };

  return (
    <div className="space-y-3">
      {/* Filter Bar */}
      <div className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1 min-w-0">
          <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-text-muted" />
          <Input
            placeholder="Search findings by title, file, CWE, rationale..."
            value={searchQuery}
            onChange={e => setSearchQuery(e.target.value)}
            className="pl-9 h-8"
          />
        </div>
        <Select
          options={SEVERITY_OPTIONS}
          value={severityFilter}
          onChange={e => setSeverityFilter(e.target.value as Severity | '')}
          className="w-[140px] h-8"
        />
        <Select
          options={VERDICT_OPTIONS}
          value={verdictFilter}
          onChange={e => setVerdictFilter(e.target.value as Verdict | 'NONE' | '')}
          className="w-[140px] h-8"
        />
        {(severityFilter || verdictFilter || searchQuery) && (
          <Button variant="ghost" size="sm" onClick={() => { setSeverityFilter(''); setVerdictFilter(''); setSearchQuery(''); }} className="h-8">
            <X className="w-3.5 h-3.5 mr-1" />
            Clear
          </Button>
        )}
      </div>

      {/* Severity Summary */}
      <div className="flex flex-wrap gap-1.5">
        {(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO'] as Severity[]).map(sev => (
          <Badge key={sev} variant={getSeverityBadgeClass(sev)} className="gap-1 text-xs">
            {sev}
            <span className="font-mono tabular-nums">{severityCounts[sev] || 0}</span>
          </Badge>
        ))}
      </div>

      {/* Findings List */}
      {filteredFindings.length === 0 ? (
        <div className="text-center py-8 text-text-muted">
          <Filter className="w-10 h-10 mx-auto mb-3 opacity-30" />
          <p className="text-sm">No findings match your filters</p>
        </div>
      ) : (
        <div className="space-y-2">
          {filteredFindings.map(finding => (
            <FindingCard
              key={finding.id}
              finding={finding}
              expanded={expandedId === finding.id}
              onToggle={() => toggleExpand(finding.id)}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function FindingCard({ finding, expanded, onToggle }: { finding: FindingSummary; expanded: boolean; onToggle: () => void }) {
  const severityColors: Record<string, string> = {
    CRITICAL: 'var(--color-error)',
    HIGH: 'var(--color-error)',
    MEDIUM: 'var(--color-warning)',
    LOW: 'var(--color-info)',
    INFO: 'var(--color-primary)',
  };

  return (
    <div className="finding-card border-l-3" style={{ borderLeftColor: severityColors[finding.severity] || 'var(--color-primary)' }}>
      <button
        onClick={onToggle}
        className="w-full flex items-start gap-3 p-0 hover:bg-bg-tertiary transition-colors duration-[var(--duration-fast)] text-left"
      >
        <div className="flex-1 min-w-0 py-2">
          {/* Header row */}
          <div className="finding-header">
            <Badge variant={getSeverityBadgeClass(finding.severity)} className="flex-shrink-0">
              {finding.severity}
            </Badge>
            {finding.llm_verdict && (
              <Badge variant={getVerdictBadgeClass(finding.llm_verdict)} className="flex-shrink-0">
                {finding.llm_verdict.replace(/_/g, ' ')}
              </Badge>
            )}
            <Badge variant="info" className="flex-shrink-0 text-[10px]">
              {finding.category}
            </Badge>
            <span className="text-[10px] text-text-muted font-mono ml-auto">
              {finding.cwe_ids.join(', ')}
            </span>
          </div>

          {/* Title */}
          <h4 className="font-medium text-text-primary mb-1">{finding.title}</h4>

          {/* Description */}
          <p className="text-sm text-text-secondary line-clamp-2 mb-2">{finding.description}</p>

          {/* Meta row */}
          <div className="finding-meta">
            <span className="finding-code">{finding.file_path}:{finding.line_start}-{finding.line_end}</span>
            <span>Impact: {finding.score_impact > 0 ? '+' : ''}{finding.score_impact.toFixed(1)}</span>
            {finding.llm_confidence !== null && (
              <span>LLM Confidence: {(finding.llm_confidence * 100).toFixed(0)}%</span>
            )}
          </div>
        </div>

        <ChevronDown className={cn('w-4 h-4 text-text-muted flex-shrink-0 mt-0.5', expanded && 'rotate-180')} />
      </button>

      {expanded && (
        <div className="border-t border-border-primary pt-3 space-y-3 animate-in">
          {/* Code Snippet */}
          <div>
            <h5 className="text-xs font-medium text-text-secondary mb-2 flex items-center gap-1">
              <FileCode className="w-3.5 h-3.5" />
              Code Snippet
            </h5>
            <pre className="bg-bg-tertiary border border-border-primary rounded-md p-3 overflow-x-auto text-[11px] font-mono text-text-secondary max-h-48">
              {finding.snippet || 'No snippet available'}
            </pre>
          </div>

          {/* LLM Rationale */}
          {finding.llm_rationale && (
            <div>
              <h5 className="text-xs font-medium text-text-secondary mb-2 flex items-center gap-1">
                <Shield className="w-3.5 h-3.5" />
                LLM Verification Rationale
              </h5>
              <div className="bg-bg-tertiary border border-border-primary rounded-md p-3 text-sm text-text-secondary">
                {finding.llm_rationale}
              </div>
            </div>
          )}

          {/* LLM Verdict Details */}
          {finding.llm_verdict && (
            <div className="flex items-start gap-2 p-3 bg-bg-tertiary rounded-md border border-border-primary">
              <AlertTriangle className="w-4 h-4 text-warning flex-shrink-0 mt-0.5" />
              <div>
                <p className="font-medium text-text-primary">LLM Verdict: {finding.llm_verdict.replace(/_/g, ' ')}</p>
                <p className="text-xs text-text-secondary">Confidence: {(finding.llm_confidence || 0) * 100}%</p>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}