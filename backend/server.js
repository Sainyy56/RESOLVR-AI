const { resolve } = require('node:path');
require('dotenv').config({ path: [resolve(process.cwd(), '.env'), resolve(__dirname, '../.env')] });
const express = require('express');
const cors = require('cors');
const helmet = require('helmet');
const rateLimit = require('express-rate-limit');
const { randomUUID } = require('node:crypto');
const { DatabaseSync } = require('node:sqlite');
const { audit } = require('./audit');
const { rescanDemo, applyDemoPatch } = require('./preview');
const config = require('./config');
const app = express();
const db = new DatabaseSync(process.env.RESOLVR_DB_PATH || ':memory:');
db.exec(`
  CREATE TABLE IF NOT EXISTS scans (id TEXT PRIMARY KEY, url TEXT NOT NULL, status TEXT NOT NULL, evidence TEXT, error TEXT);
  CREATE TABLE IF NOT EXISTS proposals (id TEXT PRIMARY KEY, scan_id TEXT NOT NULL);
  CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL);
  UPDATE scans SET status = 'failed', error = 'Server stopped while the scan was active'
    WHERE status IN ('pending', 'running');
`);
const scanById = db.prepare('SELECT * FROM scans WHERE id = ?');
let running = false;

function approvedTarget(value) {
  if (typeof value !== 'string' || !process.env.RESOLVR_SCAN_ORIGIN) return null;
  try {
    const url = new URL(value);
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password ||
        url.origin !== new URL(process.env.RESOLVR_SCAN_ORIGIN).origin) return null;
    return url.href;
  } catch {
    return null;
  }
}

function scanResponse(row) {
  const evidence = row.evidence ? JSON.parse(row.evidence) : null;
  return {
    scanId: row.id,
    website_url: row.url,
    status: row.status,
    progress: ['completed', 'partial'].includes(row.status) ? 100 : 0,
    findingsCount: evidence?.findings.length || 0,
    failedPages: evidence?.failedPages || 0,
    demoPreviewEnabled: process.env.RESOLVR_DEMO_PREVIEW === '1',
    timedOut: evidence?.timedOut || false,
    error: row.error,
  };
}

