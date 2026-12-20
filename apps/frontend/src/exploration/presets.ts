// Text only: loading a preset never loads a specification, result or decision, and never calls the backend.
// These are the exact requirements rehearsed live in docs/hackathon/DEMO.md (tests/e2e/workflow_cases.json);
// presets.test.ts keeps them byte-identical. Their names describe the requirement, not an expected result.
export const presets = [
  {
    id: 'checkout',
    label: 'Free-delivery cutoff',
    text: 'The basket total `subtotal` is an integer number of USD cents from 0 to 12740 inclusive. Return the Boolean `free_delivery` for baskets over 4375 USD cents; the checkout policy does not say whether exactly 4375 also qualifies.',
  },
  {
    id: 'grade',
    label: 'Pass mark with rounding',
    text: 'A `grade` ranges from 0.00 through 12.00 grade points in hundredths, inclusive. Round it to the nearest tenth with ties away from zero. Return the Boolean `passed` when the grade is at least 8.4; the policy does not say whether to compare the original or rounded grade.',
  },
] as const;

/** The committed offline fixture shown before analysis as a separate worked example (never as a live result). */
export const workedExampleId = 'education';
