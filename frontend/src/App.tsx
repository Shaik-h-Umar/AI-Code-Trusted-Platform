import { Routes, Route } from 'react-router-dom';
import { Layout } from '@/components/layout/Layout';
import { Overview } from '@/pages/Overview';
import { Runs } from '@/pages/Runs';
import { RunDetail } from '@/pages/RunDetail';
import { Repositories } from '@/pages/Repositories';
import { Landing } from '@/pages/Landing';
import { DataModeProvider } from '@/contexts/DataModeContext';

export function App() {
  return (
    <DataModeProvider>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route element={<Layout />}>
          <Route path="/overview" element={<Overview />} />
          <Route path="/runs" element={<Runs />} />
          <Route path="/runs/:runId" element={<RunDetail />} />
          <Route path="/repositories" element={<Repositories />} />
        </Route>
      </Routes>
    </DataModeProvider>
  );
}