app.use(helmet());
app.use(cors({ origin: process.env.CORS_ORIGINS_ARRAY || 'http://localhost:3000', credentials: true }));
const limiter = rateLimit({ windowMs: parseInt(process.env.RATE_LIMIT_WINDOW_MS||'900000',10), max: parseInt(process.env.RATE_LIMIT_MAX||'100',10), standardHeaders: true, legacyHeaders: false });
app.use(express.json({limit:'10kb'}));
app.use(express.urlencoded({extended:false, limit:'10kb'}));
app.get('/health', (req, res) => res.json({status:'healthy', service:process.env.APP_NAME||'RESOLVR-AI Backend', version:process.env.APP_VERSION||'0.1.0', environment:process.env.ENVIRONMENT||'development', timestamp:new Date().toISOString()}));
app.get('/', (req, res) => res.json({message:process.env.APP_NAME||'RESOLVR-AI Backend', version:process.env.APP_VERSION||'0.1.0'}));
app.use('/api', limiter);
app.use('/dashboard', express.static(resolve(__dirname, '../frontend')));
app.post('/api/scans', (req, res) => {
  const url = approvedTarget(req.body?.website_url);
  if (!url) return res.status(400).json({ error: 'validation_error', message: 'Supply an HTTP(S) URL within the configured scan origin.' });
  if (running) return res.status(409).json({ error: 'scan_busy' });
  const id = randomUUID();
  db.prepare("INSERT INTO scans (id, url, status) VALUES (?, ?, 'pending')").run(id, url);
  running = true;
  res.status(201).json(scanResponse(scanById.get(id)));
  setImmediate(async () => {
    try {
      db.prepare("UPDATE scans SET status = 'running' WHERE id = ?").run(id);
      const evidence = await audit(url);
      const status = evidence.failedPages || evidence.timedOut ? 'partial' : 'completed';
      db.prepare('UPDATE scans SET status = ?, evidence = ? WHERE id = ?').run(status, JSON.stringify(evidence), id);
    } catch {
      db.prepare("UPDATE scans SET status = 'failed', error = 'Scan or investigation failed' WHERE id = ?").run(id);
    } finally {
      running = false;
    }
  });
});
app.get('/api/scans/:scan_id', (req, res) => {
  const row = scanById.get(req.params.scan_id);
  if (!row) return res.status(404).json({ error: 'scan_not_found' });
  res.json(scanResponse(row));
});
app.post('/api/projects', (req, res) => {
  const { name, website_url } = req.body || {};
  const url = approvedTarget(website_url);
  if (typeof name !== 'string' || !name.trim() || !url) {
    return res.status(400).json({ error: 'validation_error' });
  }
  const id = randomUUID();
  db.prepare('INSERT INTO projects VALUES (?, ?, ?)').run(id, name.trim(), url);
  res.status(201).json({ projectId: id, name: name.trim(), website_url: url });
});
app.get('/api/issues', (req, res) => {
  const row = typeof req.query.scan_id === 'string' ? scanById.get(req.query.scan_id) : null;
  if (!row) return res.status(404).json({ error: 'scan_not_found' });
  const issues = row.evidence ? JSON.parse(row.evidence).findings : [];
  res.json({ issues, total: issues.length });
});
app.get('/api/issues/:issue_id', (req, res) => {
  const row = typeof req.query.scan_id === 'string' ? scanById.get(req.query.scan_id) : null;
  const issue = row?.evidence && JSON.parse(row.evidence).findings.find((item) =>
    item.finding_id === req.params.issue_id,
  );
  if (!issue) return res.status(404).json({ error: 'issue_not_found' });
  res.json(issue);
});
app.post('/api/investigate', (req, res) => {
  const row = typeof req.body?.scan_id === 'string' ? scanById.get(req.body.scan_id) : null;
  if (!row) return res.status(404).json({ error: 'scan_not_found' });
  res.json({ ...scanResponse(row), findings: row.evidence ? JSON.parse(row.evidence).findings : [] });
});
async function fetchRemediation(path, body) {
  const endpoint = config.REMEDIATION_SERVICE_URL.replace(/\/+$/, '');
  return fetch(endpoint + path, {
    ...(body === undefined ? {} : {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
    signal: AbortSignal.timeout(config.SERVICE_TIMEOUT_MS),
    redirect: 'error',
  });
}

async function remediationRequest(res, path, body, onSuccess) {
  try {
    const response = await fetchRemediation(path, body);
    if (!response.ok) return res.status(response.status).json({ error: 'remediation_service_error' });
    const data = await response.json();
    if (onSuccess) onSuccess(data);
    return res.json(data);
  } catch (error) {
    return res.status(error.name === 'TimeoutError' ? 504 : 502).json({ error: 'remediation_service_unavailable' });
  }
}

app.post('/api/remediation/:request_id/:demoAction(preview-rescan|apply-demo)', async (req, res) => {
  const applying = req.params.demoAction === 'apply-demo';
  if (!req.is('application/json')) return res.status(415).json({ error: 'json_required' });
  if (process.env.RESOLVR_DEMO_PREVIEW !== '1') {
    return res.status(503).json({ message: 'Demo preview is disabled on this server.' });
  }
  const id = req.params.request_id;
  const proposal = db.prepare('SELECT scan_id FROM proposals WHERE id = ?').get(id);
  if (!proposal) return res.status(404).json({ error: 'proposal_not_found' });
  if (running) return res.status(409).json({ error: 'scan_busy' });
  running = true;
  try {
    const upstream = await fetchRemediation('/status/' + encodeURIComponent(id));
    if (!upstream.ok) return res.status(upstream.status).json({ error: 'remediation_service_error' });
    const review = await upstream.json();
    const approved = review.approval_record?.approved_changes || [];
    const changes = review.changes.filter((change) => approved.includes(change.finding_id));
    if (review.approval_status !== 'approved' || changes.length !== 1) {
      return res.status(409).json({ message: 'Approve one proposed fix before using this demo action.' });
    }
    const row = scanById.get(proposal.scan_id);
    const before = JSON.parse(row.evidence);
    const [change] = changes;
    const finding = before.findings.find((item) => item.finding_id === change.finding_id);
    if (!finding) return res.status(409).json({ error: 'finding_not_found' });
    if (applying) {
      return res.json(applyDemoPatch(row.url, finding.page_url, change));
    }
    const after = await rescanDemo(row.url, finding.page_url, change);
    const matchingRule = (item) => item.rule_id === finding.rule_id &&
      new URL(item.page_url).pathname === new URL(finding.page_url).pathname;
    res.json({
      rule: finding.rule_id,
      before: before.findings.filter(matchingRule).length,
      after: after.findings.filter(matchingRule).length,
      totalFindings: after.findings.length,
      scannedPages: after.scannedPages,
      failedPages: after.failedPages,
      timedOut: after.timedOut,
    });
  } catch {
    if (applying) {
      console.error('Demo patch application failed.');
      return res.status(422).json({ message: 'Could not apply the approved patch. Verify that the demo source still contains exactly one copy of the original snippet.' });
    }
    console.error('Patched demo preview rescan failed.');
    res.status(422).json({ message: 'Could not rescan the patched demo. Check that the proposed snippet matches the bundled demo source exactly once.' });
  } finally {
    running = false;
  }
});

app.post('/api/scans/:scan_id/proposals', async (req, res) => {
  if (!req.is('application/json')) return res.status(415).json({ error: 'json_required' });
  const row = scanById.get(req.params.scan_id);
  if (!row) return res.status(404).json({ error: 'scan_not_found' });
  if (!row.evidence) return res.status(409).json({ error: 'scan_not_finished' });
  const finding = JSON.parse(row.evidence).findings.find((item) => item.finding_id === req.body?.finding_id);
  if (!finding?.remediation) return res.status(400).json({ error: 'finding_not_eligible' });

  return remediationRequest(res, '/remediate', { findings: [finding.remediation] }, (data) => {
    db.prepare('INSERT INTO proposals VALUES (?, ?)').run(data.request_id, row.id);
  });
});

app.get('/api/remediation/status/:request_id', (req, res) => {
  return remediationRequest(res, '/status/' + encodeURIComponent(req.params.request_id));
});

app.post('/api/remediation/:request_id/:decision', (req, res) => {
  if (!req.is('application/json')) return res.status(415).json({ error: 'json_required' });
  const { request_id: id, decision } = req.params;
  if (!['approve', 'reject'].includes(decision)) return res.status(404).json({ error: 'unknown_decision' });
  if (!db.prepare('SELECT id FROM proposals WHERE id = ?').get(id)) {
    return res.status(404).json({ error: 'proposal_not_found' });
  }
  return remediationRequest(res, '/' + decision + '/' + encodeURIComponent(id), {});
});
app.use((req, res) => res.status(404).json({error:'not_found', message:`${req.method} ${req.originalUrl} not found`}));
if (require.main === module) {
  const port = Number(process.env.PORT || 8080);
  app.listen(port, '127.0.0.1', () => console.log(`Listening on http://127.0.0.1:${port}`));
}
module.exports = app;
