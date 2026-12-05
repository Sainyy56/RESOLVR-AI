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

function addProposalControls(item, finding, scanId, demoPreviewEnabled, targetUrl) {
  const propose = document.createElement('button');
  propose.type = 'button';
  propose.textContent = 'Generate fix proposal';
  const reviewStatus = document.createElement('p');
  reviewStatus.setAttribute('role', 'status');
  reviewStatus.className = 'review-status';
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
        item.dataset.fixAvailable = 'false';
        applyFindingFilters();
        return;
      }
      const pagePath = new URL(finding.page_url, targetUrl).pathname;
      const file = document.createElement('h4');
      file.textContent = 'Affected file — ' + (pagePath.split('/').pop() || 'index.html');
      item.append(file);
      for (const change of proposal.changes) {
        const snippets = document.createElement('div');
        snippets.className = 'proposal-snippets';
        for (const [label, code] of [['Before', change.original_code], ['After', change.modified_code]]) {
          const section = document.createElement('section');
          const heading = document.createElement('h5');
          heading.textContent = label;
          const snippet = document.createElement('pre');
          snippet.textContent = code ?? 'Snippet unavailable';
          section.append(heading, snippet);
          snippets.append(section);
        }
        item.append(snippets);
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
                  const partial = result.failedPages || result.timedOut;
                  const coverage = partial
                    ? 'The scan was incomplete, so these counts cover only the pages that finished.'
                    : result.before > 0 && result.after === 0
                      ? 'The scanner no longer detected this issue on that page in the preview.'
                      : 'Review the before-and-after counts before applying the fix.';
                  reviewStatus.textContent = [
                    partial ? 'Preview check incomplete' : 'Preview check complete',
                    `${result.rule} on this page went from ${result.before} before the fix to ${result.after} after it.`,
                    `The scan found ${result.totalFindings} total across ${result.scannedPages} preview pages.`,
                    coverage,
                    'The demo source file is unchanged. Select Apply to demo source to save the approved fix.',
                  ].join('\n');
                } catch (error) {
                  reviewStatus.textContent = 'Rescan failed. ' + error.message;
                } finally {
                  rescan.disabled = false;
                }
              });
              const apply = document.createElement('button');
              apply.type = 'button';
              apply.textContent = 'Apply to demo source';
              apply.addEventListener('click', async () => {
                apply.disabled = true;
                rescan.disabled = true;
                try {
                  const result = await post(
                    '/api/remediation/' + encodeURIComponent(proposal.request_id) + '/apply-demo', {},
                  );
                  reviewStatus.textContent = [
                    'Fix saved to the demo source',
                    `The approved change was written to ${result.file}.`,
                    `Restore the original using this backup if needed: ${result.backupPath}`,
                    'Verify the saved fix with a fresh scan.',
                  ].join('\n');
                  const verify = document.createElement('button');
                  verify.type = 'button';
                  verify.textContent = 'Verify saved fix';
                  verify.addEventListener('click', () => {
                    if (form.querySelector('[type="submit"]').disabled) return;
                    scanUrlInput.value = targetUrl;
                    runScan(finding);
                    status.scrollIntoView({ block: 'nearest' });
                  });
                  reviewStatus.after(verify);
                } catch (error) {
                  reviewStatus.textContent = 'Application failed. ' + error.message;
                  apply.disabled = false;
                  rescan.disabled = false;
                }
              });
              controls.append(rescan, apply);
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

const issueImpacts = new Map([
  ['button-name', 'A screen reader may announce “button” without telling the user what it does.'],
  ['link-name', 'A screen reader may announce “link” without telling the user where it goes.'],
  ['color-contrast', 'People with low vision may have trouble reading this text against its background.'],
  ['label', 'A screen reader user may have trouble identifying what to enter in this field.'],
  ['image-alt', 'People who cannot see the image may miss the information it conveys.'],
  ['heading-order', 'People navigating by headings may have trouble understanding the page structure.'],
]);

function explainFinding(finding) {
  return [
    ['What went wrong', finding.analysis?.root_cause ||
      'The accessibility check flagged this element. Review the scanner evidence at the affected location.'],
    ['Why it matters', issueImpacts.get(finding.rule_id) ||
      'The impact depends on this element’s purpose. Check how people interact with it using the keyboard or assistive technology.'],
    ['How to fix it', finding.analysis?.suggested_fix ||
      'Review the scanner evidence, correct the flagged element, then rescan the page to verify the fix.'],
  ];
}

function addExplanation(container, explanation) {
  for (const [label, text] of explanation) {
    const detail = document.createElement('p');
    const heading = document.createElement('strong');
    heading.textContent = label + ' — ';
    detail.append(heading, text);
    container.append(detail);
  }
}

