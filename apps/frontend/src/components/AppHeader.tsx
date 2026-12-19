import { healthLabel, type HealthState } from '../health.ts';
import { Icon } from './Icon.tsx';

export function AppHeader({ health }: { health: HealthState }) {
  return (
    <header className="app-header">
      <div className="app-header__brand">
        <div className="brand-mark" aria-hidden="true">
          <Icon name="notEqual" size={18} />
        </div>
        <div className="app-header__titles">
          <h1>CounterSpec</h1>
          <p className="app-header__subtitle">Same requirement, same input, different outcomes.</p>
        </div>
      </div>
      <div className="app-header__meta">
        <span className="mode-badge" title="Verified snapshot from committed CSL fixtures. No live extraction runs on this page.">
          <Icon name="flask" size={14} />
          Static example mode
        </span>
        <span className={`health-pill health-pill--${health}`} role="status" title={healthLabel(health)}>
          <span className="health-pill__dot" aria-hidden="true" />
          <span className="health-pill__text">{healthLabel(health)}</span>
        </span>
      </div>
    </header>
  );
}
