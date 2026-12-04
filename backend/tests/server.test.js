/* Tests for RESOLVR-AI Backend Server (Node.js + Express).

Covers the main application instance, health check endpoint,
error handling, and basic configuration loading.
*/

jest.mock('../audit', () => ({
  audit: jest.fn(async () => ({
    findings: [{ finding_id: 'finding-id', rule_id: 'button-name', remediation: {} }],
    failedPages: 0,
    timedOut: false,
  })),
}));
process.env.RESOLVR_SCAN_ORIGIN = 'http://127.0.0.1:8000';
const app = require('../server');
const request = require('supertest');

const client = request.agent(app);

describe('RESOLVR-AI Backend Server', () => {
  describe('Health Endpoint', () => {
    it('should return healthy status', async () => {
      const response = await client.get('/health').expect(200);
      expect(response.body.status).toBe('healthy');
      expect(response.body.service).toBeDefined();
      expect(response.body.version).toBeDefined();
      expect(response.body.environment).toBeDefined();
    });

    it('should include service name', async () => {
      const response = await client.get('/health').expect(200);
      expect(response.body.service).toBe('RESOLVR-AI Backend');
    });

    it('should include version', async () => {
      const response = await client.get('/health').expect(200);
      expect(response.body.version).toBe('0.1.0');
    });
  });

  describe('Root Endpoint', () => {
    it('should return welcome message', async () => {
      const response = await client.get('/').expect(200);
      expect(response.body.message).toBeDefined();
      expect(response.body.version).toBeDefined();
    });
  });

  describe('Error Handling', () => {
    it('should return 404 for non-existent routes', async () => {
      const response = await client.get('/nonexistent').expect(404);
      expect(response.body.error).toBe('not_found');
    });

    it('should handle missing required fields', async () => {
      const response = await client.post('/api/scans').send({}).expect(400);
      expect(response.body.error).toBe('validation_error');
    });
  });

  describe('Configuration', () => {
    it('should have DATABASE_URL configured', () => {
      const config = require('../config');
      expect(config.DATABASE_URL).toBeDefined();
    });

    it('should have remediation service URL', async () => {
      const config = require('../config');
      expect(config.REMEDIATION_SERVICE_URL).toBeDefined();
    });
  });

  it('persists a scan and serves its findings', async () => {
    const created = await client.post('/api/scans').send({
      website_url: 'http://127.0.0.1:8000/index.html',
    }).expect(201);
    const id = created.body.scanId;
    expect(created.body.status).toBe('pending');
    const scan = await client.get('/api/scans/' + id).expect(200);
    expect(scan.body.status).toBe('completed');
    const findings = await client.get('/api/issues?scan_id=' + id).expect(200);
    expect(findings.body.issues[0].rule_id).toBe('button-name');
  });

  it('rejects a URL outside the configured origin', async () => {
    await client.post('/api/scans').send({
      website_url: 'http://127.0.0.1:8001/index.html',
    }).expect(400);
  });

  it('blocks a rejected source patch and redacts unexpected preview errors', async () => {
    const previewSetting = process.env.RESOLVR_DEMO_PREVIEW;
    process.env.RESOLVR_DEMO_PREVIEW = '1';
    const log = jest.spyOn(console, 'error').mockImplementation(() => {});
    const upstream = jest.spyOn(global, 'fetch')
      .mockResolvedValueOnce({ ok: true, json: async () => ({ request_id: 'redaction-test' }) })
      .mockResolvedValueOnce({
        ok: true, json: async () => ({ approval_status: 'rejected', changes: [] }),
      })
      .mockRejectedValueOnce(new Error('synthetic-sensitive-value'));
    try {
      const { body } = await client.post('/api/scans').send({
        website_url: 'http://127.0.0.1:8000/index.html',
      }).expect(201);
      await client.post('/api/scans/' + body.scanId + '/proposals')
        .send({ finding_id: 'finding-id' }).expect(200);
      await client.post('/api/remediation/redaction-test/apply-demo').send({}).expect(409);
      const response = await client.post('/api/remediation/redaction-test/preview-rescan')
        .send({}).expect(422);
      expect(response.text).not.toContain('synthetic-sensitive-value');
      expect(log.mock.calls).toEqual([['Patched demo preview rescan failed.']]);
    } finally {
      upstream.mockRestore();
      log.mockRestore();
      if (previewSetting === undefined) delete process.env.RESOLVR_DEMO_PREVIEW;
      else process.env.RESOLVR_DEMO_PREVIEW = previewSetting;
    }
  });

  describe('Rate Limiting', () => {
    it('should apply rate limiting to API routes', async () => {
      const response = await client.get('/api/scans/unknown').expect(404);
      expect(Number(response.headers['ratelimit-limit'])).toBeGreaterThan(0);
    });
  });
});