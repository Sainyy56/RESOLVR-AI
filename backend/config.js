/* Configuration management for AccessPath AI Backend (Node.js + Express).

Reads settings from .env file and provides defaults appropriate
for development and production environments.
*/

require('dotenv').config();

// Application settings
const APP_NAME = process.env.APP_NAME || 'AccessPath AI Backend';
const APP_VERSION = process.env.APP_VERSION || '0.1.0';
const DEBUG = process.env.DEBUG || false;
const ENVIRONMENT = process.env.ENVIRONMENT || 'development';

// Database configuration (PostgreSQL)
const DATABASE_URL = process.env.DATABASE_URL || 'postgresql://postgres@localhost:5432/accesspath';

// Python service URLs (inter-service communication)
const REMEDIATION_SERVICE_URL = process.env.REMEDIATION_SERVICE_URL || 'http://localhost:8000';
const INVESTIGATOR_SERVICE_URL = process.env.INVESTIGATOR_SERVICE_URL || 'http://localhost:8001';
const SCANNER_SERVICE_URL = process.env.SCANNER_SERVICE_URL || 'http://localhost:8002';

// CORS configuration
const CORS_ORIGINS = process.env.CORS_ORIGINS || 'http://localhost:3000';
const CORS_ORIGINS_ARRAY = CORS_ORIGINS.split(',').map(o => o.trim()).filter(o => o);

// Rate limiting
const RATE_LIMIT_WINDOW_MS = parseInt(process.env.RATE_LIMIT_WINDOW_MS || '900000', 10); // 15 minutes
const RATE_LIMIT_MAX = parseInt(process.env.RATE_LIMIT_MAX || '100', 10); // 100 requests per window

// Timeouts for inter-service communication (milliseconds)
const SERVICE_TIMEOUT_MS = parseInt(process.env.SERVICE_TIMEOUT_MS || '30000', 10); // 30 seconds

// Validate critical configuration
if (!DATABASE_URL) {
  console.error('⚠️  WARNING: DATABASE_URL is not set');
}
if (!REMEDIATION_SERVICE_URL) {
  console.error('⚠️  WARNING: REMEDIATION_SERVICE_URL is not set');
}

module.exports = {
  APP_NAME,
  APP_VERSION,
  DEBUG,
  ENVIRONMENT,
  DATABASE_URL,
  REMEDIATION_SERVICE_URL,
  INVESTIGATOR_SERVICE_URL,
  SCANNER_SERVICE_URL,
  CORS_ORIGINS,
  CORS_ORIGINS_ARRAY,
  RATE_LIMIT_WINDOW_MS,
  RATE_LIMIT_MAX,
  SERVICE_TIMEOUT_MS,
};