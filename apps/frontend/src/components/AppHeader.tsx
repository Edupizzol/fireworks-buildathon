import { healthLabel, type HealthState } from '../health.ts';

export function AppHeader({ health }: { health: HealthState }) {
  return (
    <header className="app-header">
      <div className="app-header__brand">
        <div className="brand-mark" aria-hidden="true">CS</div>
        <div>
          <h1>CounterSpec</h1>
          <p className="app-header__subtitle">Specification analysis workbench</p>
        </div>
      </div>
      <div className="app-header__meta">
        <span className="mode-badge">
          <span aria-hidden="true">◈</span>
          Static example mode
        </span>
        <span className="mode-badge mode-badge--quiet">CSL v1</span>
        <span className={`health-pill health-pill--${health}`} role="status">{healthLabel(health)}</span>
      </div>
    </header>
  );
}
