import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { networkInterfaces } from "node:os";
import { scan_site } from "/demo/scanner/dist/index.js";

const interfaces = Object.values(networkInterfaces()).flat();
assert(interfaces.length > 0 && interfaces.every((address) => address.internal),
  "The container must expose loopback interfaces only");

const manifest = JSON.parse(await readFile("/demo/demo-website/expected-findings.json", "utf8"));
const server = createServer(async (request, response) => {
  const path = request.url;
  if (!(Object.hasOwn(manifest, path) || path === "/campus.svg")) {
    response.writeHead(404).end();
    return;
  }
  response.setHeader("Content-Type", path.endsWith(".svg") ? "image/svg+xml" : "text/html");
  response.end(await readFile("/demo/demo-website" + path));
});

await new Promise((resolve, reject) => server.once("error", reject).listen(0, "127.0.0.1", resolve));
try {
  const origin = "http://127.0.0.1:" + server.address().port;
  const result = await scan_site({ url: origin + "/index.html", maxPages: 6, waitUntil: "domcontentloaded" });
  assert.equal(result.scannedPages, 6, JSON.stringify(result.pages.map(({ url, error }) => ({ url, error }))));
  assert.equal(result.failedPages, 0);
  assert.equal(result.timedOut, false);
  for (const page of result.pages) {
    const expected = manifest[new URL(page.url).pathname];
    for (const [rule, selector] of expected.expected) {
      assert(page.result.violations.some((violation) =>
        violation.id === rule && violation.nodes.some((node) => node.target.length === 1 && node.target[0] === selector)
      ), `${page.url}: missing ${rule} on ${selector}`);
    }
  }
  console.log("PASS: loopback-only container scanned all six CampusConnect routes and matched seeded findings");
} finally {
  await new Promise((resolve) => server.close(resolve));
}
