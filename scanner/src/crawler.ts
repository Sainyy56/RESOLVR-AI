/**
 * Multi-page crawler for accessibility scanning.
 * Implements bounded same-origin crawl with deduplication.
 */

import type { BrowserContext, Page } from "playwright";
import { randomUUID } from "node:crypto";
import { resolve } from "node:path";
import { performance } from "node:perf_hooks";
import { URL } from "url";
import { CrawlOptions, CrawlResult, PageScanResult, ScanOptions } from "./types.js";
import { scanPage, createScanBrowser } from "./scanner.js";
import { approvedNavigation, restrictNavigation } from "./navigation.js";

/**
 * Normalize URL for deduplication - remove fragments, sort query params
 */
function normalizeUrl(url: string): string {
  try {
    const u = new URL(url);
    u.hash = "";
    // Sort search params for consistent deduplication
    const params = new URLSearchParams(u.search);
    const sorted = new URLSearchParams([...params.entries()].sort());
    u.search = sorted.toString();
    return u.toString();
  } catch {
    return url;
  }
}

/**
 * Check if URL matches include/exclude patterns
 */
function matchesPatterns(url: string, includePatterns?: string[], excludePatterns?: string[]): boolean {
  if (excludePatterns) {
    for (const pattern of excludePatterns) {
      if (url.includes(pattern) || new RegExp(pattern).test(url)) {
        return false;
      }
    }
  }
  if (includePatterns && includePatterns.length > 0) {
    let matched = false;
    for (const pattern of includePatterns) {
      if (url.includes(pattern) || new RegExp(pattern).test(url)) {
        matched = true;
        break;
      }
    }
    if (!matched) return false;
  }
  return true;
}

/**
 * Extract all internal links from a page
 */
async function extractLinks(page: Page): Promise<string[]> {
  return page.locator("a[href]").evaluateAll((anchors) =>
    anchors.map((anchor) => (anchor as HTMLAnchorElement).href)
  );
}

/**
 * Scan a single page with error handling
 */
function validateLimit(name: string, value: number, minimum: number, maximum: number): void {
  if (!Number.isSafeInteger(value) || value < minimum || value > maximum) {
    throw new RangeError(`${name} must be an integer from ${minimum} to ${maximum}`);
  }
}

async function scanPageSafe(
  context: BrowserContext,
  options: ScanOptions,
  discoverLinks = false,
  scopeRoot = options.url,
): Promise<{ scan: PageScanResult; links: string[] }> {
  const start = performance.now();
  const url = options.url;
  const timeout = options.timeout ?? 30_000;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let page: Page | undefined;
  let expired = false;
  let waitingForSelector = false;
  let navigation: Awaited<ReturnType<typeof restrictNavigation>> | undefined;
  const scanDurationMs = () => Math.round(performance.now() - start);

  try {
    const target = new URL(url);
    if (!["http:", "https:"].includes(target.protocol)) {
      throw new Error("Only HTTP and HTTPS URLs can be scanned");
    }
    navigation = await restrictNavigation(context, new URL(scopeRoot), options.scopePath, timeout, options.offlineAssets);
    const deadline = new Promise<never>((_, reject) => {
      timer = setTimeout(() => {
        expired = true;
        const detail = waitingForSelector ? ` waiting for ready selector: ${options.readySelector}` : "";
        reject(new Error(`Page scan exceeded ${timeout}ms${detail}`));
      }, timeout);
    });

    return await Promise.race([deadline, (async () => {
      page = await context.newPage();
      if (expired) {
        await page.close();
        throw new Error("Page scan expired before navigation");
      }
      const waitUntil = options.waitUntil ?? "networkidle";
      const response = await page.goto(url, {
        waitUntil,
        timeout: 0,
      });
      if (response && !response.ok()) {
        throw new Error(`Navigation returned HTTP ${response.status()}`);
      }
      await page.waitForLoadState("domcontentloaded", { timeout: 0 });
      if (options.readySelector) {
        waitingForSelector = true;
        await page.locator(options.readySelector).first().waitFor({ state: "visible", timeout: 0 });
        waitingForSelector = false;
      }
      const pageState = {
        scannedUrl: page.url(),
        title: await page.title(),
        viewport: page.viewportSize(),
        waitUntil,
        readySelector: options.readySelector,
      };
      const result = await scanPage(page, options);
      const screenshotPath = options.screenshotDir
        ? resolve(options.screenshotDir, `${randomUUID()}.png`)
        : undefined;
      if (screenshotPath) {
        try {
          await page.screenshot({ path: screenshotPath, timeout: 0 });
        } catch (error) {
          throw new Error("Could not save page screenshot", { cause: error });
        }
      }
      const links = discoverLinks ? await extractLinks(page) : [];
      return { scan: { url, result, pageState, screenshotPath, scanDurationMs: scanDurationMs() }, links };
    })()]);
  } catch (error) {
    return {
      scan: {
        url, result: null,
        error: (expired ? undefined : navigation?.blocked())
          ?? (error instanceof Error ? error.message : String(error)),
        scanDurationMs: scanDurationMs(),
      },
      links: [],
    };
  } finally {
    clearTimeout(timer);
    await Promise.all(context.pages().map((openPage) => openPage.close()));
    await navigation?.dispose();
  }
}

