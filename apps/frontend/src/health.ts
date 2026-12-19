import { useEffect, useState } from 'react';

const backendUrl = import.meta.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000';

export type HealthState = 'checking' | 'healthy' | 'unavailable';

export function healthLabel(state: HealthState): string {
  if (state === 'healthy') return 'Backend is healthy.';
  if (state === 'unavailable') return 'Backend unavailable. Static examples remain available.';
  return 'Checking backend…';
}

/** Preserve the CS-07 health-check smoke behavior while keeping the workbench static. */
export function useBackendHealth(): HealthState {
  const [state, setState] = useState<HealthState>('checking');

  useEffect(() => {
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]);

    async function checkHealth() {
      try {
        const response = await fetch(new URL('/health', backendUrl), { signal });
        if (!response.ok) throw new Error(`Health check returned ${response.status}`);
        const health = (await response.json()) as { status?: unknown };
        if (health?.status !== 'ok') throw new Error('Unexpected health response');
        if (!controller.signal.aborted) setState('healthy');
      } catch {
        if (!controller.signal.aborted) setState('unavailable');
      }
    }

    void checkHealth();
    return () => controller.abort();
  }, []);

  return state;
}
