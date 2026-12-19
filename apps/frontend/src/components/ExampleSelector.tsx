import { useRef, type KeyboardEvent } from 'react';

export type ExampleOption = Readonly<{ id: string; label: string; summary: string }>;

type Props = {
  examples: readonly ExampleOption[];
  activeId: string;
  onChange: (id: string) => void;
};

export function ExampleSelector({ examples, activeId, onChange }: Props) {
  const buttons = useRef<Array<HTMLButtonElement | null>>([]);

  function handleKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = examples.length - 1;
    let next: number | null = null;
    if (event.key === 'ArrowRight') next = index === last ? 0 : index + 1;
    if (event.key === 'ArrowLeft') next = index === 0 ? last : index - 1;
    if (event.key === 'Home') next = 0;
    if (event.key === 'End') next = last;
    if (next === null) return;
    event.preventDefault();
    onChange(examples[next].id);
    buttons.current[next]?.focus();
  }

  return (
    <div className="example-tabs" role="tablist" aria-label="Example fixtures">
      {examples.map((example, index) => {
        const active = example.id === activeId;
        return (
          <button
            key={example.id}
            ref={element => { buttons.current[index] = element; }}
            type="button"
            role="tab"
            id={`example-tab-${example.id}`}
            aria-selected={active}
            aria-controls="example-panel"
            tabIndex={active ? 0 : -1}
            className={`example-tab${active ? ' is-active' : ''}`}
            data-active={active ? 'true' : undefined}
            onClick={() => onChange(example.id)}
            onKeyDown={event => handleKeyDown(event, index)}
          >
            <span className="example-tab__label">{example.label}</span>
            <span className="example-tab__summary">{example.summary}</span>
          </button>
        );
      })}
    </div>
  );
}
