import { NavLink } from 'react-router-dom';
import { LayoutDashboard, GitPullRequest, Database, ChevronLeft, ChevronRight } from 'lucide-react';
import { useState } from 'react';
import { cn } from '@/utils/cn';
import { Button } from '@/components/ui/Button';

const NAV_ITEMS = [
  { path: '/', label: 'Overview', icon: LayoutDashboard },
  { path: '/runs', label: 'Verification Runs', icon: GitPullRequest },
  { path: '/repositories', label: 'Repositories', icon: Database },
] as const;

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);

  return (
    <aside
      className={cn(
        'fixed left-0 top-0 z-40 h-screen bg-bg-secondary border-r border-border-primary transition-all duration-[var(--duration-slow)] flex flex-col',
        collapsed ? 'w-16' : 'w-64'
      )}
    >
      <div className="flex h-16 items-center justify-between px-4 border-b border-border-primary">
        {!collapsed && (
          <NavLink to="/" className="flex items-center gap-2 font-bold text-lg text-text-primary">
            <svg className="w-6 h-6 text-accent-primary" viewBox="0 0 32 32" fill="none">
              <rect width="32" height="32" rx="6" fill="currentColor" className="text-bg-primary" />
              <path d="M16 6L24 14v8l-8 8-8-8V14L16 6Z" stroke="currentColor" stroke-width="2" fill="none" className="text-accent-primary" />
              <path d="M16 10v12" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" className="text-accent-primary" />
              <path d="M10 16h12" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" className="text-accent-primary" />
            </svg>
            <span>CodeTrust</span>
          </NavLink>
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

      <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        {NAV_ITEMS.map(({ path, label, icon: Icon }) => (
          <NavLink
            key={path}
            to={path}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-3 px-3 py-2.5 rounded-lg text-text-secondary hover:text-text-primary hover:bg-bg-tertiary transition-all duration-[var(--duration-fast)] font-medium text-sm',
                isActive && 'bg-accent-primary/10 text-accent-primary border-l-2 border-accent-primary'
              )
            }
          >
            <Icon className={cn('w-5 h-5 flex-shrink-0', collapsed && 'mx-auto')} aria-hidden="true" />
            {!collapsed && <span>{label}</span>}
          </NavLink>
        ))}
      </nav>

      <div className="p-3 border-t border-border-primary">
        {!collapsed && (
          <div className="text-xs text-text-muted">
            <p className="font-medium">CodeTrust v0.1.0</p>
            <p className="mt-1">AI Code Verification Platform</p>
          </div>
        )}
      </div>
    </aside>
  );
}