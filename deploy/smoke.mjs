import assert from 'node:assert/strict';
import { setTimeout as delay } from 'node:timers/promises';

const base = new URL(process.argv[2]);
const password = process.env.RESOLVR_REVIEW_PASSWORD;
assert(password, 'Set RESOLVR_REVIEW_PASSWORD in the shell');
const authorization = 'Basic ' + Buffer.from('reviewer:' + password).toString('base64');

async function request(path, { body, auth = true, status = 200, origin } = {}) {
  const headers = { ...(auth ? { authorization } : {}), ...(origin ? { origin } : {}) };
  if (body !== undefined) headers['content-type'] = 'application/json';
  const response = await fetch(new URL(path, base), {
    method: body === undefined ? 'GET' : 'POST',
    headers,
    body: JSON.stringify(body),
    redirect: 'error',
    signal: AbortSignal.timeout(100_000),
  });
  assert.equal(response.status, status, path);
  return response;
}

await request('/health', { auth: false });
await request('/dashboard/', { auth: false, status: 401 });
await request('/dashboard/');
const { demoUrl } = await (await request('/api/config')).json();
const demoPath = new URL(demoUrl).pathname;
const original = await (await request(demoPath, { auth: false })).text();
assert.match(original, /Welcome to CampusConnect/);
for (const page of ['register', 'events', 'library', 'services', 'contact']) {
  await request('/campusconnect/' + page + '.html', { auth: false });
}
await request('/campusconnect/campus.css', { auth: false });
await request('/api/scans', { body: { website_url: demoUrl }, auth: false, status: 401 });
await request('/api/scans', { body: { website_url: demoUrl }, origin: 'https://unapproved.invalid', status: 403 });
for (const target of ['http://127.0.0.1:8001/health', new URL('/api/config', demoUrl).href]) {
  await request('/api/scans', { body: { website_url: target }, status: 400 });
}

const { scanId } = await (await request('/api/scans', {
  body: { website_url: demoUrl }, status: 201,
})).json();
let scan;
const deadline = Date.now() + 100_000;
do {
  await delay(500);
  scan = await (await request('/api/scans/' + scanId)).json();
} while (['pending', 'running'].includes(scan.status) && Date.now() < deadline);
assert.equal(scan.status, 'completed');

const { findings } = await (await request('/api/investigate', { body: { scan_id: scanId } })).json();
const searchFindings = findings.filter((finding) =>
  finding.rule_id === 'button-name' && finding.node.target[0] === '#campus-search');
assert.equal(new Set(searchFindings.map((finding) => finding.page_url)).size, 6);
const finding = searchFindings.find((item) => item.page_url === demoUrl);
assert(finding?.remediation, 'The homepage search fixture must be present for this check');

const proposal = await (await request('/api/scans/' + scanId + '/proposals', {
  body: { finding_id: finding.finding_id },
})).json();
assert.equal(proposal.requires_approval, true);
const reviewPath = '/api/remediation/' + proposal.request_id;
await request(reviewPath + '/preview-rescan', { body: {}, status: 409 });
await request(reviewPath + '/apply-demo', { body: {}, status: 409 });
await request(reviewPath + '/approve', { body: {} });
const verified = await (await request(reviewPath + '/preview-rescan', { body: {} })).json();
assert.deepEqual([verified.rule, verified.before, verified.after, verified.scannedPages,
  verified.failedPages, verified.timedOut], ['button-name', 1, 0, 6, 0, false]);
assert.equal(await (await request(demoPath, { auth: false })).text(), original);
console.log('Six pages scanned. Approval required. Preview verified. Demo source preserved.');
console.log('Approved request ID for restart verification:', proposal.request_id);