/**
 * Perform a bounded crawl and scan
 */
export async function crawlAndScan(options: CrawlOptions): Promise<CrawlResult> {
  const startTime = new Date();
  const baseUrl = options.url;
  const maxPages = options.maxPages ?? 8;
  const maxDepth = options.maxDepth ?? 2;
  const totalTimeout = options.totalTimeout ?? 120_000;
  const timeout = options.timeout ?? 30_000;
  validateLimit("maxPages", maxPages, 1, 8);
  validateLimit("maxDepth", maxDepth, 0, 8);
  validateLimit("totalTimeout", totalTimeout, 1, 2_147_483_647);
  validateLimit("timeout", timeout, 1, 2_147_483_647);
  if (options.sameOrigin === false) {
    throw new Error("Crawl must stay on the approved origin");
  }
  const startURL = new URL(baseUrl);
  const scopePath = (options.scopePath ?? "/").replace(/\/+$/, "") || "/";
  if (!approvedNavigation(startURL, startURL.origin, scopePath)) {
    throw new Error("Start URL is outside the approved navigation scope");
  }
  const includePatterns = options.includePatterns;
  const excludePatterns = options.excludePatterns;

  const deadline = performance.now() + totalTimeout;
  const { browser, context } = await createScanBrowser(Math.min(totalTimeout, 30_000), Boolean(options.offlineAssets));

  const visited = new Set<string>();
  const queue = [{ url: normalizeUrl(baseUrl), depth: 0 }];
  const pages: PageScanResult[] = [];
  let scannedPages = 0;
  let failedPages = 0;
  let timedOut = false;

  try {
    while (queue.length > 0 && pages.length < maxPages) {
      const remaining = Math.floor(deadline - performance.now());
      if (remaining < 1) {
        timedOut = true;
        break;
      }
      const { url: normalized, depth } = queue.shift()!;

      if (visited.has(normalized)) continue;
      if (!matchesPatterns(normalized, includePatterns, excludePatterns)) continue;
      if (!approvedNavigation(new URL(normalized), startURL.origin, scopePath)) continue;

      visited.add(normalized);

      const { scan: scanResult, links } = await scanPageSafe(
        context, { ...options, url: normalized, timeout: Math.min(timeout, remaining) },
        depth < maxDepth && pages.length + 1 < maxPages,
        baseUrl,
      );
      pages.push(scanResult);

      if (scanResult.error) {
        failedPages++;
      } else {
        scannedPages++;
      }

      if (performance.now() >= deadline) {
        timedOut = true;
        break;
      }

      // Queue links only from successful pages.
      if (scanResult.result && pages.length < maxPages) {
        for (const link of links) {
          if (!/^https?:\/\//i.test(link)) continue;
          const normalizedLink = normalizeUrl(link);
          if (!visited.has(normalizedLink) && !queue.some((entry) => entry.url === normalizedLink)) {
            if (matchesPatterns(normalizedLink, includePatterns, excludePatterns)) {
              if (approvedNavigation(new URL(normalizedLink), startURL.origin, scopePath)) {
                queue.push({ url: normalizedLink, depth: depth + 1 });
              }
            }
          }
        }
      }
    }
  } finally {
    await browser.close();
  }

  const endTime = new Date();

  return {
    baseUrl,
    pages,
    totalPages: visited.size,
    scannedPages,
    failedPages,
    timedOut,
    startTime,
    endTime,
  };
}

/**
 * Scan a single URL (convenience function)
 */
export async function scanSingleUrl(options: ScanOptions): Promise<PageScanResult> {
  validateLimit("timeout", options.timeout ?? 30_000, 1, 2_147_483_647);
  const { browser, context } = await createScanBrowser(undefined, Boolean(options.offlineAssets));

  try {
    return (await scanPageSafe(context, options)).scan;
  } finally {
    await browser.close();
  }
}
