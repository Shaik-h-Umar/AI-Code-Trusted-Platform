import { useState, useMemo } from 'react';
import { Filter, ChevronDown, AlertTriangle, Shield, Search, X } from 'lucide-react';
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
    <div className="card">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
        <div>
          <h3 className="text-lg font-semibold text-text-primary">Triaged Security Findings</h3>
          <p className="text-sm text-text-secondary mt-1">{filteredFindings.length} of {findings.length} findings</p>
        </div>
        <div className="flex flex-wrap gap-3">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-text-muted" />
            <Input
              placeholder="Search findings..."
              value={searchQuery}
              onChange={e => setSearchQuery(e.target.value)}
              className="pl-10 w-64"
            />
          </div>
          <Select
            options={SEVERITY_OPTIONS}
            value={severityFilter}
            onChange={e => setSeverityFilter(e.target.value as Severity | '')}
            className="w-40"
          />
          <Select
            options={VERDICT_OPTIONS}
            value={verdictFilter}
            onChange={e => setVerdictFilter(e.target.value as Verdict | 'NONE' | '')}
            className="w-40"
          />
          {(severityFilter || verdictFilter || searchQuery) && (
            <Button variant="ghost" size="sm" onClick={() => { setSeverityFilter(''); setVerdictFilter(''); setSearchQuery(''); }}>
              <X className="w-4 h-4 mr-1" />
              Clear
            </Button>
          )}
        </div>
      </div>

      <div className="flex flex-wrap gap-2 mb-4">
        {(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO'] as Severity[]).map(sev => (
          <Badge key={sev} variant={getSeverityBadgeClass(sev)} className="gap-1">
            {sev} <span className="font-mono">{severityCounts[sev] || 0}</span>
          </Badge>
        ))}
      </div>

      {filteredFindings.length === 0 ? (
        <div className="text-center py-12 text-text-muted">
          <Filter className="w-12 h-12 mx-auto mb-4 opacity-30" />
          <p>No findings match your filters</p>
        </div>
      ) : (
        <div className="space-y-3">
          {filteredFindings.map(finding => (
            <FindingRow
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

function FindingRow({ finding, expanded, onToggle }: { finding: FindingSummary; expanded: boolean; onToggle: () => void }) {
  return (
    <div className="border border-border-primary rounded-lg overflow-hidden bg-bg-tertiary/50">
      <button
        onClick={onToggle}
        className="w-full p-4 flex items-start gap-4 hover:bg-bg-tertiary transition-colors duration-[var(--duration-fast)] text-left"
      >
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 flex-wrap mb-2">
            <Badge variant={getSeverityBadgeClass(finding.severity)}>
              {finding.severity}
            </Badge>
            {finding.llm_verdict && (
              <Badge variant={getVerdictBadgeClass(finding.llm_verdict)}>
                {finding.llm_verdict.replace(/_/g, ' ')}
              </Badge>
            )}
            <Badge variant="info">
              {finding.category}
            </Badge>
            <span className="text-xs text-text-muted font-mono ml-auto">
              {finding.cwe_ids.join(', ')}
            </span>
          </div>
          <h4 className="font-medium text-text-primary mb-1">{finding.title}</h4>
          <p className="text-sm text-text-secondary line-clamp-2">{finding.description}</p>
          <div className="flex items-center gap-3 mt-2 text-xs text-text-muted">
            <span className="font-mono">{finding.file_path}:{finding.line_start}-{finding.line_end}</span>
            <span>Impact: {finding.score_impact > 0 ? '+' : ''}{finding.score_impact.toFixed(1)}</span>
            {finding.llm_confidence !== null && (
              <span>LLM Confidence: {(finding.llm_confidence * 100).toFixed(0)}%</span>
            )}
          </div>
        </div>
        <ChevronDown className={cn('w-5 h-5 text-text-muted flex-shrink-0 mt-1', expanded && 'rotate-180')} />
      </button>

      {expanded && (
        <div className="border-t border-border-primary p-4 bg-bg-primary space-y-4">
          <div>
            <h5 className="text-sm font-medium text-text-secondary mb-2">Code Snippet</h5>
            <pre className="bg-bg-tertiary border border-border-secondary rounded-lg p-3 overflow-x-auto text-xs font-mono text-text-secondary">
              {finding.snippet || 'No snippet available'}
            </pre>
          </div>

          {finding.llm_rationale && (
            <div>
              <h5 className="text-sm font-medium text-text-secondary mb-2 flex items-center gap-2">
                <Shield className="w-4 h-4" />
                LLM Verification Rationale
              </h5>
              <div className="bg-bg-tertiary border border-border-secondary rounded-lg p-3 text-sm text-text-secondary">
                {finding.llm_rationale}
              </div>
            </div>
          )}

          {finding.llm_verdict && (
            <div className="flex items-center gap-3 p-3 bg-bg-tertiary rounded-lg">
              <AlertTriangle className="w-5 h-5 text-warning" />
              <div>
                <p className="font-medium text-text-primary">LLM Verdict: {finding.llm_verdict.replace(/_/g, ' ')}</p>
                <p className="text-sm text-text-secondary">Confidence: {(finding.llm_confidence || 0) * 100}%</p>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}