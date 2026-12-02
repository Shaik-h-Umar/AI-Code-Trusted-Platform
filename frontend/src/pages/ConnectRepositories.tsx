import { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { Card, CardContent } from '@/components/ui/Card';
import { Badge } from '@/components/ui/Badge';
import { Button } from '@/components/ui/Button';
import { Checkbox } from '@/components/ui/Checkbox';
import { useAuth } from '@/contexts/AuthContext';
import { useGitHubInstallations, useSyncRepositories } from '@/hooks/useApi';
import { unifiedClient } from '@/api/unifiedClient';
import { Github, RefreshCw, ChevronDown, ChevronUp, Check, ExternalLink, Download, Settings, AlertCircle } from 'lucide-react';
import { cn } from '@/utils/cn';

interface InstallationWithRepos {
  installation: {
    id: string;
    github_installation_id: number;
    target_type: string;
    repository_selection: string;
    account_login: string;
    account_avatar_url: string | null;
    suspended_at: string | null;
  };
  repositories: {
    id: string;
    github_repo_id: number;
    full_name: string;
    is_private: boolean;
    default_branch: string;
    primary_language: string | null;
    is_enabled: boolean;
    trust_threshold: number;
    gate_mode: 'POINT' | 'LOWER_BOUND';
  }[];
  expanded: boolean;
  loading: boolean;
}

export function ConnectRepositories() {
  const { isAuthenticated, login } = useAuth();
  const navigate = useNavigate();
  const { data: installations, loading: instLoading, error: instError, refetch: refetchInstallations } = useGitHubInstallations();
  const { sync, loading: syncLoading, error: syncError } = useSyncRepositories();

  const [installationsWithRepos, setInstallationsWithRepos] = useState<InstallationWithRepos[]>([]);
  const [selectedRepos, setSelectedRepos] = useState<Set<string>>(new Set());
  const [syncingInstallationId, setSyncingInstallationId] = useState<string | null>(null);

  // Fetch repositories for each installation when installations load
  useEffect(() => {
    if (installations) {
      const onlyOne = installations.length === 1;
      setInstallationsWithRepos(
        installations.map(i => ({
          installation: i,
          repositories: [],
          expanded: onlyOne, // Auto-expand if only 1 installation
          loading: true,
        }))
      );
    }
  }, [installations]);

  // Fetch repositories for expanded installations (or auto-expanded single installation)
  useEffect(() => {
    installationsWithRepos.forEach(inst => {
      if (inst.expanded && inst.repositories.length === 0 && inst.loading) {
        fetchRepositories(inst.installation.id);
      }
    });
  }, [installationsWithRepos]);

  const fetchRepositories = async (installationId: string) => {
    setInstallationsWithRepos(prev => prev.map(inst =>
      inst.installation.id === installationId ? { ...inst, loading: true } : inst
    ));

    try {
      const repos = await unifiedClient.getInstallationRepositories(installationId);
      if (repos) {
        setInstallationsWithRepos(prev => prev.map(inst =>
          inst.installation.id === installationId
            ? { ...inst, repositories: repos, loading: false }
            : inst
        ));
      }
    } catch {
      setInstallationsWithRepos(prev => prev.map(inst =>
        inst.installation.id === installationId ? { ...inst, loading: false } : inst
      ));
    }
  };

  const handleToggleInstallation = (installationId: string) => {
    setInstallationsWithRepos(prev => prev.map(inst =>
      inst.installation.id === installationId
        ? { ...inst, expanded: !inst.expanded }
        : inst
    ));
  };

  const handleRepoSelect = (repoId: string, checked: boolean) => {
    setSelectedRepos(prev => {
      const next = new Set(prev);
      if (checked) {
        next.add(repoId);
      } else {
        next.delete(repoId);
      }
      return next;
    });
  };

  const handleSelectAll = (installationId: string, checked: boolean) => {
    const inst = installationsWithRepos.find(i => i.installation.id === installationId);
    if (!inst) return;

    setSelectedRepos(prev => {
      const next = new Set(prev);
      inst.repositories.forEach(repo => {
        if (!repo.is_enabled) {
          if (checked) next.add(repo.id);
          else next.delete(repo.id);
        }
      });
      return next;
    });
  };

  const handleSync = async (installationId: string) => {
    const repoIds = Array.from(selectedRepos).filter(id => {
      const inst = installationsWithRepos.find(i => i.installation.id === installationId);
      return inst?.repositories.some(r => r.id === id && !r.is_enabled);
    });

    if (repoIds.length === 0) return;

    setSyncingInstallationId(installationId);
    try {
      await sync(installationId, { repository_ids: repoIds });
      // Clear selection and refetch
      setSelectedRepos(prev => {
        const next = new Set(prev);
        repoIds.forEach(id => next.delete(id));
        return next;
      });
      await refetchInstallations();
    } catch {
      // Error handled by hook
    } finally {
      setSyncingInstallationId(null);
    }
  };

  const getEnabledCount = (installationId: string) => {
    const inst = installationsWithRepos.find(i => i.installation.id === installationId);
    return inst?.repositories.filter(r => r.is_enabled).length || 0;
  };

  const getDisabledCount = (installationId: string) => {
    const inst = installationsWithRepos.find(i => i.installation.id === installationId);
    return inst?.repositories.filter(r => !r.is_enabled).length || 0;
  };

  const getSelectedCount = (installationId: string) => {
    const inst = installationsWithRepos.find(i => i.installation.id === installationId);
    return inst?.repositories.filter(r => !r.is_enabled && selectedRepos.has(r.id)).length || 0;
  };

  const GITHUB_APP_INSTALL_URL = 'https://github.com/apps/codetrust-umar-dev/installations/new';

  if (!isAuthenticated) {
    return (
      <div className="space-y-4 animate-in">
        <div className="text-center py-12">
          <Github className="w-16 h-16 mx-auto mb-4 opacity-30" />
          <h2 className="text-xl font-semibold text-text-primary mb-2">Connect GitHub Repositories</h2>
          <p className="text-text-secondary mb-6">Please sign in to connect your GitHub repositories to CodeTrust.</p>
          <Button variant="primary" size="lg" onClick={() => login('live')} className="flex items-center gap-2 mx-auto">
            <Github className="w-5 h-5" />
            Sign in with GitHub
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4 animate-in">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-text-primary">Connect Repositories</h1>
          <p className="text-text-secondary text-sm mt-0.5">
            Select GitHub App installations and sync repositories to enable CodeTrust analysis
          </p>
        </div>
        <a
          href={GITHUB_APP_INSTALL_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center gap-2"
        >
          <Button variant="secondary" size="sm" className="h-8 flex items-center gap-2">
            <ExternalLink className="w-4 h-4" />
            <Settings className="w-4 h-4" />
            Configure on GitHub
          </Button>
        </a>
      </div>

      {/* GitHub App Installation Link Card */}
      <Card className="border-info/30 bg-info/5">
        <CardContent className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 p-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg bg-info/15 flex items-center justify-center flex-shrink-0">
              <Github className="w-5 h-5 text-info" />
            </div>
            <div>
              <p className="font-medium text-text-primary">Need to install the CodeTrust GitHub App?</p>
              <p className="text-sm text-text-secondary">
                Click below to install or configure repository permissions on GitHub
              </p>
            </div>
          </div>
          <a
            href={GITHUB_APP_INSTALL_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-2 shrink-0"
          >
            <Button variant="primary" size="sm" className="h-8 flex items-center gap-2">
              <ExternalLink className="w-4 h-4" />
              Open GitHub App Settings
            </Button>
          </a>
        </CardContent>
      </Card>

      {/* Installations List */}
      {instLoading ? (
        <Card>
          <div className="flex items-center justify-center h-48">
            <div className="w-8 h-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          </div>
        </Card>
      ) : instError ? (
        <Card>
          <div className="p-6 text-center text-error">
            <AlertCircle className="w-12 h-12 mx-auto mb-4" />
            <p>Failed to load installations: {instError.message}</p>
            <Button variant="secondary" size="sm" onClick={refetchInstallations} className="mt-4">
              <RefreshCw className="w-4 h-4 mr-2" />
              Retry
            </Button>
          </div>
        </Card>
      ) : installations?.length === 0 ? (
        <Card>
          <div className="p-8 text-center text-text-muted">
            <Github className="w-12 h-12 mx-auto mb-4 opacity-30" />
            <p className="text-lg font-medium">No GitHub App installations found</p>
            <p className="text-sm mt-1 mb-6">
              Install the CodeTrust GitHub App on your organization or user account to get started
            </p>
            <a href={GITHUB_APP_INSTALL_URL} target="_blank" rel="noopener noreferrer">
              <Button variant="primary" size="lg" className="flex items-center gap-2 mx-auto">
                <Github className="w-5 h-5" />
                <ExternalLink className="w-5 h-5" />
                Install GitHub App
              </Button>
            </a>
          </div>
        </Card>
      ) : (
        <div className="space-y-3">
          {installationsWithRepos.map(inst => (
            <InstallationCard
              key={inst.installation.id}
              installation={inst}
              selectedCount={getSelectedCount(inst.installation.id)}
              enabledCount={getEnabledCount(inst.installation.id)}
              disabledCount={getDisabledCount(inst.installation.id)}
              onToggle={() => handleToggleInstallation(inst.installation.id)}
              onSelectAll={checked => handleSelectAll(inst.installation.id, checked)}
              onRepoSelect={handleRepoSelect}
              onSync={() => handleSync(inst.installation.id)}
              syncing={syncingInstallationId === inst.installation.id}
              syncLoading={syncLoading}
              selectedRepos={selectedRepos}
            />
          ))}
        </div>
      )}

      {/* Sync Error */}
      {syncError && (
        <Card className="border-error/30 bg-error/5">
          <CardContent className="p-4">
            <div className="flex items-center gap-3 text-error">
              <AlertCircle className="w-5 h-5 flex-shrink-0" />
              <p className="text-sm">Failed to sync repositories: {syncError.message}</p>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Success Message */}
      {selectedRepos.size > 0 && (
        <Card className="border-success/30 bg-success/5">
          <CardContent className="p-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-success">
                <Check className="w-4 h-4" />
                <span className="text-sm font-medium">
                  {selectedRepos.size} repository{selectedRepos.size !== 1 ? 's' : ''} selected for sync
                </span>
              </div>
              <Button variant="ghost" size="sm" onClick={() => setSelectedRepos(new Set())}>
                Clear selection
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Back to Repositories */}
      <div className="pt-4">
        <Button variant="ghost" size="sm" onClick={() => navigate('/repositories')} className="flex items-center gap-2">
          <ChevronDown className="w-4 h-4" />
          Back to Repositories
        </Button>
      </div>
    </div>
  );
}

interface InstallationCardProps {
  installation: InstallationWithRepos;
  selectedCount: number;
  enabledCount: number;
  disabledCount: number;
  onToggle: () => void;
  onSelectAll: (checked: boolean) => void;
  onRepoSelect: (repoId: string, checked: boolean) => void;
  onSync: () => void;
  syncing: boolean;
  syncLoading: boolean;
  selectedRepos: Set<string>;
}

function InstallationCard({
  installation,
  selectedCount,
  enabledCount,
  disabledCount,
  onToggle,
  onSelectAll,
  onRepoSelect,
  onSync,
  syncing,
  syncLoading,
  selectedRepos,
}: InstallationCardProps) {
  const { installation: inst, repositories, expanded, loading } = installation;
  const isSuspended = inst.suspended_at !== null;

  return (
    <Card className="overflow-hidden">
      {/* Installation Header */}
      <div
        className="p-4 cursor-pointer hover:bg-bg-tertiary transition-colors flex items-center justify-between gap-4"
        onClick={onToggle}
      >
        <div className="flex items-center gap-3 flex-1 min-w-0">
          <div className={cn(
            'w-10 h-10 rounded-lg flex items-center justify-center flex-shrink-0',
            inst.target_type === 'ORGANIZATION' ? 'bg-primary/15' : 'bg-info/15'
          )}>
            {inst.target_type === 'ORGANIZATION' ? (
              <Github className="w-5 h-5 text-primary" />
            ) : (
              <Github className="w-5 h-5 text-info" />
            )}
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <p className="font-medium text-text-primary truncate">{inst.account_login}</p>
              <Badge variant={inst.target_type === 'ORGANIZATION' ? 'info' : 'success'} className="text-xs">
                {inst.target_type === 'ORGANIZATION' ? 'Organization' : 'User'}
              </Badge>
              {isSuspended && (
                <Badge variant="warning" className="text-xs">
                  Suspended
                </Badge>
              )}
              <Badge variant="neutral" className="text-xs">
                {inst.repository_selection === 'ALL' ? 'All Repos' : 'Selected Repos'}
              </Badge>
            </div>
            <p className="text-sm text-text-muted font-mono mt-0.5">
              Installation ID: {inst.github_installation_id}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3 shrink-0">
          <div className="hidden sm:flex items-center gap-4 text-sm text-text-secondary">
            <span className="flex items-center gap-1">
              <Check className="w-3.5 h-3.5 text-success" />
              {enabledCount} enabled
            </span>
            <span className="flex items-center gap-1">
              <Download className="w-3.5 h-3.5 text-primary" />
              {disabledCount} available
            </span>
            {selectedCount > 0 && (
              <span className="flex items-center gap-1 text-primary">
                <Check className="w-3.5 h-3.5" />
                {selectedCount} selected
              </span>
            )}
          </div>
          <Button
            variant="primary"
            size="sm"
            disabled={selectedCount === 0 || syncing || syncLoading}
            loading={syncing}
            onClick={onSync}
            className="h-8"
          >
            <Download className="w-4 h-4" />
            Sync Selected
          </Button>
          <Button variant="ghost" size="sm" className="h-8 p-2" aria-label={expanded ? 'Collapse' : 'Expand'}>
            {expanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </Button>
        </div>
      </div>

      {/* Repositories List */}
      {expanded && (
        <div className="border-t border-border-primary bg-bg-tertiary/50">
          {loading ? (
            <div className="p-8 text-center">
              <div className="w-8 h-8 animate-spin rounded-full border-2 border-primary border-t-transparent mx-auto" />
            </div>
          ) : repositories.length === 0 ? (
            <div className="p-8 text-center text-text-muted">
              <Github className="w-10 h-10 mx-auto mb-3 opacity-30" />
              <p className="text-sm">No repositories found for this installation</p>
              <p className="text-xs mt-1">
                Make sure the GitHub App has access to repositories
              </p>
            </div>
          ) : (
            <div className="divide-y divide-border-primary">
              {/* Select All Header */}
              <div className="p-3 flex items-center gap-3 bg-bg-secondary/50">
                <Checkbox
                  checked={selectedCount === disabledCount && disabledCount > 0}
                  indeterminate={selectedCount > 0 && selectedCount < disabledCount}
                  onChange={e => onSelectAll(e.target.checked)}
                  disabled={disabledCount === 0}
                />
                <span className="font-medium text-text-primary">Repository</span>
                <span className="text-sm text-text-muted ml-auto">Status</span>
              </div>

              {/* Repository Rows */}
              {repositories.map(repo => {
                const isSelected = selectedRepos.has(repo.id);
                const isEnabled = repo.is_enabled;

                return (
                  <div
                    key={repo.id}
                    className={cn(
                      'p-3 flex items-center gap-3 hover:bg-bg-tertiary transition-colors',
                      isEnabled && 'opacity-60'
                    )}
                  >
                    <Checkbox
                      checked={isSelected}
                      onChange={e => onRepoSelect(repo.id, e.target.checked)}
                      disabled={isEnabled}
                    />
                    <div className="flex items-center gap-2 flex-1 min-w-0">
                      <div className="w-8 h-8 rounded-md bg-primary/15 flex items-center justify-center flex-shrink-0">
                        <Github className="w-4 h-4 text-primary" />
                      </div>
                      <div className="min-w-0">
                        <p className="font-medium text-text-primary truncate">{repo.full_name}</p>
                        <div className="flex items-center gap-2 text-xs text-text-muted">
                          {repo.primary_language && (
                            <span className="px-1.5 py-0.5 rounded bg-bg-secondary font-mono">
                              {repo.primary_language}
                            </span>
                          )}
                          <span className="font-mono">{repo.default_branch}</span>
                          {repo.is_private && (
                            <span className="px-1.5 py-0.5 rounded bg-bg-secondary">
                              <svg className="w-3 h-3 inline-block" fill="currentColor" viewBox="0 0 24 24"><path d="M12 1L3 5v6c0 5.55 3.84 10.74 9 12 5.16-1.26 9-6.45 9-12V5l-9-4zm0 10.99h7c-.53 4.12-3.28 7.79-7 8.94V12H5V6.3l7-3.11v8.8z"/></svg>
                              Private
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <Badge variant={repo.gate_mode === 'POINT' ? 'info' : 'warning'} className="text-[10px]">
                        {repo.gate_mode === 'POINT' ? 'Advisory' : 'Blocking'}
                      </Badge>
                      <Badge
                        variant={isEnabled ? 'success' : 'neutral'}
                        className="text-[10px]"
                      >
                        {isEnabled ? 'Enabled' : 'Available'}
                      </Badge>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}