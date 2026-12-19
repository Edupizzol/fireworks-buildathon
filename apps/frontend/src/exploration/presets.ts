// Text only: loading a preset never loads a specification, result or decision.
export const presets = [
  { label: 'Grade rounding', text: 'Students pass with a minimum grade of 7.0. Grades are rounded to one decimal place.' },
  { label: 'Checkout', text: 'Members get an extra 10% off. All orders over $100 get 20% off and free shipping. Otherwise shipping costs $10.' },
  { label: 'Overtime / bonus', text: 'An overtime hour earns a 50% premium. Weekend hours earn an extra 20%.' },
] as const;
