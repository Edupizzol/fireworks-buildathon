import { lazy, StrictMode, Suspense } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App.tsx';
import './styles.css';

const StaticExamples = lazy(() => import('./StaticExamples.tsx'));
const offline = new URLSearchParams(window.location.search).get('view') === 'fixtures';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={<p>Loading offline fixtures…</p>}>
      {offline ? <StaticExamples /> : <App />}
    </Suspense>
  </StrictMode>,
);
