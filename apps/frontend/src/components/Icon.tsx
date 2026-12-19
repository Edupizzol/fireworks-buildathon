import type { SVGProps } from 'react';

const PATHS = {
  check: 'M4 10.5l3.5 3.5L16 5.5',
  x: 'M5.5 5.5l9 9M14.5 5.5l-9 9',
  notEqual: 'M4 8h12M4 12.5h12M13 4.5L7 16',
  equal: 'M4 8h12M4 12.5h12',
  chevron: 'M7.5 5l5 5-5 5',
  split: 'M10 3v5M10 8l-5 5v4M10 8l5 5v4',
  info: 'M10 9v5M10 6.25v.01M17 10a7 7 0 11-14 0 7 7 0 0114 0z',
  arrowDown: 'M10 4v12M5.5 11.5L10 16l4.5-4.5',
  arrowRight: 'M4 10h12M11.5 5.5L16 10l-4.5 4.5',
  download: 'M10 3.5v9M6 8.5l4 4 4-4M4 16.5h12',
  undo: 'M7.5 5L4 8.5 7.5 12M4 8.5h7.5a4.5 4.5 0 010 9H9',
  flask: 'M8 3h4M8.5 3v5L4.5 15a1.5 1.5 0 001.3 2.2h8.4a1.5 1.5 0 001.3-2.2L11.5 8V3',
} as const;

export type IconName = keyof typeof PATHS;

type Props = Omit<SVGProps<SVGSVGElement>, 'name'> & { name: IconName; size?: number };

/** Decorative stroke icon. Always pair with visible text or an accessible label. */
export function Icon({ name, size = 16, ...rest }: Props) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      className="icon"
      {...rest}
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
