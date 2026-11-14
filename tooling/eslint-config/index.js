/**
 * Shared ESLint flat config for CoreBase.
 *
 * Retained for the frontend/browser TypeScript path (ADR-0002, ADR-0017):
 * there is currently no backend TypeScript in the repository. Architecture
 * boundaries (INV-01/02/04/11/20) are enforced by the Python boundary checker
 * (tooling/python/boundary_check) for Python sources; the no-restricted-syntax
 * rule below keeps country/industry identifiers out of any generic JS/TS
 * sources as a fast first line of defense.
 */
import js from '@eslint/js';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  {
    ignores: [
      '**/dist/**',
      '**/node_modules/**',
      '**/build/**',
      '**/.data/**',
      '**/coverage/**',
      '**/.venv/**',
      '**/__pycache__/**',
    ],
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    rules: {
      'no-console': ['warn', { allow: ['warn', 'error'] }],
      eqeqeq: ['error', 'always'],
      'no-restricted-syntax': [
        'error',
        {
          selector: 'Literal[value=/corebase\\.localization\\.|corebase\\.industry\\./]',
          message:
            'Country/industry identifiers do not belong in generic source (INV-01/INV-02); use pack contributions.',
        },
      ],
    },
  },
  {
    files: ['**/*.test.ts', '**/*.test.tsx', 'tooling/**/*.ts'],
    rules: {
      'no-console': 'off',
    },
  },
);
