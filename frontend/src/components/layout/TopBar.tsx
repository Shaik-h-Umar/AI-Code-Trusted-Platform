import { useDataModeContext } from '@/contexts/DataModeContext';
import { useApiHealth } from '@/hooks/useApi';
import { Sun, Moon, Wifi, WifiOff, Zap, GitBranch } from 'lucide-react';
import { cn } from '@/utils/cn';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Badge';
import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';

const routeLabels: Record<string, string> = {
  '/': 'Overview',
  '/runs': 'Verification Runs',
  '/repositories': 'Repositories',
};

export function TopBar() {
  const { mode, setMode } = useDataModeContext();
  const { health, loading } = useApiHealth();
  const [isDark, setIsDark] = useState(false);
  const location = useLocation();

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
      </div>
    </header>
  );
}