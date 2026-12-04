const express = require('express');
const { once } = require('node:events');
const { lstatSync, mkdtempSync, readFileSync, realpathSync, renameSync, rmSync, writeFileSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { randomUUID } = require('node:crypto');
const { join, resolve } = require('node:path');
const { audit } = require('./audit');

const demoRoot = realpathSync(resolve(__dirname, '../demo-website'));

function prepareDemoPatch(scanUrl, findingUrl, change) {
  const start = new URL(scanUrl);
  const page = new URL(findingUrl);
  const pathname = page.pathname === '/' ? '/index.html' : page.pathname;
  if (page.origin !== start.origin || !/^\/[a-z]+\.html$/.test(pathname)) {
    throw new Error('The finding does not map to a demo HTML page.');
  }

  const path = join(demoRoot, pathname);
  const stat = lstatSync(path);
  if (!stat.isFile() || realpathSync(path) !== path) throw new Error('Invalid demo source path.');
  const source = readFileSync(path, 'utf8');
  const { original_code: original, modified_code: modified } = change;
  const index = source.indexOf(original);
  if (!original || typeof modified !== 'string' || index < 0 ||
      source.indexOf(original, index + 1) !== -1) {
    throw new Error('The original snippet must match exactly once in the demo source.');
  }
  if (original === modified) throw new Error('The proposed patch has no changes.');
  const patched = source.slice(0, index) + modified + source.slice(index + original.length);
  return { start, pathname, path, source, patched, mode: stat.mode & 0o777 };
}

function applyDemoPatch(scanUrl, findingUrl, change) {
  const { pathname, path, source, patched, mode } = prepareDemoPatch(scanUrl, findingUrl, change);
  const backupDir = mkdtempSync(join(tmpdir(), 'resolvr-demo-backup-'));
  const backupPath = join(backupDir, pathname.slice(1));
  writeFileSync(backupPath, source, { flag: 'wx', mode: 0o600 });
  const staged = join(demoRoot, '.patch-' + randomUUID());
  try {
    writeFileSync(staged, patched, { flag: 'wx', mode });
    if (realpathSync(path) !== path || readFileSync(path, 'utf8') !== source) {
      throw new Error('Demo source changed during application.');
    }
    renameSync(staged, path);
  } finally {
    rmSync(staged, { force: true });
  }
  return { applied: true, file: 'demo-website' + pathname, backupPath };
}

async function rescanDemo(scanUrl, findingUrl, change) {
  const { start, pathname, patched } = prepareDemoPatch(scanUrl, findingUrl, change);

  const preview = express();
  preview.use((req, res, next) => {
    if (['GET', 'HEAD'].includes(req.method) &&
        (req.path === pathname || (pathname === '/index.html' && req.path === '/'))) {
      return res.type('html').send(patched);
    }
    next();
  });
  preview.use(express.static(demoRoot));
  const server = preview.listen(0, '127.0.0.1');
  await once(server, 'listening');
  try {
    const url = new URL(start.pathname + start.search, `http://127.0.0.1:${server.address().port}`);
    return await audit(url.href);
  } finally {
    await new Promise((done) => server.close(done));
  }
}

module.exports = { rescanDemo, applyDemoPatch };
