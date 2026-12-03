require('dotenv').config();
const express = require('express');
const cors = require('cors');
const helmet = require('helmet');
const rateLimit = require('express-rate-limit');
const app = express();
app.use(helmet());
app.use(cors({ origin: process.env.CORS_ORIGINS_ARRAY || 'http://localhost:3000', credentials: true }));
const limiter = rateLimit({ windowMs: parseInt(process.env.RATE_LIMIT_WINDOW_MS||'900000',10), max: parseInt(process.env.RATE_LIMIT_MAX||'100',10), standardHeaders: true, legacyHeaders: false });
app.use(express.json({limit:'10kb'}));
app.use(express.urlencoded({extended:false, limit:'10kb'}));
app.get('/health', (req, res) => res.json({status:'healthy', service:process.env.APP_NAME||'AccessPath AI Backend', version:process.env.APP_VERSION||'0.1.0', environment:process.env.ENVIRONMENT||'development', timestamp:new Date().toISOString()}));
app.get('/', (req, res) => res.json({message:process.env.APP_NAME||'AccessPath AI Backend', version:process.env.APP_VERSION||'0.1.0'}));
app.post('/api/scans', (req, res) => {
  const {website_url} = req.body;
  if (!website_url) return res.status(400).json({error:'validation_error', message:'website_url required'});
  const scanId = website_url.replace(/[^a-z0-9]/gi,'').substring(0,16)||'scan-unknown';
  res.status(201).json({scanId, status:'pending', website_url, progress:0, findingsCount:0, message:'Scan submission accepted - scanner integration in PR 3'});
});
app.get('/api/scans/:scan_id', (req, res) => {
  const {scan_id} = req.params;
  res.json({scanId: scan_id, status:'pending', progress:0, findingsCount:0, issueTypes: [], message:'Scan status endpoint - scanner integration in PR 3'});
});
app.post('/api/projects', (req, res) => {
  const {name, website_url} = req.body;
  if (!name || !website_url) return res.status(400).json({error:'validation_error', message:'name and website_url required'});
  res.status(201).json({projectId: 'proj-'+Date.now().toString(36)+'-'+Math.random().toString(36).substring(2,9), status:'pending', name, website_url, message:'Project registration accepted - database integration in PR 2'});
});
app.post('/api/investigate', (req, res) => {
  const {findings} = req.body;
  if (!findings || !Array.isArray(findings)) return res.status(400).json({error:'validation_error', message:'findings array required'});
  res.json({investigationId: 'inv-'+Date.now(), findings, status:'pending', investigatedCount: findings.length, message:'Investigation endpoint - Python investigator integration in PR 3'});
});
app.get('/api/issues', (req, res) => res.json({issues:[], total:0, filters:{scan_id:req.query.scan_id, severity:req.query.severity, status:req.query.status}, message:'Issues list endpoint - database integration in PR 4'}));
app.get('/api/issues/:issue_id', (req, res) => {
  const {issue_id} = req.params;
  res.json({id: issue_id, type:'button-name-missing', severity:'high', element:'#submit-btn', html:'<button>Submit</button>', root_cause:'Button has no accessible name', status:'investigated', message:'Issue details endpoint - database integration in PR 4'});
});
app.get('/api/remediation/status/:request_id', async (req, res) => {
  const {request_id} = req.params;
  try {
    const fetch = (await import('node-fetch')).default;
    const response = await fetch.default(process.env.REMEDIATION_SERVICE_URL + '/status/' + request_id, {timeout: parseInt(process.env.SERVICE_TIMEOUT_MS||'30000',10)});
    if (!response.ok) return res.status(response.status).json({error:'remediation_service_error', message:'Python Remediation service returned an error'});
    const data = await response.json();
    res.json(data);
  } catch (error) {
    res.status(504).json({error:'service_timeout', message:'Python Remediation service request timed out'});
  }
});
app.use((req, res) => res.status(404).json({error:'not_found', message:`${req.method} ${req.originalUrl} not found`}));
app.listen(8080, () => console.log('Listening on 8080'));
module.exports = app;