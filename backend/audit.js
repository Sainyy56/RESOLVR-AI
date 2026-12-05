const { execFile } = require('node:child_process');
const { promisify } = require('node:util');
const { resolve } = require('node:path');

const exec = promisify(execFile);
const root = resolve(__dirname, '..');

async function audit(url, scanOptions = {}) {
  const timeout = Number(process.env.INVESTIGATOR_TIMEOUT_MS ?? 30000);
  if (!Number.isInteger(timeout) || timeout < 1 || timeout > 2147483647) {
    throw new Error('INVESTIGATOR_TIMEOUT_MS must be a positive timer interval.');
  }
  const { scan_site } = await import('../scanner/dist/index.js');
  const scan = await scan_site({ url, maxPages: 6, totalTimeout: 60_000, ...scanOptions });
  if (!scan.scannedPages) throw new Error('No pages were scanned');

  const env = { ...process.env, PYTHONPATH: resolve(root, 'investigator'), PYTHONDONTWRITEBYTECODE: '1' };
  delete env.RESOLVR_REVIEW_PASSWORD;
  const child = exec(process.env.RESOLVR_PYTHON || 'python3', ['backend/investigate_scan.py'], {
    cwd: root,
    env,
    timeout,
    maxBuffer: 16 * 1024 * 1024,
  });
  const finished = child.child;
  finished.stdin.on('error', () => {});
  finished.stdin.end(JSON.stringify(scan));
  const { stdout } = await child;
  return { findings: JSON.parse(stdout), scannedPages: scan.scannedPages, failedPages: scan.failedPages, timedOut: scan.timedOut };
}

module.exports = { audit };