const findingTitles = new Map([
  ['button-name', 'Button missing an accessible name'],
  ['link-name', 'Link missing an accessible name'],
  ['color-contrast', 'Text has insufficient contrast'],
  ['image-alt', 'Image missing alternative text'],
  ['label', 'Form field missing a label'],
  ['heading-order', 'Heading levels are out of order'],
]);

const previousScans = new Map();
const comparison = document.querySelector('#scan-comparison');
const scanUrlInput = document.querySelector('#url');
document.querySelector('#use-demo-url').addEventListener('click', async () => {
  try {
    const config = await json('/api/config');
    scanUrlInput.value = config.demoUrl;
    scanUrlInput.focus();
  } catch (error) {
    status.textContent = error.message;
  }
});

const workflow = document.querySelector('#workflow');
const overview = document.querySelector('#overview');
const filters = document.querySelector('#finding-filters');
const query = document.querySelector('#finding-query');
const fixAvailable = document.querySelector('#fix-available');
const filterResult = document.querySelector('#filter-result');

function applyFindingFilters() {
  const term = query.value.trim().toLowerCase();
  let visible = 0;
  for (const card of findings.children) {
    const locations = card.querySelectorAll('[data-search]');
    for (const location of locations) {
      location.hidden = !location.dataset.search.includes(term) ||
        (fixAvailable.checked && location.dataset.fixAvailable !== 'true');
    }
    card.hidden = [...locations].every((location) => location.hidden);
    if (!card.hidden) visible += 1;
  }
  filterResult.textContent = visible ? '' : 'No findings match your filters.';
}

filters.addEventListener('input', applyFindingFilters);

const historyKey = 'resolvr-recent-scans';
const recentScans = document.querySelector('#recent-scans');
let history = [];
try {
  const saved = JSON.parse(localStorage.getItem(historyKey) || '[]');
  if (Array.isArray(saved)) history = saved;
} catch {
  // History remains available for this tab if storage is blocked.
}

function renderHistory() {
  recentScans.replaceChildren();
  document.querySelector('#scan-history').hidden = !history.length;
  for (const entry of history) {
    const row = document.createElement('li');
    const details = document.createElement('div');
    const url = document.createElement('strong');
    url.textContent = entry.url;
    const metadata = document.createElement('small');
    metadata.textContent = `${new Date(entry.time).toLocaleString()} · ${entry.status} · ${entry.count} findings`;
    details.append(url, metadata);
    const reopen = document.createElement('button');
    reopen.type = 'button';
    reopen.textContent = 'Open results';
    reopen.setAttribute('aria-label', `Open results for ${entry.url}, ${new Date(entry.time).toLocaleString()}`);
    reopen.addEventListener('click', () => runScan(null, entry));
    row.append(details, reopen);
    recentScans.append(row);
  }
}

renderHistory();

function findingKey(finding) {
  return JSON.stringify([finding.rule_id, finding.page_url, finding.node.target]);
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  runScan();
});

