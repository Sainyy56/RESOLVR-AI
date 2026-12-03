const form = document.querySelector('#scan');
const status = document.querySelector('#status');
const findings = document.querySelector('#findings');

async function json(path, options) {
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.message || result.error || 'Request failed.');
  return result;
}

function post(path, body) {
  return json(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

function addProposalControls(item, finding, scanId, demoPreviewEnabled) {
  const propose = document.createElement('button');
  propose.type = 'button';
  propose.textContent = 'Generate fix proposal';
  const reviewStatus = document.createElement('p');
  reviewStatus.setAttribute('role', 'status');
  item.append(propose, reviewStatus);

  propose.addEventListener('click', async () => {
    propose.disabled = true;
    reviewStatus.textContent = 'Generating proposal…';
    try {
      const proposal = await post('/api/scans/' + scanId + '/proposals', {
        finding_id: finding.finding_id,
      });
      if (!proposal.changes.length) {
        reviewStatus.textContent = 'This finding needs manual review.';
        return;
      }
      for (const change of proposal.changes) {
        const diff = document.createElement('pre');
        diff.textContent = change.diff;
        item.append(diff);
      }
      const controls = document.createElement('div');
      controls.className = 'controls';
      for (const decision of ['approve', 'reject']) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = decision === 'approve' ? 'Approve proposal' : 'Reject proposal';
        button.addEventListener('click', async () => {
          for (const control of controls.children) control.disabled = true;
          try {
            const review = await post(
              '/api/remediation/' + encodeURIComponent(proposal.request_id) + '/' + decision, {},
            );
            reviewStatus.textContent = 'Review recorded: ' + review.decision + '.';
            if (review.decision === 'approved' && demoPreviewEnabled) {
              const rescan = document.createElement('button');
              rescan.type = 'button';
              rescan.textContent = 'Rescan patched demo';
              rescan.addEventListener('click', async () => {
                rescan.disabled = true;
                reviewStatus.textContent = 'Scanning patched demo…';
                try {
                  const result = await post(
                    '/api/remediation/' + encodeURIComponent(proposal.request_id) + '/preview-rescan', {},
                  );
                  const label = result.failedPages || result.timedOut ? 'Partial rescan' : 'Rescan complete';
                  reviewStatus.textContent = `${label}. ${result.rule} on this page: ${result.before} before, ${result.after} after. ${result.totalFindings} findings across ${result.scannedPages} preview pages.`;
                } catch (error) {
                  reviewStatus.textContent = 'Rescan failed. ' + error.message;
                } finally {
                  rescan.disabled = false;
                }
              });
              controls.append(rescan);
            }
          } catch (error) {
            reviewStatus.textContent = 'Review failed. ' + error.message;
            for (const control of controls.children) control.disabled = false;
          }
        });
        controls.append(button);
      }
      item.append(controls);
      reviewStatus.textContent = 'Review the proposed change.';
    } catch (error) {
      reviewStatus.textContent = 'Could not generate proposal. ' + error.message;
      propose.disabled = false;
    }
  });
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
      if (finding.remediation) addProposalControls(item, finding, id, scan.demoPreviewEnabled);
      findings.append(item);
    }
  } catch (error) {
    status.textContent = 'Could not show results. ' + error.message;
  } finally {
    button.disabled = false;
  }
});
