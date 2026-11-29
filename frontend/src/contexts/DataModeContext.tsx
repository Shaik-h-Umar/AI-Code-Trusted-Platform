import { createContext, useContext, useState, useEffect, ReactNode, useCallback } from 'react';
import { subscribeToModeChange, getDataMode, setDataMode } from '@/api/unifiedClient';
import type { DataMode } from '@/api/unifiedClient';

interface DataModeContextType {
  mode: DataMode;
  setMode: (mode: DataMode) => void;
  toggleMode: () => void;
}

const DataModeContext = createContext<DataModeContextType | undefined>(undefined);

export function DataModeProvider({ children }: { children: ReactNode }) {
  const [mode, setModeState] = useState<DataMode>(() => {
    if (typeof window !== 'undefined') {
      const stored = localStorage.getItem('dataMode') as DataMode | null;
      if (stored === 'live' || stored === 'demo') return stored;
    }
    return getDataMode();
  });

  const setMode = useCallback((newMode: DataMode) => {
    setDataMode(newMode);
    setModeState(newMode);
    localStorage.setItem('dataMode', newMode);
    // Trigger refetch by dispatching a custom event that hooks can listen to
    window.dispatchEvent(new CustomEvent('data-mode-changed', { detail: newMode }));
  }, []);

  const toggleMode = useCallback(() => {
    setMode(mode === 'live' ? 'demo' : 'live');
  }, [mode, setMode]);

  useEffect(() => {
    const unsubscribe = subscribeToModeChange(() => {
      const newMode = getDataMode();
      setModeState(newMode);
    });
    return unsubscribe;
  }, []);

  return (
    <DataModeContext.Provider value={{ mode, setMode, toggleMode }}>
      {children}
    </DataModeContext.Provider>
  );
}

export function useDataModeContext() {
  const context = useContext(DataModeContext);
  if (!context) {
    throw new Error('useDataModeContext must be used within a DataModeProvider');
  }
  return context;
}