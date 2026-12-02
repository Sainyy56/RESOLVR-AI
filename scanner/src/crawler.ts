/**
 * Multi-page crawler for accessibility scanning.
 * Implements bounded same-origin crawl with deduplication.
 */

import type { Page } from "playwright";
import { URL } from "url";
import { CrawlOptions, CrawlResult, PageScanResult, ScanOptions } from "./types.js";
import { scanPage, createScanBrowser } from "./scanner.js";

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
 * Check if a URL is same-origin as the base URL
 */
function isSameOrigin(url: string, baseUrl: string): boolean {
  try {
    const u = new URL(url);
    const base = new URL(baseUrl);
    return u.origin === base.origin;
  } catch {
    return false;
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
async function scanPageSafe(
  page: Page,
  options: ScanOptions
): Promise<PageScanResult> {
  const startTime = Date.now();
  const url = options.url || page.url();

  try {
    const target = new URL(url);
    if (!["http:", "https:"].includes(target.protocol)) {
      throw new Error("Only HTTP and HTTPS URLs can be scanned");
    }
    const response = await page.goto(url, {
      waitUntil: options.waitUntil ?? "networkidle",
      timeout: options.timeout ?? 30000,
    });
    if (response && !response.ok()) {
      throw new Error(`Navigation returned HTTP ${response.status()}`);
    }
    await page.waitForLoadState("domcontentloaded", { timeout: options.timeout ?? 30000 });
    const result = await scanPage(page, options);
    return {
      url,
      result,
      scanDurationMs: Date.now() - startTime,
    };
  } catch (error) {
    return {
      url,
      result: null,
      error: error instanceof Error ? error.message : String(error),
      scanDurationMs: Date.now() - startTime,
    };
  }
}

/**
 * Perform a bounded crawl and scan
 */
export async function crawlAndScan(options: CrawlOptions): Promise<CrawlResult> {
  const startTime = new Date();
  const baseUrl = options.url;
  const maxPages = options.maxPages ?? 10;
  const sameOrigin = options.sameOrigin ?? true;
  const includePatterns = options.includePatterns;
  const excludePatterns = options.excludePatterns;

  const { browser, context } = await createScanBrowser();

  const visited = new Set<string>();
  const queue: string[] = [normalizeUrl(baseUrl)];
  const pages: PageScanResult[] = [];
  let scannedPages = 0;
  let failedPages = 0;

  try {
    const page = await context.newPage();
    while (queue.length > 0 && pages.length < maxPages) {
      const currentUrl = queue.shift()!;
      const normalized = normalizeUrl(currentUrl);

      if (visited.has(normalized)) continue;
      if (!matchesPatterns(normalized, includePatterns, excludePatterns)) continue;
      if (sameOrigin && !isSameOrigin(normalized, baseUrl)) continue;

      visited.add(normalized);

      const scanResult = await scanPageSafe(page, { ...options, url: normalized });
      pages.push(scanResult);

      if (scanResult.error) {
        failedPages++;
      } else {
        scannedPages++;
      }

      // Extract links for crawling (only if we haven't hit the limit)
      if (scanResult.result && pages.length < maxPages) {
        const links = await extractLinks(page);
        for (const link of links) {
          if (!/^https?:\/\//i.test(link)) continue;
          const normalizedLink = normalizeUrl(link);
          if (!visited.has(normalizedLink) && !queue.includes(normalizedLink)) {
            if (matchesPatterns(normalizedLink, includePatterns, excludePatterns)) {
              if (!sameOrigin || isSameOrigin(normalizedLink, baseUrl)) {
                queue.push(normalizedLink);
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
    startTime,
    endTime,
  };
}

/**
 * Scan a single URL (convenience function)
 */
export async function scanSingleUrl(options: ScanOptions): Promise<PageScanResult> {
  const { browser, context } = await createScanBrowser();

  try {
    return await scanPageSafe(await context.newPage(), options);
  } finally {
    await browser.close();
  }
}
