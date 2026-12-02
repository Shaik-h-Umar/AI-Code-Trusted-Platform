import { useDataModeContext } from '@/contexts/DataModeContext';
import { useAuth } from '@/contexts/AuthContext';
import { useApiHealth } from '@/hooks/useApi';
import { Sun, Moon, Wifi, WifiOff, Zap, GitBranch, LogOut, User, Settings, Github } from 'lucide-react';
import { cn } from '@/utils/cn';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Badge';
import { useEffect, useState, useRef } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';

const routeLabels: Record<string, string> = {
  '/': 'Overview',
  '/runs': 'Verification Runs',
  '/repositories': 'Repositories',
};

export function TopBar() {
  const { mode, setMode } = useDataModeContext();
  const { user, logout, isAuthenticated } = useAuth();
  const { health, loading } = useApiHealth();
  const [isDark, setIsDark] = useState(false);
  const [showUserMenu, setShowUserMenu] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const userMenuRef = useRef<HTMLDivElement>(null);

  const isHealthy = health?.status === 'ready';

  const currentPath = location.pathname;
  const breadcrumb = routeLabels[currentPath] || 'Overview';

  useEffect(() => {
    const stored = localStorage.getItem('theme');
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
    const dark = stored === 'dark' || (!stored && prefersDark);
    setIsDark(dark);
    document.documentElement.classList.toggle('dark', dark);
    document.documentElement.classList.toggle('light', !dark);
  }, []);

  const toggleTheme = () => {
    const newDark = !isDark;
    setIsDark(newDark);
    document.documentElement.classList.toggle('dark', newDark);
    document.documentElement.classList.toggle('light', !newDark);
    localStorage.setItem('theme', newDark ? 'dark' : 'light');
  };

  const handleLogout = async () => {
    await logout();
    setShowUserMenu(false);
    navigate('/');
  };

  // Close user menu when clicking outside
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (userMenuRef.current && !userMenuRef.current.contains(event.target as Node)) {
        setShowUserMenu(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  return (
    <header className="sticky top-0 z-30 h-12 bg-bg-secondary/80 backdrop-blur-sm border-b border-border-primary flex items-center justify-between px-3 lg:px-4">
      <div className="flex items-center gap-3 min-w-0">
        <nav className="flex items-center gap-2 text-sm" aria-label="Breadcrumb">
          <span className="text-text-muted">CodeTrust</span>
          <span className="text-text-muted">/</span>
          <span className="font-medium text-text-primary truncate max-w-[200px]">{breadcrumb}</span>
        </nav>
      </div>

      <div className="flex items-center gap-3">
        <div className="hidden sm:flex items-center gap-1.5 px-2 py-1 rounded-md bg-bg-tertiary border border-border-primary">
          <span className={cn(
            'w-1.5 h-1.5 rounded-full',
            isHealthy ? 'bg-success' : 'bg-error'
          )} />
          <span className="text-xs font-medium text-text-secondary">
            {loading ? 'Checking...' : isHealthy ? 'API Healthy' : 'API Unavailable'}
          </span>
        </div>

        <div className="flex items-center gap-1 px-1.5 py-1 rounded-md bg-bg-tertiary border border-border-primary">
          <span className="text-xs text-text-secondary px-1">Data:</span>
          <Button
            variant={mode === 'live' ? 'primary' : 'ghost'}
            size="sm"
            onClick={() => setMode('live')}
            className="h-7 px-2.5 min-w-0"
          >
            <Zap className="w-3 h-3 mr-1" />
            Live
          </Button>
          <Button
            variant={mode === 'demo' ? 'primary' : 'ghost'}
            size="sm"
            onClick={() => setMode('demo')}
            className="h-7 px-2.5 min-w-0"
          >
            <GitBranch className="w-3 h-3 mr-1" />
            Demo
          </Button>
        </div>

        <Badge variant={isHealthy ? 'success' : 'error'} className="hidden md:inline-flex gap-1">
          {isHealthy ? <Wifi className="w-3 h-3" /> : <WifiOff className="w-3 h-3" />}
          {loading ? 'Checking' : isHealthy ? 'Connected' : 'Offline'}
        </Badge>

        <Button variant="ghost" size="sm" onClick={toggleTheme} className="hidden lg:flex items-center gap-1.5 h-7" aria-label="Toggle theme">
          {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
        </Button>

        {/* User Menu */}
        {isAuthenticated && user ? (
          <div className="relative" ref={userMenuRef}>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setShowUserMenu(!showUserMenu)}
              className="flex items-center gap-2 h-7 px-2 pr-3"
              aria-label="User menu"
              aria-expanded={showUserMenu}
              aria-haspopup="true"
            >
              <div className="w-7 h-7 rounded-full bg-primary flex items-center justify-center flex-shrink-0">
                {user.avatar_url ? (
                  <img src={user.avatar_url} alt="" className="w-7 h-7 rounded-full" />
                ) : (
                  <User className="w-4 h-4 text-white" />
                )}
              </div>
              <span className="hidden sm:block text-sm font-medium text-text-primary truncate max-w-[120px]">
                {user.display_name || user.login}
              </span>
            </Button>

            {showUserMenu && (
              <div className="absolute right-0 top-full mt-2 w-56 bg-bg-card border border-border-primary rounded-lg shadow-lg py-1 z-40 animate-in">
                <div className="px-3 py-2 border-b border-border-primary">
                  <p className="text-sm font-medium text-text-primary truncate">{user.display_name || user.login}</p>
                  <p className="text-xs text-text-muted truncate">@{user.login}</p>
                  <p className="text-xs text-text-muted truncate">{user.org_login}</p>
                </div>
                <button
                  onClick={() => { navigate('/repositories'); setShowUserMenu(false); }}
                  className="w-full flex items-center gap-2 px-3 py-2 text-sm text-text-secondary hover:text-text-primary hover:bg-bg-tertiary transition-colors"
                >
                  <Github className="w-4 h-4" />
                  Connect GitHub Repositories
                </button>
                <button
                  onClick={() => { navigate('/settings'); setShowUserMenu(false); }}
                  className="w-full flex items-center gap-2 px-3 py-2 text-sm text-text-secondary hover:text-text-primary hover:bg-bg-tertiary transition-colors"
                >
                  <Settings className="w-4 h-4" />
                  Settings
                </button>
                <hr className="border-border-primary my-1" />
                <button
                  onClick={handleLogout}
                  className="w-full flex items-center gap-2 px-3 py-2 text-sm text-error hover:bg-bg-tertiary transition-colors"
                >
                  <LogOut className="w-4 h-4" />
                  Sign out
                </button>
              </div>
            )}
          </div>
        ) : (
          // Not authenticated - show sign in button for live mode
          mode === 'live' && (
            <Button variant="primary" size="sm" onClick={() => window.location.href = '/api/v1/auth/github/login'} className="h-7 px-3 flex items-center gap-2">
              <Github className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Sign in</span>
            </Button>
          )
        )}
      </div>
    </header>
  );
}