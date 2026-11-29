import { useState } from 'react';
import { Outlet } from 'react-router-dom';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';
import { cn } from '@/utils/cn';

export function Layout() {
  const [sidebarCollapsed] = useState(false);

  return (
    <div className="min-h-screen bg-bg-primary">
      <Sidebar />
      <div
        className={cn(
          'transition-all duration-[var(--duration-normal)] min-h-screen',
          sidebarCollapsed ? 'lg:ml-16' : 'lg:ml-[220px]'
        )}
      >
        <TopBar />
        <main className="p-3 lg:p-4">
          <Outlet />
        </main>
      </div>
    </div>
  );
}