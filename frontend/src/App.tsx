import { Routes, Route, Navigate } from 'react-router-dom';
import { Layout } from '@/components/layout/Layout';
import { Overview } from '@/pages/Overview';
import { Runs } from '@/pages/Runs';
import { RunDetail } from '@/pages/RunDetail';
import { Repositories } from '@/pages/Repositories';
import { ConnectRepositories } from '@/pages/ConnectRepositories';
import { Landing } from '@/pages/Landing';
import { DataModeProvider } from '@/contexts/DataModeContext';
import { AuthProvider, useAuth } from '@/contexts/AuthContext';
import { useDataModeContext } from '@/contexts/DataModeContext';
import { Loader2 } from 'lucide-react';

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, loading } = useAuth();
  const { mode } = useDataModeContext();

  if (loading) {
    return (
      <div className="flex items-center justify-center h-64">
        <Loader2 className="w-8 h-8 animate-spin text-primary" />
      </div>
    );
  }

  // In demo mode, allow access without auth
  if (mode === 'demo') {
    return <>{children}</>;
  }

  if (!isAuthenticated) {
    return <Navigate to="/" replace />;
  }

  return <>{children}</>;
}

export function App() {
  return (
    <AuthProvider>
      <DataModeProvider>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route element={<Layout />}>
            <Route
              path="/overview"
              element={
                <ProtectedRoute>
                  <Overview />
                </ProtectedRoute>
              }
            />
            <Route
              path="/runs"
              element={
                <ProtectedRoute>
                  <Runs />
                </ProtectedRoute>
              }
            />
            <Route
              path="/runs/:runId"
              element={
                <ProtectedRoute>
                  <RunDetail />
                </ProtectedRoute>
              }
            />
            <Route
              path="/repositories"
              element={
                <ProtectedRoute>
                  <Repositories />
                </ProtectedRoute>
              }
            />
            <Route
              path="/repositories/connect"
              element={
                <ProtectedRoute>
                  <ConnectRepositories />
                </ProtectedRoute>
              }
            />
          </Route>
          {/* Catch-all redirect to prevent blank screen on unmatched routes */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </DataModeProvider>
    </AuthProvider>
  );
}