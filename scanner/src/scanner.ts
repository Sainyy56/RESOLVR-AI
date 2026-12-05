import axe from "axe-core";
import { chromium, type Browser, type BrowserContext, type Page } from "playwright";
import type { AxeResult, ScanOptions } from "./types.js";

export async function scanPage(page: Page, options: ScanOptions): Promise<AxeResult> {
  if (options.offlineAssets) await page.evaluate(axe.source);
  else await page.addScriptTag({ content: axe.source });
  const axeOptions = options.axeOptions ?? {
    resultTypes: ["violations", "incomplete", "inapplicable"],
    runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] },
  };
  return page.evaluate(async (opts) => {
    const browserWindow = window as Window & { axe?: typeof axe };
    if (!browserWindow.axe) throw new Error("axe-core did not load");
    const results = await browserWindow.axe.run({ ...opts, elementRef: true });
    for (const group of [results.violations, results.passes, results.incomplete, results.inapplicable]) {
      for (const rule of group) {
        for (const node of rule.nodes) {
          // Axe may return only the opening tag. Fixers need a complete fragment.
          if (group === results.violations && node.target.length === 1) {
            const html = node.element?.outerHTML;
            if (html && html.length <= 32_000) node.html = html;
          }
          delete node.element;
        }
      }
    }
    return results;
  }, axeOptions);
}

export async function createScanBrowser(
  timeout = 30_000, offline = false,
): Promise<{ browser: Browser; context: BrowserContext }> {
  // Hosted Chromium only evaluates trusted bundled files. All requests are
  // fulfilled in memory or blocked. This also disables browser DNS resolution.
  const browser = await chromium.launch({
    chromiumSandbox: !offline,
    env: offline ? Object.fromEntries(
      ["HOME", "PATH", "LANG", "TMPDIR"]
        .filter((key) => process.env[key] !== undefined)
        .map((key) => [key, process.env[key]!]),
    ) : undefined,
    args: offline ? ["--host-resolver-rules=MAP * ~NOTFOUND", "--disable-quic",
      "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"] : [],
    timeout,
  });
  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 720 }, serviceWorkers: "block" });
    await context.routeWebSocket(/.*/, (socket) => socket.close());
    context.setDefaultTimeout(30000);
    context.setDefaultNavigationTimeout(30000);
    return { browser, context };
  } catch (error) {
    await browser.close();
    throw error;
  }
}
