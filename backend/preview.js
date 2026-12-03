const express = require('express');
const { once } = require('node:events');
const { readFile } = require('node:fs/promises');
const { join, resolve } = require('node:path');
const { audit } = require('./audit');

const demoRoot = resolve(__dirname, '../demo-website');

async function rescanDemo(scanUrl, findingUrl, change) {
  const start = new URL(scanUrl);
  const page = new URL(findingUrl);
  const pathname = page.pathname === '/' ? '/index.html' : page.pathname;
  if (page.origin !== start.origin || !/^\/[a-z]+\.html$/.test(pathname)) {
    throw new Error('The finding does not map to a demo HTML page.');
  }

  const source = await readFile(join(demoRoot, pathname), 'utf8');
  const { original_code: original, modified_code: modified } = change;
  const index = source.indexOf(original);
  if (!original || typeof modified !== 'string' || index < 0 ||
      source.indexOf(original, index + 1) !== -1) {
    throw new Error('The original snippet must match exactly once in the demo source.');
  }
  const patched = source.slice(0, index) + modified + source.slice(index + original.length);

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

module.exports = { rescanDemo };
