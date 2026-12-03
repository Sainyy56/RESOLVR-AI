const form = document.querySelector('#scan');
const status = document.querySelector('#status');
const findings = document.querySelector('#findings');

async function json(path, options) {
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.message || result.error || 'Request failed.');
  return result;
}

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = form.querySelector('button');
  button.disabled = true;
  findings.replaceChildren();
  status.textContent = 'Starting scan…';
  try {
    let scan = await json('/api/scans', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ website_url: document.querySelector('#url').value }),
    });
    const id = encodeURIComponent(scan.scanId);
    for (let attempt = 0; ['pending', 'running'].includes(scan.status) && attempt < 100; attempt += 1) {
      status.textContent = scan.status === 'pending' ? 'Scan queued…' : 'Scanning the approved site…';
      await new Promise((resolve) => setTimeout(resolve, 1000));
      scan = await json('/api/scans/' + id);
    }
    if (scan.status === 'failed') throw new Error(scan.error);
    if (['pending', 'running'].includes(scan.status)) throw new Error('The scan did not finish in time.');
    const { issues } = await json('/api/issues?scan_id=' + id);
    status.textContent = `${scan.status === 'partial' ? 'Partial scan' : 'Scan completed'}. ${issues.length} findings.`;
    for (const finding of issues) {
      const item = document.createElement('li');
      const rule = document.createElement('strong');
      rule.textContent = finding.rule_id;
      const detail = document.createElement('p');
      detail.textContent = finding.analysis?.root_cause || 'Manual review needed.';
      const location = document.createElement('small');
      location.textContent = finding.page_url + ' · ' + JSON.stringify(finding.node.target);
      item.append(rule, detail, location);
      findings.append(item);
    }
  } catch (error) {
    status.textContent = 'Could not show results. ' + error.message;
  } finally {
    button.disabled = false;
  }
});
