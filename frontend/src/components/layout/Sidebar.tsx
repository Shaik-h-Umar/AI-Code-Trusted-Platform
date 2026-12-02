import { NavLink } from 'react-router-dom';
import { LayoutDashboard, GitPullRequest, Database, ChevronLeft, ChevronRight, Building2, Menu, Home, Github } from 'lucide-react';
import { useState } from 'react';
import { cn } from '@/utils/cn';
import { Button } from '@/components/ui/Button';
import { useAuth } from '@/contexts/AuthContext';
import { useNavigate } from 'react-router-dom';

const NAV_ITEMS = [
  { path: '/overview', label: 'Overview', icon: LayoutDashboard },
  { path: '/runs', label: 'Verification Runs', icon: GitPullRequest },
  { path: '/repositories', label: 'Repositories', icon: Database },
] as const;

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  const { user, isAuthenticated } = useAuth();
  const navigate = useNavigate();

  return (
    <aside
      className={cn(
        'fixed left-0 top-0 z-40 h-screen bg-bg-secondary border-r border-border-primary transition-all duration-[var(--duration-normal)] flex flex-col',
        collapsed ? 'w-16' : 'w-[220px]'
      )}
    >
      <div className="flex h-12 items-center justify-between px-3 border-b border-border-primary">
        {!collapsed && (
          <div className="flex items-center gap-2 min-w-0">
            <div className="w-7 h-7 rounded-md bg-primary flex items-center justify-center flex-shrink-0">
              <Menu className="w-4 h-4 text-white" />
            </div>
            <div className="min-w-0">
              <NavLink to="/" className="font-semibold text-sm text-text-primary truncate block">CodeTrust</NavLink>
              <span className="text-[10px] text-text-muted uppercase tracking-wider">Organization</span>
            </div>
          </div>
        )}
        <Button
          variant="ghost"
          size="sm"
          onClick={() => setCollapsed(!collapsed)}
          className={cn('p-1', collapsed && 'ml-auto')}
          aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
        >
          {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
        </Button>
      </div>

      <nav className="flex-1 px-2 py-3 space-y-0.5 overflow-y-auto">
        {NAV_ITEMS.map(({ path, label, icon: Icon }) => (
          <NavLink
            key={path}
            to={path}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-2.5 px-2.5 py-2 rounded-md text-text-secondary hover:text-text-primary hover:bg-bg-tertiary transition-all duration-[var(--duration-fast)] font-medium text-sm',
                isActive && 'bg-primary-muted text-primary'
              )
            }
          >
            <Icon className={cn('w-4 h-4 flex-shrink-0', collapsed && 'mx-auto')} aria-hidden="true" />
            {!collapsed && <span className="truncate">{label}</span>}
          </NavLink>
        ))}
      </nav>

      <div className="p-2 border-t border-border-primary">
        {!collapsed && (
          <div className="space-y-2 text-xs">
            <div className="flex items-center gap-2 px-2 py-1.5 rounded-md bg-bg-tertiary">
              <Building2 className="w-3.5 h-3.5 text-text-muted flex-shrink-0" />
              <span className="text-text-secondary truncate">Workspace: {user?.org_login || 'CodeTrust'}</span>
            </div>
            <p className="px-2 text-text-muted">v0.1.0 · AI Code Verification</p>

            {isAuthenticated ? (
              <button
                onClick={() => { navigate('/repositories'); }}
                className="w-full flex items-center gap-2 px-2 py-1.5 rounded-md text-text-secondary hover:text-text-primary hover:bg-bg-tertiary transition-all duration-[var(--duration-fast)] font-medium text-sm text-left"
              >
                <Github className="w-3.5 h-3.5 flex-shrink-0" aria-hidden="true" />
                <span className="truncate">Connect GitHub Repositories</span>
              </button>
            ) : (
              <NavLink
                to="/"
                className={({ isActive }) =>
                  cn(
                    'flex items-center gap-2 px-2 py-1.5 rounded-md text-text-secondary hover:text-text-primary hover:bg-bg-tertiary transition-all duration-[var(--duration-fast)] font-medium text-sm',
                    isActive && 'bg-primary-muted text-primary'
                  )
                }
              >
                <Home className="w-3.5 h-3.5 flex-shrink-0" aria-hidden="true" />
                <span className="truncate">Landing</span>
              </NavLink>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}