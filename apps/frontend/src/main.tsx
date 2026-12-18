import { StrictMode, useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';

const backendUrl = import.meta.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000';

function App() {
  const [status, setStatus] = useState('Checking backend…');

  useEffect(() => {
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(5000)]);

    async function checkHealth() {
      try {
        const response = await fetch(new URL('/health', backendUrl), { signal });
        if (!response.ok) throw new Error(`Health check returned ${response.status}`);
        const health = (await response.json()) as { status?: unknown };
        if (health?.status !== 'ok') throw new Error('Unexpected health response');
        if (!controller.signal.aborted) setStatus('Backend is healthy.');
      } catch {
        if (!controller.signal.aborted) {
          setStatus('Backend unavailable. Check that it is running, then reload.');
        }
      }
    }

    void checkHealth();
    return () => controller.abort();
  }, []);

  return (
    <main>
      <h1>CounterSpec</h1>
      <p role="status">{status}</p>
    </main>
  );
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
