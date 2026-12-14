// Vite + Vitest configuration.
//
// - `base: './'` makes the built site work from any sub-path (GitHub Pages,
//   a static file server, opening dist/ behind a proxy). Data files are then
//   fetched relative to the page, see src/lib/data.js.
// - The `test` block configures Vitest: a fake browser (jsdom) and a setup
//   file that adds the extra `expect(...).toBeInTheDocument()` matchers.
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  base: './',
  plugins: [react()],
  server: { port: 5173 },
  preview: { port: 4173 },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.js'],
    include: ['src/**/*.test.{js,jsx}'],
  },
});
