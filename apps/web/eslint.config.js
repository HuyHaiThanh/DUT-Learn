import js from '@eslint/js';
import tseslint from 'typescript-eslint';
import globals from 'globals';
import hooks from 'eslint-plugin-react-hooks';

export default tseslint.config(
  { ignores: ['dist', 'dist-e2e', 'test-results', 'playwright-report', '.npm-cache'] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  { files: ['**/*.{ts,tsx}'], languageOptions: { globals: globals.browser },
    plugins: { 'react-hooks': hooks }, rules: hooks.configs.recommended.rules },
  { files: ['e2e/**/*.ts', 'playwright.config.ts', 'vite.config.ts'], languageOptions: { globals: globals.node } },
);
