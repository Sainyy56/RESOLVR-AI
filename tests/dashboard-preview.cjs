const assert = require('node:assert/strict');
const { chromium } = require('../scanner/node_modules/playwright');

async function verify() {
  const [site, backend] = process.argv.slice(2);
  const browser = await chromium.launch({ chromiumSandbox: true });
  try {
    const page = await browser.newPage();
    await page.goto(backend + '/dashboard/');
    await page.getByLabel('Approved page URL').fill(site + '/index.html');
    await page.getByRole('button', { name: 'Start scan' }).click();

    const finding = page.getByRole('listitem').filter({ hasText: 'button-name' })
      .filter({ hasText: '/index.html · ["#campus-search"]' });
    const proposalResponse = page.waitForResponse((response) =>
      response.request().method() === 'POST' && response.url().endsWith('/proposals'),
      { timeout: 95000 },
    );
    await finding.getByRole('button', { name: 'Generate fix proposal' }).click({ timeout: 95000 });
    const proposal = await proposalResponse;
    assert.equal(proposal.status(), 200);
    const { request_id: requestId } = await proposal.json();
    const pendingRescan = await page.request.post(backend + '/api/remediation/' + requestId + '/preview-rescan', {
      data: {},
    });
    assert.equal(pendingRescan.status(), 409);
    await finding.getByRole('button', { name: 'Approve proposal' }).click();
    await finding.getByRole('button', { name: 'Rescan patched demo' }).click();
    const status = finding.getByRole('status');
    await status.filter({ hasText: /Rescan complete|Partial rescan|Rescan failed/ })
      .waitFor({ timeout: 95000 });
    assert.match(await status.innerText(), /Rescan complete.*button-name.*1 before, 0 after.*6 preview pages/);
    console.log(await status.innerText());
  } finally {
    await browser.close();
  }
}

verify().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
