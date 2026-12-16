/**
 * Full-page screenshots of every page, for reviews and the README.
 *
 *   npm run build          # make sure dist/ is fresh
 *   npm run screenshots    # writes PNGs to frontend/screenshots/
 *
 * What it does:
 *   1. Builds dist/ if it does not exist yet.
 *   2. Starts `vite preview` (serves dist/) on a free port.
 *   3. Opens each page in headless Chromium at deviceScaleFactor 2, waits
 *      for the page's data to load (the [data-ready] attribute), and saves a
 *      full-page PNG. Also saves dark-mode and phone-width shots of Home and
 *      Evidence so both colour schemes get looked at.
 *   4. Stops the preview server.
 *
 * Playwright is NOT a project dependency: this uses a globally installed
 * `playwright` package (with its Chromium). If the normal import fails we
 * look in the global npm folder (`npm root -g`).
 */
import { spawn, execSync } from 'node:child_process';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const OUT = path.join(ROOT, 'screenshots');

/** Pages to capture: [file name, hash route, options]. Add rows here. */
const SHOTS = [
  ['home', '#/', {}],
  ['verify', '#/verify', {}],
  ['evidence', '#/evidence', {}],
  ['cross-venue', '#/cross-venue', {}],
  ['attacks', '#/attacks', {}],
  ['method', '#/method', {}],
  ['home-dark', '#/', { colorScheme: 'dark' }],
  ['evidence-dark', '#/evidence', { colorScheme: 'dark' }],
  ['home-mobile', '#/', { width: 390, height: 844 }],
];

async function loadPlaywright() {
  try {
    return await import('playwright');
  } catch {
    const candidates = ['/usr/lib/node_modules', '/usr/local/lib/node_modules'];
    try {
      candidates.unshift(execSync('npm root -g', { encoding: 'utf8' }).trim());
    } catch {
      /* npm not on PATH; fall through to the fixed guesses */
    }
    for (const dir of candidates) {
      try {
        const require = createRequire(path.join(dir, 'noop.js'));
        return require('playwright');
      } catch {
        /* try next */
      }
    }
    throw new Error('Could not find the "playwright" package (tried local import and global npm folders).');
  }
}

/** Ask the OS for a free TCP port so we never clash with a running dev server. */
function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
    srv.on('error', reject);
  });
}

/** Start `vite preview` and resolve once it prints its URL. */
function startPreview(port) {
  const vite = path.join(ROOT, 'node_modules', 'vite', 'bin', 'vite.js');
  const child = spawn(process.execPath, [vite, 'preview', '--port', String(port), '--strictPort', '--host', '127.0.0.1'], {
    cwd: ROOT,
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('vite preview did not start within 20 s')), 20000);
    const onData = (buf) => {
      if (String(buf).includes(`${port}`)) {
        clearTimeout(timer);
        resolve(child);
      }
    };
    child.stdout.on('data', onData);
    child.stderr.on('data', (b) => process.stderr.write(b));
    child.on('exit', (code) => reject(new Error(`vite preview exited early (code ${code})`)));
  });
}

async function main() {
  if (!fs.existsSync(path.join(ROOT, 'dist', 'index.html'))) {
    console.log('dist/ not found, running vite build…');
    execSync('npm run build', { cwd: ROOT, stdio: 'inherit' });
  }
  fs.mkdirSync(OUT, { recursive: true });

  const { chromium } = await loadPlaywright();
  const port = await freePort();
  const server = await startPreview(port);
  const browser = await chromium.launch();
  try {
    for (const [name, hash, opts] of SHOTS) {
      const context = await browser.newContext({
        viewport: { width: opts.width ?? 1280, height: opts.height ?? 900 },
        deviceScaleFactor: 2,
        colorScheme: opts.colorScheme ?? 'light',
      });
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', (e) => errors.push(e.message));
      page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));

      await page.goto(`http://127.0.0.1:${port}/${hash}`, { waitUntil: 'networkidle' });
      // each page sets data-ready once its JSON has loaded (or failed)
      await page.waitForSelector('[data-ready="true"]', { timeout: 10000 });
      const file = path.join(OUT, `${name}.png`);
      await page.screenshot({ path: file, fullPage: true });
      console.log(`saved ${path.relative(ROOT, file)}${errors.length ? `  (page errors: ${errors.join(' | ')})` : ''}`);
      await context.close();
    }
  } finally {
    await browser.close();
    server.kill();
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