async function runScan(verificationFinding, savedScan) {
  const button = form.querySelector('[type="submit"]');
  if (button.disabled) return;
  button.disabled = true;
  findings.replaceChildren();
  overview.hidden = true;
  workflow.hidden = false;
  filters.hidden = true;
  query.value = '';
  fixAvailable.checked = false;
  comparison.textContent = '';
  filterResult.textContent = 'Findings will appear when the scan finishes.';
  status.textContent = savedScan ? 'Opening saved results…' : 'Starting scan…';
  try {
    const target = new URL(savedScan?.url || scanUrlInput.value);
    target.hash = '';
    let scan = savedScan ? await json('/api/scans/' + encodeURIComponent(savedScan.id)) : await json('/api/scans', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ website_url: target.href }),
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
    if (savedScan) scanUrlInput.value = target.href;
    const groups = new Map();
    for (const finding of issues) {
      if (!groups.has(finding.rule_id)) groups.set(finding.rule_id, new Map());
      const key = JSON.stringify([finding.page_url, finding.node.target]);
      const occurrences = groups.get(finding.rule_id);
      if (!occurrences.has(key)) occurrences.set(key, finding);
    }
    const total = [...groups.values()].reduce((count, group) => count + group.size, 0);
    status.textContent = `${scan.status === 'partial' ? 'Partial scan' : 'Scan completed'}. ${groups.size} issue types across ${total} findings.`;
    document.querySelector('#rule-count').textContent = groups.size;
    document.querySelector('#location-count').textContent = total;
    document.querySelector('#scan-state').textContent = scan.status === 'partial' ? 'Partial' : 'Complete';
    workflow.hidden = true;
    overview.hidden = false;
    filters.hidden = total === 0;
    filterResult.textContent = '';
    const complete = scan.status === 'completed' && !scan.failedPages && !scan.timedOut;
    const current = new Map([...groups.values()].flatMap((locations) =>
      [...locations.values()].map((finding) => [findingKey(finding), finding]),
    ));
    if (verificationFinding) {
      const target = `${verificationFinding.rule_id} at ${verificationFinding.page_url} (${JSON.stringify(verificationFinding.node.target)})`;
      const outcome = current.has(findingKey(verificationFinding))
        ? 'Still detected'
        : complete ? 'No longer detected in the saved-source scan' : 'Verification inconclusive because the scan was incomplete';
      status.textContent += ` ${outcome}: ${target}.`;
    }
    if (complete) {
      const previous = previousScans.get(target.href);
      if (previous && !savedScan) {
        const resolved = [...previous].filter(([key]) => !current.has(key));
        const added = [...current].filter(([key]) => !previous.has(key));
        const details = document.createElement('details');
        const summary = document.createElement('summary');
        summary.textContent = `${previous.size} → ${current.size} findings · ${resolved.length} resolved · ${added.length} new`;
        details.append(summary);
        const list = document.createElement('ul');
        for (const [label, entries] of [['Resolved', resolved], ['New', added]]) {
          for (const [, finding] of entries) {
            const item = document.createElement('li');
            item.textContent = `${label} — ${finding.rule_id} on ${finding.page_url} (${JSON.stringify(finding.node.target)})`;
            list.append(item);
          }
        }
        if (list.children.length) details.append(list);
        else details.append('No changes to findings.');
        comparison.append(details);
      }
      previousScans.set(target.href, current);
    }
    if (!savedScan) {
      history = [{
        id: scan.scanId, url: target.href, time: Date.now(),
        status: complete ? 'Complete' : 'Partial', count: total,
      }, ...history.filter((entry) => entry.id !== scan.scanId)].slice(0, 6);
      try {
        localStorage.setItem(historyKey, JSON.stringify(history));
      } catch {
        // Keep the in-memory history when browser storage is unavailable.
      }
      renderHistory();
    }
    if (!total) {
      filterResult.textContent = scan.status === 'partial'
        ? 'No findings on the pages that finished scanning.'
        : 'No issues were found by the automated scan.';
    }
    for (const [ruleId, occurrences] of groups) {
      const item = document.createElement('li');
      const heading = document.createElement('h3');
      heading.textContent = findingTitles.get(ruleId) ||
        ruleId.replaceAll('-', ' ').replace(/^./, (letter) => letter.toUpperCase());
      const metadata = document.createElement('small');
      const pages = new Set([...occurrences.values()].map((finding) => finding.page_url)).size;
      metadata.textContent = `${ruleId} · ${pages} affected ${pages === 1 ? 'page' : 'pages'}`;
      item.append(heading, metadata);
      const explanations = new Map([...occurrences.values()].map(
        (finding) => [finding, explainFinding(finding)],
      ));
      const sharedExplanation = new Set([...explanations.values()].map(
        (explanation) => JSON.stringify(explanation),
      )).size === 1;
      if (sharedExplanation) addExplanation(item, explanations.values().next().value);

      let container = item;
      if (occurrences.size > 1) {
        container = document.createElement('details');
        const summary = document.createElement('summary');
        summary.textContent = `${occurrences.size} affected locations`;
        container.append(summary);
        item.append(container);
      }

      for (const finding of occurrences.values()) {
        const occurrence = document.createElement('section');
        occurrence.dataset.search = [
          ruleId, finding.page_url, JSON.stringify(finding.node.target),
          ...explanations.get(finding).map(([, text]) => text),
        ].join(' ').toLowerCase();
        occurrence.dataset.fixAvailable = String(Boolean(finding.remediation) && !finding.needs_review);
        if (!sharedExplanation) addExplanation(occurrence, explanations.get(finding));
        const location = document.createElement('small');
        location.textContent = finding.page_url + ' · ' + JSON.stringify(finding.node.target);
        occurrence.append(location);
        if (finding.node.failureSummary) {
          const evidence = document.createElement('details');
          const summary = document.createElement('summary');
          summary.textContent = 'Scanner evidence';
          const detail = document.createElement('p');
          detail.textContent = finding.node.failureSummary;
          evidence.append(summary, detail);
          occurrence.append(evidence);
        }
        if (finding.remediation) addProposalControls(occurrence, finding, id, scan.demoPreviewEnabled, target.href);
        container.append(occurrence);
      }
      findings.append(item);
    }
  } catch (error) {
    status.textContent = savedScan && error.message === 'scan_not_found'
      ? 'These results are no longer stored by the backend.'
      : 'Could not show results. ' + error.message;
    filterResult.textContent = 'Run another scan to see findings here.';
  } finally {
    button.disabled = false;
  }
}
