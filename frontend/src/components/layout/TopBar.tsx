import { useDataMode } from '@/hooks/useApi';
import { useApiHealth } from '@/hooks/useApi';
import { Wifi, WifiOff, Sun, Moon } from 'lucide-react';
import { cn } from '@/utils/cn';
import { Button } from '@/components/ui/Button';
import { Badge } from '@/components/ui/Badge';

export function TopBar() {
  const mode = useDataMode();
  const { health, loading } = useApiHealth();

  const isHealthy = health?.status === 'ready';

  return (
    <header className="sticky top-0 z-30 h-14 bg-bg-secondary/80 backdrop-blur-sm border-b border-border-primary flex items-center justify-between px-4">
      <div className="flex items-center gap-4">
        <h1 className="text-lg font-semibold text-text-primary">CodeTrust</h1>
        <div className="hidden md:flex items-center gap-2 px-2 py-1 rounded-lg bg-bg-tertiary border border-border-primary">
          <span className={cn(
            'w-2 h-2 rounded-full',
            isHealthy ? 'bg-success' : 'bg-error'
          )} />
          <span className="text-xs font-medium text-text-secondary">
            {loading ? 'Checking...' : isHealthy ? 'API Healthy' : 'API Unavailable'}
          </span>
        </div>
      </div>

      <div className="flex items-center gap-3">
        <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-bg-tertiary border border-border-primary">
          <span className="text-xs text-text-secondary">Data:</span>
          <Button
            variant={mode === 'live' ? 'primary' : 'ghost'}
            size="sm"
            onClick={() => window.dispatchEvent(new CustomEvent('toggle-data-mode', { detail: 'live' }))}
            className="min-w-[60px]"
          >
            Live
          </Button>
          <Button
            variant={mode === 'demo' ? 'primary' : 'ghost'}
            size="sm"
            onClick={() => window.dispatchEvent(new CustomEvent('toggle-data-mode', { detail: 'demo' }))}
            className="min-w-[60px]"
          >
            Demo
          </Button>
        </div>

        <Badge variant={isHealthy ? 'success' : 'error'} className="hidden sm:inline-flex">
          {isHealthy ? <Wifi className="w-3 h-3 mr-1" /> : <WifiOff className="w-3 h-3 mr-1" />}
          {loading ? 'Checking' : isHealthy ? 'Connected' : 'Offline'}
        </Badge>

        <Button variant="ghost" size="sm" className="hidden lg:flex items-center gap-1.5">
          <Sun className="w-4 h-4" />
          <Moon className="w-4 h-4" />
        </Button>
      </div>
    </header>
  );
}