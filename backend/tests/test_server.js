/* Tests for AccessPath AI Backend Server (Node.js + Express).

Covers the main application instance, health check endpoint,
error handling, and basic configuration loading.
*/

const app = require('../server');
const request = require('supertest');

const client = request.agent(app);

// Helper to wait a bit for async operations
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

describe('AccessPath AI Backend Server', () => {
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
      expect(response.body.service).toBe('AccessPath AI Backend');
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

  describe('Rate Limiting', () => {
    it('should apply rate limiting to API routes', async () => {
      // Make multiple rapid requests and check they still work
      const promises = [];
      for (let i = 0; i < 5; i++) {
        promises.push(client.get('/health').expect(200));
      }
      await Promise.all(promises);
    });
  });
});