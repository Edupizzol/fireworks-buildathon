import type { ReactNode } from 'react';
import { Icon } from './Icon.tsx';

type Props = {
  title: string;
  hint?: string;
  defaultOpen?: boolean;
  children: ReactNode;
};

/** Native, keyboard-accessible progressive disclosure for secondary technical detail. */
export function Disclosure({ title, hint, defaultOpen = false, children }: Props) {
  return (
    <details className="detail-section" open={defaultOpen}>
      <summary>
        <Icon name="chevron" size={16} />
        <span className="detail-section__title">{title}</span>
        {hint ? <span className="detail-section__hint">{hint}</span> : null}
      </summary>
      <div className="detail-section__body">{children}</div>
    </details>
  );
}
