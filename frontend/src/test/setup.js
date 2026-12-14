// Runs before every test file (see vite.config.js -> test.setupFiles).
// Adds DOM matchers such as toBeInTheDocument() and toHaveTextContent().
import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';

// Unmount whatever a test rendered so tests do not leak into each other.
afterEach(() => cleanup());
